package com.ecomai.platform.eval.controller;

import com.ecomai.platform.aop.OperationLog;
import com.ecomai.platform.common.PageResult;
import com.ecomai.platform.common.Result;
import com.ecomai.platform.dto.Requests;
import com.ecomai.platform.eval.entity.EvalCase;
import com.ecomai.platform.eval.entity.EvalPlan;
import com.ecomai.platform.eval.entity.EvalResult;
import com.ecomai.platform.eval.entity.EvalRun;
import com.ecomai.platform.eval.service.EvalPlanService;
import com.ecomai.platform.eval.service.EvalService;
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

/** 评测：用例 / 运行 / 方案 / 人工评分。 */
@RestController
@RequestMapping("/api/eval")
@RequiredArgsConstructor
public class EvalController {

    private final EvalService evalService;
    private final EvalPlanService evalPlanService;

    @OperationLog(value = "评测分组", module = "评测")
    @GetMapping("/groups")
    public Result<List<String>> groups() {
        return Result.ok(evalService.groups());
    }

    @OperationLog(value = "用例列表", module = "评测")
    @GetMapping("/cases")
    public Result<PageResult<EvalCase>> cases(@RequestParam(required = false) String group,
                                        @RequestParam(required = false) String keyword,
                                        @RequestParam(required = false) String source,
                                        @RequestParam(defaultValue = "1") int page,
                                        @RequestParam(defaultValue = "10") int size) {
        return Result.ok(evalService.pageCases(group, keyword, source, page, size));
    }

    @OperationLog(value = "新增用例", module = "评测")
    @PostMapping("/cases")
    public Result<EvalCase> createCase(@Valid @RequestBody Requests.EvalCaseSave req) {
        return Result.ok(evalService.createCase(req));
    }

    @OperationLog(value = "更新用例", module = "评测")
    @PutMapping("/cases/{id}")
    public Result<EvalCase> updateCase(@PathVariable Long id, @Valid @RequestBody Requests.EvalCaseSave req) {
        return Result.ok(evalService.updateCase(id, req));
    }

    @OperationLog(value = "删除用例", module = "评测")
    @DeleteMapping("/cases/{id}")
    public Result<Boolean> deleteCase(@PathVariable Long id) {
        evalService.deleteCase(id);
        return Result.ok(true);
    }

    @OperationLog(value = "运行记录", module = "评测")
    @GetMapping("/runs")
    public Result<PageResult<EvalRun>> runs(@RequestParam(required = false) String status,
                                      @RequestParam(defaultValue = "1") int page,
                                      @RequestParam(defaultValue = "10") int size) {
        return Result.ok(evalService.pageRuns(status, page, size));
    }

    @OperationLog(value = "创建评测运行", module = "评测")
    @PostMapping("/runs")
    public Result<EvalRun> createRun(@RequestBody(required = false) Requests.EvalRunCreate req) {
        return Result.ok(evalService.createRun(req == null ? new Requests.EvalRunCreate() : req));
    }

    @OperationLog(value = "运行详情", module = "评测")
    @GetMapping("/runs/{id}")
    public Result<Map<String, Object>> runDetail(@PathVariable Long id) {
        return Result.ok(evalService.runDetail(id));
    }

    @OperationLog(value = "删除运行", module = "评测")
    @DeleteMapping("/runs/{id}")
    public Result<Boolean> deleteRun(@PathVariable Long id) {
        evalService.deleteRun(id);
        return Result.ok(true);
    }

    @OperationLog(value = "快速评测", module = "评测")
    @PostMapping("/quick")
    public Result<EvalRun> quick(@RequestParam(required = false) String group) {
        return Result.ok(evalService.quickRun(group));
    }

    @OperationLog(value = "评测方案列表", module = "评测")
    @GetMapping("/plans")
    public Result<List<EvalPlan>> plans() {
        return Result.ok(evalPlanService.list());
    }

    @OperationLog(value = "保存评测方案", module = "评测")
    @PostMapping("/plans")
    public Result<EvalPlan> savePlan(@Valid @RequestBody Requests.EvalPlanSave req) {
        return Result.ok(evalPlanService.save(req));
    }

    @OperationLog(value = "更新评测方案", module = "评测")
    @PutMapping("/plans/{id}")
    public Result<EvalPlan> updatePlan(@PathVariable Long id, @Valid @RequestBody Requests.EvalPlanSave req) {
        req.setId(id);
        return Result.ok(evalPlanService.save(req));
    }

    @OperationLog(value = "删除评测方案", module = "评测")
    @DeleteMapping("/plans/{id}")
    public Result<Boolean> deletePlan(@PathVariable Long id) {
        evalPlanService.delete(id);
        return Result.ok(true);
    }

    @OperationLog(value = "人工评分", module = "评测")
    @PutMapping("/results/{id}/score")
    public Result<EvalResult> score(@PathVariable Long id, @RequestBody Requests.ManualScore req) {
        return Result.ok(evalService.score(id, req));
    }
}
