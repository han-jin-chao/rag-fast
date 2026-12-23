package com.ecomai.platform.token.controller;

import com.ecomai.platform.aop.OperationLog;
import com.ecomai.platform.common.PageResult;
import com.ecomai.platform.common.Result;
import com.ecomai.platform.dto.Requests;
import com.ecomai.platform.token.entity.TokenUsage;
import com.ecomai.platform.token.service.TokenService;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;
import java.util.Map;

/** Token 配额与用量：本人统计 + 管理员配额分配/重置。 */
@RestController
@RequestMapping("/api")
@RequiredArgsConstructor
public class TokenController {

    private final TokenService tokenService;

    @OperationLog(value = "我的Token状态", module = "Token")
    @GetMapping("/token/status")
    public Result<Map<String, Object>> status() {
        return Result.ok(tokenService.myStatus());
    }

    @OperationLog(value = "Token总览", module = "Token")
    @GetMapping("/token/overview")
    public Result<Map<String, Object>> overview(@RequestParam(defaultValue = "30") int days) {
        return Result.ok(tokenService.overview(days));
    }

    @OperationLog(value = "用量汇总", module = "Token")
    @GetMapping("/token/usage/summary")
    public Result<Map<String, Object>> summary(@RequestParam(defaultValue = "30") int days,
                                               @RequestParam(required = false) Long userId) {
        return Result.ok(tokenService.usageSummary(days, userId));
    }

    @OperationLog(value = "用量流水", module = "Token")
    @GetMapping("/token/usage/records")
    public Result<PageResult<TokenUsage>> records(@RequestParam(defaultValue = "1") int page,
                                            @RequestParam(defaultValue = "20") int size,
                                            @RequestParam(required = false) String scene,
                                            @RequestParam(required = false) Long userId) {
        return Result.ok(tokenService.usageRecords(page, size, scene, userId));
    }

    @OperationLog(value = "每日用量", module = "Token")
    @GetMapping("/token/usage/daily")
    public Result<List<Map<String, Object>>> daily(@RequestParam(defaultValue = "30") int days,
                                                   @RequestParam(required = false) Long userId) {
        return Result.ok(tokenService.usageDaily(days, userId));
    }

    @OperationLog(value = "我的配额", module = "Token")
    @GetMapping("/token/quota")
    public Result<Map<String, Object>> quota() {
        return Result.ok(tokenService.myQuota());
    }

    @OperationLog(value = "记录Token用量", module = "Token")
    @PostMapping("/quota")
    public Result<Map<String, Object>> record(@RequestBody(required = false) Requests.TokenUsageRecord req) {
        return Result.ok(tokenService.record(req == null ? new Requests.TokenUsageRecord() : req));
    }

    @OperationLog(value = "全部配额", module = "Token")
    @GetMapping("/admin/quota")
    public Result<List<Map<String, Object>>> adminQuota() {
        return Result.ok(tokenService.adminList());
    }

    @OperationLog(value = "分配配额", module = "Token")
    @PostMapping("/admin/quota")
    public Result<Map<String, Object>> assign(@RequestBody Requests.QuotaAssign req) {
        return Result.ok(tokenService.assign(req.getUserId(), req.getQuota()));
    }

    @OperationLog(value = "重置配额用量", module = "Token")
    @PostMapping("/admin/quota/{userId}/reset")
    public Result<Map<String, Object>> reset(@PathVariable Long userId) {
        return Result.ok(tokenService.reset(userId));
    }
}
