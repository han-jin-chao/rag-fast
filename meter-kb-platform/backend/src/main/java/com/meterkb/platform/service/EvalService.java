package com.meterkb.platform.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.meterkb.platform.common.BusinessException;
import com.meterkb.platform.common.PageResult;
import com.meterkb.platform.dto.Requests;
import com.meterkb.platform.entity.EvalCase;
import com.meterkb.platform.entity.EvalPlan;
import com.meterkb.platform.entity.EvalRun;
import com.meterkb.platform.mapper.EvalCaseMapper;
import com.meterkb.platform.mapper.EvalPlanMapper;
import com.meterkb.platform.mapper.EvalRunMapper;
import com.meterkb.platform.security.LoginUser;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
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
    private final EvalPlanMapper planMapper;
    private final EvalResultService evalResultService;
    private final EvalRunner evalRunner;

    // ------------------------------------------------------------------ //
    // 用例管理
    // ------------------------------------------------------------------ //
    public PageResult<Map<String, Object>> pageCases(
            String group, String keyword, String source, String category, String priority, int page, int size) {
        LoginUser.requireAdmin();
        LambdaQueryWrapper<EvalCase> wrapper = new LambdaQueryWrapper<>();
        if (group != null && !group.isBlank()) {
            wrapper.eq(EvalCase::getGroupName, group);
        }
        if (keyword != null && !keyword.isBlank()) {
            wrapper.like(EvalCase::getQuestion, keyword);
        }
        if (source != null && !source.isBlank()) {
            wrapper.eq(EvalCase::getSource, source);
        }
        if (category != null && !category.isBlank()) {
            wrapper.eq(EvalCase::getCategory, category);
        }
        if (priority != null && !priority.isBlank()) {
            wrapper.eq(EvalCase::getPriority, priority);
        }
        wrapper.orderByDesc(EvalCase::getCreateTime);
        Page<EvalCase> result = caseMapper.selectPage(new Page<>(page, size), wrapper);
        return new PageResult<>(
                result.getRecords().stream().map(this::caseVo).toList(),
                result.getTotal());
    }

    /** 分组预设：内置业务分组的用途说明 + 当前用例数，供前端引导用户理解分组价值 */
    public List<Map<String, Object>> groupPresets() {
        LoginUser.requireAdmin();
        Map<String, Long> counts = caseMapper.selectList(new LambdaQueryWrapper<EvalCase>()
                        .select(EvalCase::getGroupName))
                .stream()
                .map(EvalCase::getGroupName)
                .filter(g -> g != null && !g.isBlank())
                .collect(java.util.stream.Collectors.groupingBy(g -> g, java.util.stream.Collectors.counting()));
        List<Map<String, String>> presets = List.of(
                Map.of("name", "故障类", "description",
                        "电表/终端常见故障现象、原因与处理步骤，验证诊断类问答的召回与处置建议是否准确。"),
                Map.of("name", "协议类", "description",
                        "通信协议（DL/T645、IEC 62056 等）帧结构、字段含义与常见问题，验证协议细节检索。"),
                Map.of("name", "校准规范类", "description",
                        "检定规程/校准规范中的指标、方法与判定阈值，验证数值与规程条款的准确引用。"),
                Map.of("name", "安全合规类", "description",
                        "安全操作、合规要求与责任边界，验证高风险问题的合规表述与拒答能力。"),
                Map.of("name", "通用", "description",
                        "不属于以上业务类别的常规问题，作为基础问答能力基线。")
        );
        return presets.stream().map(p -> {
            Map<String, Object> vo = new HashMap<>();
            vo.put("name", p.get("name"));
            vo.put("description", p.get("description"));
            vo.put("caseCount", counts.getOrDefault(p.get("name"), 0L));
            return vo;
        }).toList();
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
        // 来源：默认人工创建；由对话评测轨迹沉淀时为 chat
        c.setSource(req.source == null || req.source.isBlank() ? "manual" : req.source.trim());
        // 扩展字段：null 安全，空白归一为 null；部分字段给默认值
        c.setCaseCode(trimToNull(req.caseCode));
        c.setCategory(trimToNull(req.category));
        c.setPriority(trimToNull(req.priority));
        c.setPrecondition(trimToNull(req.precondition));
        c.setAcceptanceCriteria(trimToNull(req.acceptanceCriteria));
        String owner = trimToNull(req.owner);
        c.setOwner(owner == null ? "评测组" : owner);
        c.setTags(trimToNull(req.tags));
        c.setDifficulty(trimToNull(req.difficulty));
        String testType = trimToNull(req.testType);
        c.setTestType(testType == null ? "评测" : testType);
        String version = trimToNull(req.version);
        c.setVersion(version == null ? "1.0" : version);
        String status = trimToNull(req.status);
        c.setStatus(status == null ? "active" : status);
    }

    /** 去空白：null / 空白返回 null，否则返回 trim 后的值 */
    private String trimToNull(String value) {
        return value == null || value.isBlank() ? null : value.trim();
    }

    /** 批量导入用例：跳过空问题，逐条落库并收集单条异常 */
    public Map<String, Object> importCases(List<Requests.EvalCaseSave> cases) {
        LoginUser.requireAdmin();
        int total = cases == null ? 0 : cases.size();
        int imported = 0;
        int skipped = 0;
        List<String> errors = new java.util.ArrayList<>();
        if (cases != null) {
            for (int i = 0; i < cases.size(); i++) {
                Requests.EvalCaseSave req = cases.get(i);
                if (req == null || req.question == null || req.question.isBlank()) {
                    skipped++;
                    continue;
                }
                try {
                    EvalCase c = new EvalCase();
                    apply(c, req);
                    caseMapper.insert(c);
                    imported++;
                } catch (Exception ex) {
                    errors.add("第 " + (i + 1) + " 条导入失败：" + ex.getMessage());
                }
            }
        }
        Map<String, Object> result = new HashMap<>();
        result.put("imported", imported);
        result.put("skipped", skipped);
        result.put("errors", errors);
        result.put("total", total);
        return result;
    }

    /** 用例统计：按分组 / 分类 / 优先级 / 状态分组计数，count 降序，空值归入「未分类」 */
    public Map<String, Object> caseStats() {
        LoginUser.requireAdmin();
        List<EvalCase> cases = caseMapper.selectList(new LambdaQueryWrapper<EvalCase>()
                .select(EvalCase::getGroupName, EvalCase::getCategory, EvalCase::getPriority, EvalCase::getStatus));
        Map<String, Object> result = new HashMap<>();
        result.put("total", cases.size());
        result.put("byGroup", countBy(cases, EvalCase::getGroupName));
        result.put("byCategory", countBy(cases, EvalCase::getCategory));
        result.put("byPriority", countBy(cases, EvalCase::getPriority));
        result.put("byStatus", countBy(cases, EvalCase::getStatus));
        return result;
    }

    /** 按给定字段分组计数，count 降序；null / 空白归入「未分类」 */
    private List<Map<String, Object>> countBy(
            List<EvalCase> cases, java.util.function.Function<EvalCase, String> getter) {
        Map<String, Long> counts = cases.stream()
                .map(getter)
                .map(v -> v == null || v.isBlank() ? "未分类" : v)
                .collect(java.util.stream.Collectors.groupingBy(v -> v, java.util.stream.Collectors.counting()));
        return counts.entrySet().stream()
                .sorted((a, b) -> Long.compare(b.getValue(), a.getValue()))
                .map(e -> {
                    Map<String, Object> m = new HashMap<>();
                    m.put("name", e.getKey());
                    m.put("count", e.getValue());
                    return m;
                })
                .toList();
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
        vo.put("source", c.getSource() == null ? "manual" : c.getSource());
        vo.put("caseCode", c.getCaseCode());
        vo.put("category", c.getCategory());
        vo.put("priority", c.getPriority());
        vo.put("precondition", c.getPrecondition());
        vo.put("acceptanceCriteria", c.getAcceptanceCriteria());
        vo.put("owner", c.getOwner());
        vo.put("tags", c.getTags());
        vo.put("difficulty", c.getDifficulty());
        vo.put("testType", c.getTestType());
        vo.put("version", c.getVersion());
        vo.put("status", c.getStatus());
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
        // 关联评测方案：优先用请求里的方案名，否则回查方案表快照
        if (req.planId != null) {
            run.setPlanId(req.planId);
            EvalPlan plan = planMapper.selectById(req.planId);
            run.setPlanName(plan == null ? null : plan.getName());
        }
        if (run.getPlanName() == null && req.planName != null && !req.planName.isBlank()) {
            run.setPlanName(req.planName.trim());
        }
        List<Map<String, Object>> aiCases = cases.stream().map(this::toAiCase).toList();
        return startRun(run, aiCases, mode, k);
    }

    /** 一键评测：默认 deep / k=5，对全部或指定分组的启用用例直接发起评测 */
    public Map<String, Object> quickRun(String group) {
        Requests.EvalRunCreate req = new Requests.EvalRunCreate();
        req.mode = "deep";
        req.k = 5;
        req.group = group;
        req.name = "一键评测 " + LocalDateTime.now().format(DateTimeFormatter.ofPattern("MM-dd HH:mm"));
        return createRun(req);
    }

    /** 用显式用例发起评测（供对话评测等内部场景复用），返回批次信息 */
    public Map<String, Object> createRunFromCases(
            List<Map<String, Object>> aiCases, String name, String mode, int k, String planName) {
        LoginUser.requireAdmin();
        if (aiCases == null || aiCases.isEmpty()) {
            throw new BusinessException("没有可用的评测用例");
        }
        EvalRun run = new EvalRun();
        run.setName(name);
        run.setStatus(EvalRun.RUNNING);
        run.setMode(mode);
        run.setK(k);
        run.setCaseCount(aiCases.size());
        run.setCreatedBy(LoginUser.current().id());
        if (planName != null && !planName.isBlank()) {
            run.setPlanName(planName.trim());
        }
        return startRun(run, aiCases, mode, k);
    }

    /** 落库批次并异步执行，返回批次视图 */
    private Map<String, Object> startRun(
            EvalRun run, List<Map<String, Object>> aiCases, String mode, int k) {
        runMapper.insert(run);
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
        vo.put("planId", run.getPlanId());
        vo.put("planName", run.getPlanName());
        vo.put("createTime", run.getCreateTime());
        vo.put("results", results);
        return vo;
    }

}
