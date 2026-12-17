package com.meterkb.platform.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.meterkb.platform.common.BusinessException;
import com.meterkb.platform.common.PageResult;
import com.meterkb.platform.dto.Requests;
import com.meterkb.platform.entity.EvalCase;
import com.meterkb.platform.entity.EvalRun;
import com.meterkb.platform.mapper.EvalCaseMapper;
import com.meterkb.platform.mapper.EvalRunMapper;
import com.meterkb.platform.security.LoginUser;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * 评测 & 质控服务：评测用例管理、发起批量评测、查看批次结果、人工打分。
 */
@Service
@RequiredArgsConstructor
public class EvalService {

    private final EvalCaseMapper caseMapper;
    private final EvalRunMapper runMapper;
    private final EvalResultService evalResultService;
    private final EvalRunner evalRunner;

    // ------------------------------------------------------------------ //
    // 用例管理
    // ------------------------------------------------------------------ //
    public PageResult<Map<String, Object>> pageCases(String group, String keyword, int page, int size) {
        LoginUser.requireAdmin();
        LambdaQueryWrapper<EvalCase> wrapper = new LambdaQueryWrapper<>();
        if (group != null && !group.isBlank()) {
            wrapper.eq(EvalCase::getGroupName, group);
        }
        if (keyword != null && !keyword.isBlank()) {
            wrapper.like(EvalCase::getQuestion, keyword);
        }
        wrapper.orderByDesc(EvalCase::getCreateTime);
        Page<EvalCase> result = caseMapper.selectPage(new Page<>(page, size), wrapper);
        return new PageResult<>(
                result.getRecords().stream().map(this::caseVo).toList(),
                result.getTotal());
    }

    /** 全部分组名（去重），供前端筛选 */
    public List<String> groups() {
        LoginUser.requireAdmin();
        return caseMapper.selectList(new LambdaQueryWrapper<EvalCase>()
                        .select(EvalCase::getGroupName))
                .stream()
                .map(EvalCase::getGroupName)
                .filter(g -> g != null && !g.isBlank())
                .distinct()
                .sorted()
                .toList();
    }

    public Map<String, Object> createCase(Requests.EvalCaseSave req) {
        LoginUser.requireAdmin();
        EvalCase c = new EvalCase();
        apply(c, req);
        caseMapper.insert(c);
        return caseVo(c);
    }

    public Map<String, Object> updateCase(Long id, Requests.EvalCaseSave req) {
        LoginUser.requireAdmin();
        EvalCase c = caseNotNull(id);
        apply(c, req);
        caseMapper.updateById(c);
        return caseVo(c);
    }

    public void deleteCase(Long id) {
        LoginUser.requireAdmin();
        caseNotNull(id);
        caseMapper.deleteById(id);
    }

    private void apply(EvalCase c, Requests.EvalCaseSave req) {
        c.setQuestion(req.question.trim());
        c.setGroupName(req.groupName == null || req.groupName.isBlank() ? "通用" : req.groupName.trim());
        c.setExpectedAnswer(req.expectedAnswer);
        c.setExpectedDocs(req.expectedDocs);
        c.setEnabled(req.enabled == null || req.enabled ? 1 : 0);
    }

    public EvalCase caseNotNull(Long id) {
        EvalCase c = caseMapper.selectById(id);
        if (c == null) {
            throw new BusinessException("评测用例不存在");
        }
        return c;
    }

    private Map<String, Object> caseVo(EvalCase c) {
        Map<String, Object> vo = new HashMap<>();
        vo.put("id", c.getId());
        vo.put("groupName", c.getGroupName());
        vo.put("question", c.getQuestion());
        vo.put("expectedAnswer", c.getExpectedAnswer());
        vo.put("expectedDocs", c.getExpectedDocs());
        vo.put("enabled", c.getEnabled());
        vo.put("createTime", c.getCreateTime());
        return vo;
    }

