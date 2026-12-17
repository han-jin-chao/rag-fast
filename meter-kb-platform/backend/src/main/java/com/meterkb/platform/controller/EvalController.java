package com.meterkb.platform.controller;

import com.meterkb.platform.common.PageResult;
import com.meterkb.platform.common.Result;
import com.meterkb.platform.dto.Requests;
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

    @GetMapping("/groups")
    public Result<List<String>> groups() {
        return Result.ok(evalService.groups());
    }

    @GetMapping("/cases")
    public Result<PageResult<Map<String, Object>>> cases(
            @RequestParam(required = false) String group,
            @RequestParam(required = false) String keyword,
            @RequestParam(defaultValue = "1") int page,
            @RequestParam(defaultValue = "10") int size) {
        return Result.ok(evalService.pageCases(group, keyword, page, size));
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
}
