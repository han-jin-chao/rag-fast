package com.meterkb.platform.device;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.meterkb.platform.common.BusinessException;
import com.meterkb.platform.device.entity.DeviceChannel;
import com.meterkb.platform.device.entity.DeviceTestPlan;
import com.meterkb.platform.device.entity.DeviceTestRun;
import com.meterkb.platform.device.entity.DeviceTestStepResult;
import com.meterkb.platform.device.mapper.DeviceChannelMapper;
import com.meterkb.platform.device.mapper.DeviceTestPlanMapper;
import com.meterkb.platform.device.mapper.DeviceTestRunMapper;
import com.meterkb.platform.device.mapper.DeviceTestStepResultMapper;
import com.meterkb.platform.device.DeviceRequests.PlanSave;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;

/**
 * 设备测试方案服务：方案 CRUD、执行编排、运行记录查询与停止。
 */
@Service
@RequiredArgsConstructor
public class DeviceTestPlanService {

    private final DeviceTestPlanMapper mapper;
    private final DeviceTestRunMapper runMapper;
    private final DeviceTestStepResultMapper stepResultMapper;
    private final DeviceChannelMapper channelMapper;
    private final DeviceTestRunner runner;
    private final DeviceRunState runState;

    public List<DeviceTestPlan> list(String keyword) {
        LambdaQueryWrapper<DeviceTestPlan> w = new LambdaQueryWrapper<DeviceTestPlan>()
                .orderByDesc(DeviceTestPlan::getUpdateTime);
        if (keyword != null && !keyword.isBlank()) {
            w.like(DeviceTestPlan::getName, keyword);
        }
        return mapper.selectList(w);
    }

    public DeviceTestPlan get(Long id) {
        DeviceTestPlan p = mapper.selectById(id);
        if (p == null) {
            throw new BusinessException(404, "测试方案不存在");
        }
        return p;
    }

    @Transactional
    public DeviceTestPlan save(PlanSave req, Long id) {
        if (req.getName() == null || req.getName().isBlank()) {
            throw new BusinessException(400, "方案名称不能为空");
        }
        List<DeviceRequests.StepDto> steps = DeviceSteps.parse(req.getSteps());
        if (steps.isEmpty()) {
            throw new BusinessException(400, "方案至少需要一个发送步骤");
        }
        DeviceTestPlan entity = id == null ? new DeviceTestPlan() : get(id);
        entity.setName(req.getName().trim());
        entity.setProtocolId(req.getProtocolId());
        entity.setChannelId(req.getChannelId());
        entity.setSteps(req.getSteps());
        entity.setStepCount(steps.size());
        entity.setRemark(req.getRemark());
        if (id == null) {
            mapper.insert(entity);
        } else {
            mapper.updateById(entity);
        }
        return entity;
    }

    @Transactional
    public void delete(Long id) {
        get(id);
        mapper.deleteById(id);
    }

    /** 解析方案步骤，并给缺省字段兜底 */
    public List<DeviceRequests.StepDto> parseSteps(String stepsJson) {
        return DeviceSteps.parse(stepsJson);
    }

    /** 启动一次方案执行（异步），返回运行批次 */
    @Transactional
    public DeviceTestRun run(Long planId, Long channelId, Integer repeat, Integer repeatIntervalMs) {
        DeviceTestPlan plan = get(planId);
        Long chId = channelId != null ? channelId : plan.getChannelId();
        if (chId == null) {
            throw new BusinessException(400, "方案未绑定通道，请在运行时选择通道");
        }
        DeviceChannel channel = channelMapper.selectById(chId);
        if (channel == null) {
            throw new BusinessException(400, "通道不存在");
        }
        int times = repeat == null || repeat <= 0 ? 1 : Math.min(repeat, 100);
        DeviceTestRun run = new DeviceTestRun();
        run.setPlanId(planId);
        run.setPlanName(plan.getName());
        run.setChannelId(chId);
        run.setStatus("RUNNING");
        run.setTotal(plan.getStepCount() * times);
        run.setPassed(0);
        run.setFailed(0);
        run.setStartedAt(LocalDateTime.now());
        runMapper.insert(run);
        runState.clear(run.getId());
        runner.execute(run.getId(), planId, chId, times,
                repeatIntervalMs == null ? 500 : repeatIntervalMs);
        return run;
    }

    public void stop(Long runId) {
        DeviceTestRun run = runMapper.selectById(runId);
        if (run == null) {
            throw new BusinessException(404, "运行记录不存在");
        }
        if ("RUNNING".equals(run.getStatus())) {
            runState.requestStop(runId);
        }
    }

