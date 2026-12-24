package com.ecomai.platform.token.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.ecomai.platform.common.BusinessException;
import com.ecomai.platform.common.PageResult;
import com.ecomai.platform.dto.Requests;
import com.ecomai.platform.security.LoginUser;
import com.ecomai.platform.security.SecurityUtils;
import com.ecomai.platform.service.AiClient;
import com.ecomai.platform.system.entity.SysUser;
import com.ecomai.platform.system.mapper.SysUserMapper;
import com.ecomai.platform.token.entity.TokenQuota;
import com.ecomai.platform.token.entity.TokenUsage;
import com.ecomai.platform.token.mapper.TokenQuotaMapper;
import com.ecomai.platform.token.mapper.TokenUsageMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Token 配额与用量服务：本地记账（AI 服务不提供 token 统计接口）。 */
@Service
@RequiredArgsConstructor
public class TokenService {

    public static final long DEFAULT_QUOTA = 500_000L;

    private final TokenQuotaMapper quotaMapper;
    private final TokenUsageMapper usageMapper;
    private final SysUserMapper userMapper;
    private final AiClient aiClient;

    /** 从 AI 服务拉取 token 用量汇总（GET /api/usage/summary，按模型 / 会话）。 */
    public Map<String, Object> pullAiUsage() {
        return aiClient.getJson("/api/usage/summary");
    }

    /** 当前用户配额状态：总额、已用、剩余、今日用量。 */
    public Map<String, Object> myStatus() {
        LoginUser user = SecurityUtils.current();
        TokenQuota quota = getOrCreate(user.id());
        long today = todayUsed(user.id());
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("userId", user.id());
        data.put("quota", quota.getQuota());
        data.put("used", quota.getUsed());
        data.put("remaining", Math.max(0, quota.getQuota() - quota.getUsed()));
        data.put("todayUsed", today);
        data.put("usageRatio", quota.getQuota() == 0 ? 0
                : Math.round(quota.getUsed() * 1000.0 / quota.getQuota()) / 10.0);
        return data;
    }

    /** 平台总览（管理员）。 */
    public Map<String, Object> overview(int days) {
        SecurityUtils.requireAdmin();
        List<TokenQuota> quotas = quotaMapper.selectList(new LambdaQueryWrapper<TokenQuota>());
        long totalQuota = quotas.stream().mapToLong(q -> nz(q.getQuota())).sum();
        long totalUsed = quotas.stream().mapToLong(q -> nz(q.getUsed())).sum();
        long today = todayUsed(null);
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("userCount", quotas.size());
        data.put("totalQuota", totalQuota);
        data.put("totalUsed", totalUsed);
        data.put("remaining", Math.max(0, totalQuota - totalUsed));
        data.put("todayUsed", today);
        data.put("days", days);
        return data;
    }

    /** 按场景 / 模式聚合用量。 */
    public Map<String, Object> usageSummary(int days, Long userId) {
        LoginUser current = SecurityUtils.current();
        Long target = current.isAdmin() && userId != null ? userId : current.id();
        List<TokenUsage> rows = recent(days, target);

        Map<String, long[]> byScene = new LinkedHashMap<>();
        Map<String, long[]> byMode = new LinkedHashMap<>();
        long input = 0;
        long output = 0;
        long cacheHits = 0;
        for (TokenUsage u : rows) {
            long[] scene = byScene.computeIfAbsent(nz(u.getScene()), k -> new long[2]);
            scene[0] += nz(u.getInputTokens());
            scene[1] += nz(u.getOutputTokens());
            long[] mode = byMode.computeIfAbsent(nz(u.getMode()), k -> new long[2]);
            mode[0] += nz(u.getInputTokens());
            mode[1] += nz(u.getOutputTokens());
            input += nz(u.getInputTokens());
            output += nz(u.getOutputTokens());
            if (u.getCacheHit() != null && u.getCacheHit() == 1) {
                cacheHits++;
            }
        }
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("byScene", toList(byScene));
        data.put("byMode", toList(byMode));
        data.put("inputTokens", input);
        data.put("outputTokens", output);
        data.put("totalTokens", input + output);
        data.put("cacheHitCount", cacheHits);
        data.put("recordCount", rows.size());
        return data;
    }

    /** 用量流水分页。 */
    public PageResult<TokenUsage> usageRecords(int page, int size, String scene, Long userId) {
        LoginUser current = SecurityUtils.current();
        Long target = current.isAdmin() && userId != null ? userId : current.id();
        LambdaQueryWrapper<TokenUsage> wrapper = new LambdaQueryWrapper<TokenUsage>()
                .eq(scene != null && !scene.isBlank(), TokenUsage::getScene, scene)
                .eq(target != null, TokenUsage::getUserId, target)
                .orderByDesc(TokenUsage::getId);
        Page<TokenUsage> result = usageMapper.selectPage(new Page<>(page, size), wrapper);
        return PageResult.of(result.getRecords(), result.getTotal());
    }

    /** 按天聚合最近 N 天用量。 */
    public List<Map<String, Object>> usageDaily(int days, Long userId) {
        LoginUser current = SecurityUtils.current();
        Long target = current.isAdmin() && userId != null ? userId : current.id();
        LocalDate start = LocalDate.now().minusDays(days - 1L);
        Map<LocalDate, long[]> grouped = new LinkedHashMap<>();
        for (int i = 0; i < days; i++) {
            grouped.put(start.plusDays(i), new long[2]);
        }
        for (TokenUsage u : recent(days, target)) {
            LocalDate day = u.getCreateTime() == null ? LocalDate.now() : u.getCreateTime().toLocalDate();
            long[] counter = grouped.get(day);
            if (counter != null) {
                counter[0] += nz(u.getInputTokens());
                counter[1] += nz(u.getOutputTokens());
            }
        }
        List<Map<String, Object>> list = new ArrayList<>();
        grouped.forEach((day, counter) -> {
            Map<String, Object> item = new LinkedHashMap<>();
            item.put("date", day.toString());
            item.put("inputTokens", counter[0]);
            item.put("outputTokens", counter[1]);
            item.put("totalTokens", counter[0] + counter[1]);
            list.add(item);
        });
        return list;
    }

