package com.meterkb.platform.device;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.meterkb.platform.device.entity.DeviceChannel;
import com.meterkb.platform.device.entity.DeviceProtocol;
import com.meterkb.platform.device.entity.DeviceTestPlan;
import com.meterkb.platform.device.entity.DeviceTestRun;
import com.meterkb.platform.device.entity.DeviceTestStepResult;
import com.meterkb.platform.device.mapper.DeviceChannelMapper;
import com.meterkb.platform.device.mapper.DeviceProtocolMapper;
import com.meterkb.platform.device.mapper.DeviceTestRunMapper;
import com.meterkb.platform.device.mapper.DeviceTestStepResultMapper;
import com.meterkb.platform.device.DeviceRequests.AssertDto;
import com.meterkb.platform.device.DeviceRequests.StepDto;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.scheduling.annotation.Async;
import org.springframework.stereotype.Component;

import java.time.LocalDateTime;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 设备测试方案执行器：按方案步骤循环「组帧 → 发送 → 解析 → 断言」，落库每一步结果。
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class DeviceTestRunner {

    private final DeviceChannelMapper channelMapper;
    private final DeviceProtocolMapper protocolMapper;
    private final DeviceTestRunMapper runMapper;
    private final DeviceTestStepResultMapper stepResultMapper;
    private final SerialPortService serialPortService;
    private final DeviceRunState runState;
    private final com.meterkb.platform.device.mapper.DeviceTestPlanMapper planMapper;
    private final com.meterkb.platform.saas.SaasIntegrationService saasIntegrationService;

    @Async("deviceExecutor")
    public void execute(Long runId, Long planId, Long channelId, int repeat, int repeatIntervalMs) {
        execute(runId, planId, channelId, repeat, repeatIntervalMs, 0);
    }

    /**
     * 执行测试；startFrom 为跳过的扁平步数（round * 步骤数 + 步骤下标），用于断点续跑。
     * startFrom=0 等价于从头执行。
     */
    @Async("deviceExecutor")
    public void execute(Long runId, Long planId, Long channelId, int repeat, int repeatIntervalMs,
                        int startFrom) {
        DeviceTestRun run = runMapper.selectById(runId);
        try {
            DeviceTestPlan plan = planMapper.selectById(planId);
            if (plan == null) {
                throw new IllegalStateException("测试方案不存在：" + planId);
            }
            DeviceChannel channel = channelMapper.selectById(channelId);
            DeviceProtocol protocol = protocolMapper.selectById(channel.getProtocolId());
            if (protocol == null || protocol.getSpec() == null) {
                throw new IllegalStateException("通道未关联有效协议");
            }
            FrameCodec.Spec spec = FrameCodec.parseSpec(protocol.getSpec());
            List<StepDto> steps = DeviceSteps.parse(plan.getSteps());
            if (!Integer.valueOf(1).equals(channel.getStatus())) {
                serialPortService.open(channel);
            }
            int skipped = 0;
            for (int r = 0; r < repeat; r++) {
                for (int i = 0; i < steps.size(); i++) {
                    // 断点续跑：跳过已完成的前 startFrom 步，不重复下发报文
                    if (skipped < startFrom) {
                        skipped++;
                        continue;
                    }
                    if (runState.isStopRequested(runId)) {
                        finish(run, plan, channel, "STOPPED");
                        return;
                    }
                    runStep(run, channel, spec, steps.get(i), r, i);
                }
                if (r < repeat - 1 && repeatIntervalMs > 0) {
                    Thread.sleep(repeatIntervalMs);
                }
            }
            finish(run, plan, channel, countFailed(run) > 0 ? "FAILED" : "DONE");
        } catch (Exception e) {
            log.error("设备测试执行异常 runId={}", runId, e);
            run.setErrorMsg(e.getMessage());
            DeviceTestPlan plan = planMapper.selectById(run.getPlanId());
            finish(run, plan, null, "FAILED");
        }
    }

    private void runStep(DeviceTestRun run, DeviceChannel channel, FrameCodec.Spec spec,
                         StepDto step, int round, int index) {
        Map<String, Object> params = defaultParams(spec);
        if (step.getParams() != null) {
            params.putAll(step.getParams());
        }
        DeviceTestStepResult row = new DeviceTestStepResult();
        row.setRunId(run.getId());
        row.setStepIndex(index);
        row.setStepName(step.getName() + (round > 0 ? " #" + (round + 1) : ""));
        int attempts = Math.max(0, step.getRetry()) + 1;
        boolean passed = false;
        String lastMessage = "";
        long latency = 0;
        String requestHex = "";
        String responseHex = "";
        for (int a = 0; a < attempts; a++) {
            try {
                FrameCodec.BuildResult built = FrameCodec.build(spec, "request", params);
                requestHex = built.hex;
                long start = System.currentTimeMillis();
                responseHex = serialPortService.send(channel, requestHex, step.getTimeoutMs());
                latency = System.currentTimeMillis() - start;
                FrameCodec.ParseResult parsed = FrameCodec.parse(spec, "response", responseHex);
                AssertionResult ar = evaluate(step.getAssertions(), parsed);
                passed = ar.passed;
                lastMessage = ar.message;
                if (!parsed.errors.isEmpty()) {
                    lastMessage = String.join("；", parsed.errors);
                    passed = false;
                }
                if (passed) {
                    break;
                }
            } catch (Exception e) {
                lastMessage = "第 " + (a + 1) + " 次尝试失败：" + e.getMessage();
                passed = false;
            }
        }
        row.setRequestHex(cut(requestHex, 8000));
        row.setResponseHex(cut(responseHex, 8000));
        row.setPassed(passed ? 1 : 0);
        row.setLatencyMs(latency);
        row.setMessage(cut(lastMessage, 1900));
        stepResultMapper.insert(row);

        run.setPassed(countPassed(run));
        run.setFailed(countFailed(run));
        runMapper.updateById(run);

        if (step.getWaitMs() != null && step.getWaitMs() > 0) {
            try {
                Thread.sleep(step.getWaitMs());
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            }
        }
    }

    private Map<String, Object> defaultParams(FrameCodec.Spec spec) {
        Map<String, Object> params = new LinkedHashMap<>();
        for (FrameCodec.Field f : spec.request) {
            if (f.defaultValue != null && f.lengthFrom == null) {
                params.put(f.name, f.defaultValue);
            }
        }
        return params;
    }

    private int countPassed(DeviceTestRun run) {
        Long n = stepResultMapper.selectCount(
                new com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper<DeviceTestStepResult>()
                        .eq(DeviceTestStepResult::getRunId, run.getId())
                        .eq(DeviceTestStepResult::getPassed, 1));
        return n == null ? 0 : n.intValue();
    }

    private int countFailed(DeviceTestRun run) {
        Long n = stepResultMapper.selectCount(
                new com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper<DeviceTestStepResult>()
                        .eq(DeviceTestStepResult::getRunId, run.getId())
                        .eq(DeviceTestStepResult::getPassed, 0));
        return n == null ? 0 : n.intValue();
    }

    private String cut(String value, int max) {
        if (value == null || value.length() <= max) {
            return value;
        }
        return value.substring(0, max);
    }

    private void finish(DeviceTestRun run, DeviceTestPlan plan, DeviceChannel channel, String status) {
        run.setStatus(status);
        run.setTotal(countPassed(run) + countFailed(run));
        run.setErrorMsg(cut(run.getErrorMsg(), 1900));
        run.setEndedAt(LocalDateTime.now());
        runMapper.updateById(run);
        log.info("设备测试 runId={} 结束，状态={}", run.getId(), status);
        pushReport(run, plan, channel, status);
    }

    /** 测试结束后把报告（异常时附告警）推送到全部已启用的 SaaS 渠道 */
    private void pushReport(DeviceTestRun run, DeviceTestPlan plan, DeviceChannel channel, String status) {
        try {
            String planName = plan == null ? run.getPlanName() : plan.getName();
            String channelName = channel == null ? "-" : channel.getName();
            int passed = countPassed(run);
            int failed = countFailed(run);
            String title = com.meterkb.platform.saas.SaasIntegrationService.reportTitle(planName, status);
            String content = com.meterkb.platform.saas.SaasIntegrationService.reportContent(
                    planName, channelName, status, passed + failed, passed, failed);
            saasIntegrationService.pushToEnabled("DEVICE_REPORT", title, content);
            if (!"DONE".equals(status)) {
                saasIntegrationService.pushToEnabled("DEVICE_ALARM",
                        "设备通讯告警 · " + planName + " · " + status,
                        "❌ **" + planName + "** 执行异常，需要人工介入。\n\n"
                                + "- 通道：" + channelName + "\n"
                                + "- 状态：`" + status + "`\n"
                                + "- 失败步骤：" + failed + "\n"
                                + "- 原因：" + (run.getErrorMsg() == null ? "未知" : run.getErrorMsg()));
            }
        } catch (Exception e) {
            log.warn("设备测试报告推送失败 runId={}: {}", run.getId(), e.getMessage());
        }
    }

    // ==================== 断言 ====================

    private AssertionResult evaluate(List<AssertDto> assertions, FrameCodec.ParseResult parsed) {
        if (assertions == null || assertions.isEmpty()) {
            if (!parsed.errors.isEmpty()) {
                return AssertionResult.fail("报文解析失败：" + String.join("；", parsed.errors));
            }
            if (parsed.fields.stream().anyMatch(f -> Boolean.TRUE.equals(f.checksum) 
                    && Boolean.FALSE.equals(f.checksumValid))) {
                return AssertionResult.fail("校验字段不匹配");
            }
            return AssertionResult.ok("无断言，报文解析通过");
        }
        Map<String, FrameCodec.FieldView> byName = new LinkedHashMap<>();
        for (FrameCodec.FieldView f : parsed.fields) {
            byName.put(f.name, f);
        }
        for (AssertDto a : assertions) {
            FrameCodec.FieldView f = byName.get(a.getField());
            if (f == null) {
                return AssertionResult.fail("断言字段不存在：" + a.getField());
            }
            String actual = f.valueText == null ? "" : f.valueText;
            boolean ok = switch (a.getOp() == null ? "eq" : a.getOp().toLowerCase()) {
                case "eq", "equals" -> actual.equals(a.getValue() == null ? "" : a.getValue());
                case "neq", "ne" -> !actual.equals(a.getValue() == null ? "" : a.getValue());
                case "contains" -> actual.contains(a.getValue() == null ? "" : a.getValue());
                case "nonempty" -> !actual.isBlank();
                case "exists" -> true;
                case "gt" -> compare(actual, a.getValue()) > 0;
                case "lt" -> compare(actual, a.getValue()) < 0;
                case "gte", "ge" -> compare(actual, a.getValue()) >= 0;
                case "lte", "le" -> compare(actual, a.getValue()) <= 0;
                case "crc_valid", "checksum_ok" -> !Boolean.FALSE.equals(f.checksumValid);
                default -> false;
            };
            if (!ok) {
                return AssertionResult.fail("断言失败：" + a.getField() + " " + a.getOp() + " "
                        + a.getValue() + "，实际 " + actual);
            }
        }
        return AssertionResult.ok("全部断言通过");
    }

    private double compare(String actual, String expected) {
        return parseDouble(actual) - parseDouble(expected);
    }

    private double parseDouble(String s) {
        try {
            return Double.parseDouble(s.trim());
        } catch (Exception e) {
            return Double.NaN;
        }
    }

    private record AssertionResult(boolean passed, String message) {
        private static AssertionResult ok(String msg) {
            return new AssertionResult(true, msg);
        }

        private static AssertionResult fail(String msg) {
            return new AssertionResult(false, msg);
        }
    }
}
