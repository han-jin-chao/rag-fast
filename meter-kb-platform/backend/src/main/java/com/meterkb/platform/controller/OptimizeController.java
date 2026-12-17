package com.meterkb.platform.controller;

import com.meterkb.platform.common.Result;
import com.meterkb.platform.security.LoginUser;
import com.meterkb.platform.service.AiClient;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;
import java.util.Map;

/**
 * 评测结果驱动优化：仪表盘聚合、优化建议、手动应用、规则自动优化开关。
 */
@RestController
@RequestMapping("/api/eval")
@RequiredArgsConstructor
public class OptimizeController {

    private final AiClient aiClient;

    /** 评测仪表盘：趋势 / 雷达 / 分组 / 门禁 */
    @GetMapping("/dashboard")
    public Result<Map<String, Object>> dashboard(
            @RequestParam(defaultValue = "50") int limit) {
        return Result.ok(aiClient.evalDashboard(limit));
    }

    /** 优化规则清单与当前开关状态 */
    @GetMapping("/optimize/rules")
    public Result<Map<String, Object>> rules() {
        return Result.ok(aiClient.optimizeRules());
    }

    /** 基于某次评测生成建议（只读） */
    @PostMapping("/optimize/suggest")
    public Result<Map<String, Object>> suggest(
            @RequestParam(required = false) String runId) {
        return Result.ok(aiClient.optimizeSuggest(runId));
    }

    /** 手动触发优化：应用勾选规则到运行时配置中心（仅管理员） */
    @PostMapping("/optimize/apply")
    public Result<Map<String, Object>> apply(@RequestBody Map<String, Object> body) {
        LoginUser.requireAdmin();
        Object runId = body.get("run_id");
        Object ruleIds = body.get("rule_ids");
        List<String> ids = ruleIds instanceof List<?> list
                ? list.stream().map(String::valueOf).toList()
                : List.of();
        return Result.ok(aiClient.optimizeApply(
                runId == null ? null : String.valueOf(runId), ids));
    }

    /** 切换规则自动优化（仅管理员）：enabled + mode(suggest/apply) */
    @PostMapping("/optimize/auto")
    public Result<Map<String, Object>> auto(@RequestBody Map<String, Object> body) {
        LoginUser.requireAdmin();
        boolean enabled = Boolean.parseBoolean(String.valueOf(body.get("enabled")));
        Object mode = body.get("mode");
        return Result.ok(aiClient.optimizeAuto(enabled,
                mode == null ? "suggest" : String.valueOf(mode)));
    }
}
