package com.meterkb.platform.controller;

import com.meterkb.platform.common.PageResult;
import com.meterkb.platform.common.Result;
import com.meterkb.platform.dto.Requests;
import com.meterkb.platform.security.LoginUser;
import com.meterkb.platform.service.ChatEvalTraceService;
import com.meterkb.platform.service.EvalPlanService;
import com.meterkb.platform.service.EvalService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;
import java.util.Map;

/**
 * 评测 & 质控平台（管理员）：用例集管理、批量评测、结果与人工打分。
 */
@RestController
@RequestMapping("/api/eval")
@RequiredArgsConstructor
public class EvalController {

    private final EvalService evalService;
    private final EvalPlanService evalPlanService;
    private final ChatEvalTraceService chatEvalTraceService;

    @GetMapping("/groups")
    public Result<List<String>> groups() {
        return Result.ok(evalService.groups());
    }

    /** 分组预设：内置业务分组的用途说明 + 用例数，帮助用户理解「用例分组」的价值 */
    @GetMapping("/group-presets")
    public Result<List<Map<String, Object>>> groupPresets() {
        return Result.ok(evalService.groupPresets());
    }

    @GetMapping("/cases")
    public Result<PageResult<Map<String, Object>>> cases(
            @RequestParam(required = false) String group,
            @RequestParam(required = false) String keyword,
            @RequestParam(required = false) String source,
            @RequestParam(required = false) String category,
            @RequestParam(required = false) String priority,
            @RequestParam(defaultValue = "1") int page,
            @RequestParam(defaultValue = "10") int size) {
        return Result.ok(evalService.pageCases(group, keyword, source, category, priority, page, size));
    }

    /** 批量导入用例 */
    @PostMapping("/cases/import")
    public Result<Map<String, Object>> importCases(@Valid @RequestBody Requests.EvalCaseImport req) {
        return Result.ok(evalService.importCases(req.cases));
    }

    /** 用例统计（用 /case-stats 而非 /cases/stats，避免与 /cases/{id} 的 Long 路径变量冲突） */
    @GetMapping("/case-stats")
    public Result<Map<String, Object>> caseStats() {
        return Result.ok(evalService.caseStats());
    }

    @PostMapping("/cases")
    public Result<Map<String, Object>> createCase(@Valid @RequestBody Requests.EvalCaseSave req) {
        return Result.ok(evalService.createCase(req));
    }

    @PutMapping("/cases/{id}")
    public Result<Map<String, Object>> updateCase(
            @PathVariable Long id, @Valid @RequestBody Requests.EvalCaseSave req) {
        return Result.ok(evalService.updateCase(id, req));
    }

    @DeleteMapping("/cases/{id}")
    public Result<Void> deleteCase(@PathVariable Long id) {
        evalService.deleteCase(id);
        return Result.ok();
    }

    @PostMapping("/runs")
    public Result<Map<String, Object>> createRun(@Valid @RequestBody Requests.EvalRunCreate req) {
        return Result.ok(evalService.createRun(req));
    }

    /** 一键评测：默认参数（deep / k=5），对全部或指定分组启用用例直接发起 */
    @PostMapping("/quick")
    public Result<Map<String, Object>> quickRun(@RequestParam(required = false) String group) {
        return Result.ok(evalService.quickRun(group));
    }

    /** 一键评测某个会话：把该会话的评测轨迹跑成评测批次（仅管理员） */
    @PostMapping("/conversations/{id}/evaluate")
    public Result<Map<String, Object>> evaluateConversation(@PathVariable Long id) {
        return Result.ok(chatEvalTraceService.evaluateConversation(id));
    }

    @GetMapping("/runs")
    public Result<PageResult<Map<String, Object>>> runs(
            @RequestParam(defaultValue = "1") int page,
            @RequestParam(defaultValue = "10") int size) {
        return Result.ok(evalService.pageRuns(page, size));
    }

    @GetMapping("/runs/{id}")
    public Result<Map<String, Object>> runDetail(@PathVariable Long id) {
        return Result.ok(evalService.runDetail(id));
    }

    @DeleteMapping("/runs/{id}")
    public Result<Void> deleteRun(@PathVariable Long id) {
        evalService.deleteRun(id);
        return Result.ok();
    }

    /** 人工评测打分 */
    @PutMapping("/results/{resultId}/score")
    public Result<Map<String, Object>> score(
            @PathVariable Long resultId, @Valid @RequestBody Requests.ManualScore req) {
        req.resultId = resultId;
        return Result.ok(evalService.score(req));
    }

    // ------------------------------------------------------------------ //
    // 评测方案：把一组评测参数沉淀为可复用方案
    // ------------------------------------------------------------------ //
    @GetMapping("/plans")
    public Result<List<Map<String, Object>>> plans() {
        LoginUser.requireAdmin();
        return Result.ok(evalPlanService.list());
    }

    @GetMapping("/plans/{id}")
    public Result<Map<String, Object>> planDetail(@PathVariable Long id) {
        LoginUser.requireAdmin();
        return Result.ok(evalPlanService.detail(id));
    }

    @PostMapping("/plans")
    public Result<Map<String, Object>> createPlan(@Valid @RequestBody Requests.EvalPlanSave req) {
        LoginUser.requireAdmin();
        return Result.ok(evalPlanService.save(req, LoginUser.current().id()));
    }

    @PutMapping("/plans/{id}")
    public Result<Map<String, Object>> updatePlan(
            @PathVariable Long id, @Valid @RequestBody Requests.EvalPlanSave req) {
        LoginUser.requireAdmin();
        req.id = id;
        return Result.ok(evalPlanService.save(req, LoginUser.current().id()));
    }

    @DeleteMapping("/plans/{id}")
    public Result<Void> deletePlan(@PathVariable Long id) {
        LoginUser.requireAdmin();
        evalPlanService.delete(id);
        return Result.ok();
    }
}