    // ------------------------------------------------------------------ //
    // 评测批次
    // ------------------------------------------------------------------ //
    /** 发起批量评测：落 RUNNING 批次后异步执行，立即返回批次信息 */
    public Map<String, Object> createRun(Requests.EvalRunCreate req) {
        LoginUser.requireAdmin();
        List<EvalCase> cases = loadCases(req);
        if (cases.isEmpty()) {
            throw new BusinessException("没有可用的评测用例");
        }
        String mode = req.mode == null ? "deep" : req.mode;
        int k = req.k == null || req.k <= 0 ? 5 : req.k;

        EvalRun run = new EvalRun();
        run.setName(req.name == null || req.name.isBlank() ? ("评测批次@" + mode) : req.name.trim());
        run.setStatus(EvalRun.RUNNING);
        run.setMode(mode);
        run.setK(k);
        run.setCaseCount(cases.size());
        run.setCreatedBy(LoginUser.current().id());
        runMapper.insert(run);

        List<Map<String, Object>> aiCases = cases.stream().map(this::toAiCase).toList();
        evalRunner.execute(run.getId(), aiCases, mode, k);
        return runVo(runMapper.selectById(run.getId()), null);
    }

    private List<EvalCase> loadCases(Requests.EvalRunCreate req) {
        LambdaQueryWrapper<EvalCase> wrapper = new LambdaQueryWrapper<>();
        wrapper.eq(EvalCase::getEnabled, 1);
        if (req.group != null && !req.group.isBlank()) {
            wrapper.eq(EvalCase::getGroupName, req.group);
        }
        if (req.caseIds != null && !req.caseIds.isEmpty()) {
            wrapper.in(EvalCase::getId, req.caseIds);
        }
        wrapper.orderByAsc(EvalCase::getId);
        return caseMapper.selectList(wrapper);
    }

    /** AI 服务入参：expected_docs 传数组 */
    private Map<String, Object> toAiCase(EvalCase c) {
        Map<String, Object> m = new HashMap<>();
        m.put("id", c.getId());
        m.put("group", c.getGroupName());
        m.put("question", c.getQuestion());
        m.put("expected_answer", c.getExpectedAnswer() == null ? "" : c.getExpectedAnswer());
        m.put("expected_docs", splitDocs(c.getExpectedDocs()));
        return m;
    }

    private List<String> splitDocs(String docs) {
        if (docs == null || docs.isBlank()) {
            return List.of();
        }
        return Arrays.stream(docs.split("[,，、;；]"))
                .map(String::trim)
                .filter(s -> !s.isEmpty())
                .distinct()
                .toList();
    }

    public PageResult<Map<String, Object>> pageRuns(int page, int size) {
        LoginUser.requireAdmin();
        Page<EvalRun> result = runMapper.selectPage(new Page<>(page, size),
                new LambdaQueryWrapper<EvalRun>().orderByDesc(EvalRun::getCreateTime));
        return new PageResult<>(
                result.getRecords().stream().map(r -> runVo(r, null)).toList(),
                result.getTotal());
    }

    /** 批次详情：批次聚合 + 逐条结果 */
    public Map<String, Object> runDetail(Long id) {
        LoginUser.requireAdmin();
        EvalRun run = runMapper.selectById(id);
        if (run == null) {
            throw new BusinessException("评测批次不存在");
        }
        return runVo(run, evalResultService.listByRun(id));
    }

    public void deleteRun(Long id) {
        LoginUser.requireAdmin();
        runMapper.deleteById(id);
        evalResultService.deleteByRun(id);
    }

    // ------------------------------------------------------------------ //
    // 人工评测
    // ------------------------------------------------------------------ //
    public Map<String, Object> score(Requests.ManualScore req) {
        LoginUser.requireAdmin();
        return evalResultService.score(req);
    }

    // ------------------------------------------------------------------ //
    // 视图装配
    // ------------------------------------------------------------------ //
    private Map<String, Object> runVo(EvalRun run, List<Map<String, Object>> results) {
        Map<String, Object> vo = new HashMap<>();
        vo.put("id", run.getId());
        vo.put("name", run.getName());
        vo.put("status", run.getStatus());
        vo.put("mode", run.getMode());
        vo.put("k", run.getK());
        vo.put("caseCount", run.getCaseCount());
        vo.put("passCount", run.getPassCount());
        vo.put("passRate", run.getPassRate());
        vo.put("avgRecall", run.getAvgRecall());
        vo.put("avgPrecision", run.getAvgPrecision());
        vo.put("avgMrr", run.getAvgMrr());
        vo.put("avgBleu", run.getAvgBleu());
        vo.put("avgRouge", run.getAvgRouge());
        vo.put("avgCitation", run.getAvgCitation());
        vo.put("avgHallucination", run.getAvgHallucination());
        vo.put("errorMsg", run.getErrorMsg());
        vo.put("createTime", run.getCreateTime());
        vo.put("results", results);
        return vo;
    }

}