    /**
     * 断点续跑：从中断处继续执行，不重跑已完成的步骤。
     * 仅允许对 STOPPED / FAILED 的批次续跑；已完成的批次直接拒绝。
     */
    @Transactional
    public DeviceTestRun resume(Long runId) {
        DeviceTestRun run = runMapper.selectById(runId);
        if (run == null) {
            throw new BusinessException(404, "运行记录不存在");
        }
        String status = run.getStatus() == null ? "" : run.getStatus();
        if ("RUNNING".equals(status)) {
            throw new BusinessException(400, "该批次正在执行中，无需续跑");
        }
        if (!"STOPPED".equals(status) && !"FAILED".equals(status)) {
            throw new BusinessException(400, "只有已停止或失败的批次可以续跑，当前状态：" + status);
        }
        if (run.getPlanId() == null) {
            throw new BusinessException(400, "运行记录缺少方案信息，无法续跑");
        }
        DeviceTestPlan plan = mapper.selectById(run.getPlanId());
        if (plan == null) {
            throw new BusinessException(404, "测试方案不存在，无法续跑");
        }
        // 优先复用原通道；历史数据没有 channel_id 时回退到方案绑定通道
        Long channelId = run.getChannelId() != null ? run.getChannelId() : plan.getChannelId();
        if (channelId == null) {
            throw new BusinessException(400, "运行记录缺少通道信息，无法续跑");
        }
        DeviceChannel channel = channelMapper.selectById(channelId);
        if (channel == null) {
            throw new BusinessException(404, "通道不存在，无法续跑");
        }

        int completed = countCompleted(runId);
        int total = run.getTotal() == null ? 0 : run.getTotal();
        if (total > 0 && completed >= total) {
            throw new BusinessException(400, "该批次已全部执行完成，无需续跑");
        }

        run.setStatus("RUNNING");
        run.setEndedAt(null);
        run.setErrorMsg(null);
        runMapper.updateById(run);
        runState.clear(runId);
        int repeat = total > 0 ? Math.max(1, total / Math.max(1, plan.getStepCount())) : 1;
        runner.execute(runId, plan.getId(), channelId, repeat, 500, completed);
        return run;
    }

    /** 已落库的步骤结果条数 = 已完成的扁平步数，作为续跑起点 */
    private int countCompleted(Long runId) {
        Long n = stepResultMapper.selectCount(
                new com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper<DeviceTestStepResult>()
                        .eq(DeviceTestStepResult::getRunId, runId));
        return n == null ? 0 : n.intValue();
    }

    public boolean isStopRequested(Long runId) {
        return runState.isStopRequested(runId);
    }

    public DeviceTestRun getRun(Long runId) {
        DeviceTestRun run = runMapper.selectById(runId);
        if (run == null) {
            throw new BusinessException(404, "运行记录不存在");
        }
        return run;
    }

    public List<DeviceTestRun> runs(Long planId, int limit) {
        LambdaQueryWrapper<DeviceTestRun> w = new LambdaQueryWrapper<DeviceTestRun>()
                .orderByDesc(DeviceTestRun::getCreateTime);
        if (planId != null) {
            w.eq(DeviceTestRun::getPlanId, planId);
        }
        int max = Math.max(1, Math.min(limit, 200));
        w.last("OFFSET 0 ROWS FETCH NEXT " + max + " ROWS ONLY");
        return runMapper.selectList(w);
    }

    public List<DeviceTestStepResult> stepResults(Long runId) {
        return stepResultMapper.selectList(new LambdaQueryWrapper<DeviceTestStepResult>()
                .eq(DeviceTestStepResult::getRunId, runId)
                .orderByAsc(DeviceTestStepResult::getId));
    }

    /** 供前端总览：协议数 / 通道数 / 方案数 / 运行数 / 最近失败 */
    public Map<String, Object> overview() {
        Map<String, Object> map = new java.util.LinkedHashMap<>();
        map.put("plans", mapper.selectCount(null));
        map.put("runs", runMapper.selectCount(null));
        map.put("running", runMapper.selectCount(new LambdaQueryWrapper<DeviceTestRun>()
                .eq(DeviceTestRun::getStatus, "RUNNING")));
        map.put("failed", runMapper.selectCount(new LambdaQueryWrapper<DeviceTestRun>()
                .eq(DeviceTestRun::getStatus, "FAILED")));
        map.put("steps", stepResultMapper.selectCount(null));
        return map;
    }
}