    public Map<String, Object> myQuota() {
        LoginUser user = SecurityUtils.current();
        TokenQuota quota = getOrCreate(user.id());
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("userId", user.id());
        data.put("quota", quota.getQuota());
        data.put("used", quota.getUsed());
        data.put("remaining", Math.max(0, quota.getQuota() - quota.getUsed()));
        return data;
    }

    /** 记录一次用量（由 /api/quota 调用），并累加到用户已用额度。 */
    @Transactional
    public Map<String, Object> record(Requests.TokenUsageRecord req) {
        LoginUser user = SecurityUtils.current();
        TokenUsage usage = new TokenUsage();
        usage.setUserId(user.id());
        usage.setScene(req.getScene() == null ? "-" : req.getScene());
        usage.setMode(req.getMode() == null ? "-" : req.getMode());
        usage.setModel(req.getModel() == null ? "-" : req.getModel());
        usage.setInputTokens(nz(req.getInputTokens()));
        usage.setOutputTokens(nz(req.getOutputTokens()));
        usage.setLatencyMs(req.getLatencyMs());
        usage.setCacheHit(req.getCacheHit() == null ? 0 : req.getCacheHit());
        usageMapper.insert(usage);

        TokenQuota quota = getOrCreate(user.id());
        quota.setUsed(nz(quota.getUsed()) + nz(usage.getInputTokens()) + nz(usage.getOutputTokens()));
        quotaMapper.updateById(quota);
        return myQuota();
    }

    /** 全部用户配额（管理员）。 */
    public List<Map<String, Object>> adminList() {
        SecurityUtils.requireAdmin();
        List<TokenQuota> quotas = quotaMapper.selectList(
                new LambdaQueryWrapper<TokenQuota>().orderByDesc(TokenQuota::getId));
        List<Map<String, Object>> list = new ArrayList<>();
        for (TokenQuota q : quotas) {
            SysUser u = userMapper.selectById(q.getUserId());
            Map<String, Object> item = new LinkedHashMap<>();
            item.put("userId", q.getUserId());
            item.put("username", u == null ? "" : u.getUsername());
            item.put("quota", q.getQuota());
            item.put("used", q.getUsed());
            item.put("remaining", Math.max(0, nz(q.getQuota()) - nz(q.getUsed())));
            item.put("updateTime", q.getUpdateTime());
            list.add(item);
        }
        return list;
    }

    @Transactional
    public Map<String, Object> assign(Long userId, Long quota) {
        SecurityUtils.requireAdmin();
        if (userId == null || quota == null) {
            throw new BusinessException("用户与配额不能为空");
        }
        TokenQuota q = getOrCreate(userId);
        q.setQuota(quota);
        quotaMapper.updateById(q);
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("userId", userId);
        data.put("quota", q.getQuota());
        data.put("used", q.getUsed());
        return data;
    }

    @Transactional
    public Map<String, Object> reset(Long userId) {
        SecurityUtils.requireAdmin();
        TokenQuota q = getOrCreate(userId);
        q.setUsed(0L);
        quotaMapper.updateById(q);
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("userId", userId);
        data.put("quota", q.getQuota());
        data.put("used", 0);
        return data;
    }

    public TokenQuota getOrCreate(Long userId) {
        TokenQuota q = quotaMapper.selectOne(new LambdaQueryWrapper<TokenQuota>()
                .eq(TokenQuota::getUserId, userId));
        if (q != null) {
            return q;
        }
        q = new TokenQuota();
        q.setUserId(userId);
        q.setQuota(DEFAULT_QUOTA);
        q.setUsed(0L);
        quotaMapper.insert(q);
        return q;
    }

    private List<TokenUsage> recent(int days, Long userId) {
        LocalDateTime start = LocalDate.now().minusDays(days - 1L).atStartOfDay();
        return usageMapper.selectList(new LambdaQueryWrapper<TokenUsage>()
                .ge(TokenUsage::getCreateTime, start)
                .eq(userId != null, TokenUsage::getUserId, userId));
    }

    private long todayUsed(Long userId) {
        LocalDateTime start = LocalDate.now().atStartOfDay();
        List<TokenUsage> rows = usageMapper.selectList(new LambdaQueryWrapper<TokenUsage>()
                .ge(TokenUsage::getCreateTime, start)
                .eq(userId != null, TokenUsage::getUserId, userId));
        return rows.stream().mapToLong(u -> nz(u.getInputTokens()) + nz(u.getOutputTokens())).sum();
    }

    private List<Map<String, Object>> toList(Map<String, long[]> grouped) {
        List<Map<String, Object>> list = new ArrayList<>();
        grouped.forEach((key, counter) -> {
            Map<String, Object> item = new LinkedHashMap<>();
            item.put("name", key);
            item.put("inputTokens", counter[0]);
            item.put("outputTokens", counter[1]);
            item.put("totalTokens", counter[0] + counter[1]);
            list.add(item);
        });
        return list;
    }

    private static String nz(String s) {
        return s == null || s.isBlank() ? "-" : s;
    }

    private static long nz(Long v) {
        return v == null ? 0 : v;
    }
}
