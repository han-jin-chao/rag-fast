package com.ecomai.platform.eval.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.ecomai.platform.common.BusinessException;
import com.ecomai.platform.common.PageResult;
import com.ecomai.platform.dto.Requests;
import com.ecomai.platform.eval.entity.EvalCase;
import com.ecomai.platform.eval.entity.EvalResult;
import com.ecomai.platform.eval.entity.EvalRun;
import com.ecomai.platform.eval.mapper.EvalCaseMapper;
import com.ecomai.platform.eval.mapper.EvalResultMapper;
import com.ecomai.platform.eval.mapper.EvalRunMapper;
import com.ecomai.platform.security.SecurityUtils;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;

/** 评测服务：用例 / 运行 / 人工评分。执行逻辑见 EvalRunner（本地规则打分）。 */
@Service
@RequiredArgsConstructor
public class EvalService extends ServiceImpl<EvalRunMapper, EvalRun> {

    private static final DateTimeFormatter TIME = DateTimeFormatter.ofPattern("MMdd-HHmmss");

    private final EvalCaseMapper evalCaseMapper;
    private final EvalResultMapper evalResultMapper;
    private final EvalRunner evalRunner;

    public List<String> groups() {
        return evalCaseMapper.selectList(new LambdaQueryWrapper<EvalCase>()
                        .select(EvalCase::getGroupName)
                        .isNotNull(EvalCase::getGroupName))
                .stream().map(EvalCase::getGroupName).distinct().sorted().collect(Collectors.toList());
    }

    public PageResult<EvalCase> pageCases(String group, String keyword, String source, int page, int size) {
        LambdaQueryWrapper<EvalCase> wrapper = new LambdaQueryWrapper<EvalCase>()
                .eq(group != null && !group.isBlank(), EvalCase::getGroupName, group)
                .like(keyword != null && !keyword.isBlank(), EvalCase::getQuestion, keyword)
                .eq(source != null && !source.isBlank(), EvalCase::getSource, source)
                .orderByDesc(EvalCase::getId);
        Page<EvalCase> result = evalCaseMapper.selectPage(new Page<>(page, size), wrapper);
        return PageResult.of(result.getRecords(), result.getTotal());
    }

    public EvalCase createCase(Requests.EvalCaseSave req) {
        SecurityUtils.requireAdmin();
        EvalCase c = new EvalCase();
        c.setQuestion(req.getQuestion());
        c.setGroupName(req.getGroupName() == null || req.getGroupName().isBlank() ? "默认分组" : req.getGroupName());
        c.setExpected(req.getExpected());
        c.setExpectDocs(req.getExpectDocs());
        c.setSource(req.getSource() == null || req.getSource().isBlank() ? "manual" : req.getSource());
        c.setEnabled(req.getEnabled() == null ? 1 : (Boolean.TRUE.equals(req.getEnabled()) ? 1 : 0));
        evalCaseMapper.insert(c);
        return c;
    }

    public EvalCase updateCase(Long id, Requests.EvalCaseSave req) {
        SecurityUtils.requireAdmin();
        EvalCase c = evalCaseMapper.selectById(id);
        if (c == null) {
            throw new BusinessException("用例不存在");
        }
        if (req.getQuestion() != null) {
            c.setQuestion(req.getQuestion());
        }
        if (req.getGroupName() != null) {
            c.setGroupName(req.getGroupName().isBlank() ? "默认分组" : req.getGroupName());
        }
        if (req.getExpected() != null) {
            c.setExpected(req.getExpected());
        }
        if (req.getExpectDocs() != null) {
            c.setExpectDocs(req.getExpectDocs());
        }
        if (req.getSource() != null) {
            c.setSource(req.getSource());
        }
        if (req.getEnabled() != null) {
            c.setEnabled(Boolean.TRUE.equals(req.getEnabled()) ? 1 : 0);
        }
        evalCaseMapper.updateById(c);
        return c;
    }

    @Transactional
    public void deleteCase(Long id) {
        SecurityUtils.requireAdmin();
        if (evalCaseMapper.selectById(id) == null) {
            throw new BusinessException("用例不存在");
        }
        evalCaseMapper.deleteById(id);
    }

    public EvalRun createRun(Requests.EvalRunCreate req) {
        List<Long> caseIds = resolveCaseIds(req.getCaseIds(), req.getGroup());
        if (caseIds.isEmpty()) {
            throw new BusinessException("没有可执行的用例");
        }
        String mode = req.getMode() == null || req.getMode().isBlank() ? "fast" : req.getMode();
        EvalRun run = new EvalRun();
        run.setPlanId(req.getPlanId());
        run.setMode(mode);
        run.setStatus("RUNNING");
        run.setTotal(caseIds.size());
        run.setPassed(0);
        run.setAvgScore(0f);
        save(run);
        evalRunner.execute(run.getId(), caseIds, mode);
        return run;
    }

    public EvalRun quickRun(String group) {
        Requests.EvalRunCreate req = new Requests.EvalRunCreate();
        req.setName("快速评测-" + LocalDateTime.now().format(TIME));
        req.setMode("fast");
        req.setGroup(group);
        return createRun(req);
    }

    private List<Long> resolveCaseIds(List<Long> caseIds, String group) {
        if (caseIds != null && !caseIds.isEmpty()) {
            return caseIds;
        }
        LambdaQueryWrapper<EvalCase> wrapper = new LambdaQueryWrapper<EvalCase>()
                .eq(EvalCase::getEnabled, 1);
        if (group != null && !group.isBlank()) {
            wrapper.eq(EvalCase::getGroupName, group);
        }
        return evalCaseMapper.selectList(wrapper).stream().map(EvalCase::getId).collect(Collectors.toList());
    }

    public PageResult<EvalRun> pageRuns(String status, int page, int size) {
        LambdaQueryWrapper<EvalRun> wrapper = new LambdaQueryWrapper<EvalRun>()
                .eq(status != null && !status.isBlank(), EvalRun::getStatus, status)
                .orderByDesc(EvalRun::getId);
        Page<EvalRun> result = page(new Page<>(page, size), wrapper);
        return PageResult.of(result.getRecords(), result.getTotal());
    }

    public Map<String, Object> runDetail(Long id) {
        EvalRun run = getById(id);
        if (run == null) {
            throw new BusinessException("运行不存在");
        }
        List<EvalResult> results = evalResultMapper.selectList(
                new LambdaQueryWrapper<EvalResult>().eq(EvalResult::getRunId, id).orderByAsc(EvalResult::getId));
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("run", run);
        data.put("results", results);
        return data;
    }

    @Transactional
    public void deleteRun(Long id) {
        if (getById(id) == null) {
            throw new BusinessException("运行不存在");
        }
        evalResultMapper.delete(new LambdaQueryWrapper<EvalResult>().eq(EvalResult::getRunId, id));
        removeById(id);
    }

    public EvalResult score(Long resultId, Requests.ManualScore req) {
        EvalResult result = evalResultMapper.selectById(resultId);
        if (result == null) {
            throw new BusinessException("结果不存在");
        }
        result.setManualScore(req.getScore() == null ? null : req.getScore().floatValue());
        evalResultMapper.updateById(result);
        return result;
    }
}
