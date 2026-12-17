package com.meterkb.platform.controller;

import com.meterkb.platform.common.Result;
import com.meterkb.platform.dto.Requests;
import com.meterkb.platform.security.LoginUser;
import com.meterkb.platform.service.AiClient;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.HashMap;
import java.util.Map;

/**
 * Token 计量与配额中台：用量看板 + 管理员配额分配。
 *
 * 数据源是 AI 服务的 meter_kb.token_meter（SQLite），这里只做鉴权与转发：
 *   · /api/token/**        登录可见（AI 服务会按角色把数据收敛到本人）
 *   · /api/quota           我的配额
 *   · /api/admin/quota/**  仅管理员
 */
@RestController
@RequestMapping("/api")
@RequiredArgsConstructor
public class TokenController {

    private final AiClient aiClient;

    /** 计量开关与降本策略全貌 */
    @GetMapping("/token/status")
    public Result<Map<String, Object>> status() {
        return Result.ok(aiClient.tokenStatus());
    }

    /** 管理员总览：全局用量 + 配额清单 */
    @GetMapping("/token/overview")
    public Result<Map<String, Object>> overview(@RequestParam(defaultValue = "30") int days) {
        LoginUser.requireAdmin();
        return Result.ok(aiClient.tokenOverview(days));
    }

    /** 用量汇总（管理员可指定 user_id 查他人） */
    @GetMapping("/token/usage/summary")
    public Result<Map<String, Object>> usageSummary(
            @RequestParam(defaultValue = "30") int days,
            @RequestParam(required = false) String userId) {
        return Result.ok(aiClient.tokenUsageSummary(days, userId));
    }

    /** 调用明细流水 */
    @GetMapping("/token/usage/records")
    public Result<Map<String, Object>> usageRecords(
            @RequestParam(defaultValue = "100") int limit,
            @RequestParam(defaultValue = "0") int offset,
            @RequestParam(required = false) String scene) {
        return Result.ok(aiClient.tokenUsageRecords(limit, offset, scene));
    }

    /** 按天用量曲线 */
    @GetMapping("/token/usage/daily")
    public Result<Map<String, Object>> usageDaily(@RequestParam(defaultValue = "30") int days) {
        return Result.ok(aiClient.tokenUsageDaily(days));
    }

    /** 我的 Token 配额与周期已用量 */
    @GetMapping("/quota")
    public Result<Map<String, Object>> myQuota() {
        return Result.ok(aiClient.myQuota());
    }

    /** 全部用户配额清单（管理员） */
    @GetMapping("/admin/quota")
    public Result<Map<String, Object>> quotaList() {
        LoginUser.requireAdmin();
        return Result.ok(aiClient.quotaList());
    }

    /** 管理员分配 / 调整用户 Token 配额 */
    @PostMapping("/admin/quota")
    public Result<Map<String, Object>> assignQuota(@Valid @RequestBody Requests.TokenQuota req) {
        LoginUser.requireAdmin();
        Map<String, Object> body = new HashMap<>();
        body.put("user_id", req.userId);
        body.put("quota", req.quota);
        body.put("username", req.username == null ? "" : req.username);
        body.put("period", req.period == null || req.period.isBlank() ? "month" : req.period);
        body.put("status", req.status == null ? 1 : req.status);
        return Result.ok(aiClient.assignQuota(body));
    }

    /** 管理员把某用户当前周期已用量清零 */
    @PostMapping("/admin/quota/{userId}/reset")
    public Result<Map<String, Object>> resetQuota(@PathVariable String userId) {
        LoginUser.requireAdmin();
        return Result.ok(aiClient.resetQuota(userId));
    }
}
