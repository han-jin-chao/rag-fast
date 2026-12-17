package com.meterkb.platform.controller;

import com.meterkb.platform.common.BusinessException;
import com.meterkb.platform.common.PageResult;
import com.meterkb.platform.common.Result;
import com.meterkb.platform.dto.Requests;
import com.meterkb.platform.security.LoginUser;
import com.meterkb.platform.service.AiClient;
import com.meterkb.platform.service.FileService;
import com.meterkb.platform.service.UserService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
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
import java.util.Objects;

/**
 * 知识库检索、用户管理（管理员）、平台统计。
 */
@RestController
@RequestMapping("/api")
@RequiredArgsConstructor
public class ManageController {

    private final AiClient aiClient;
    private final UserService userService;
    private final FileService fileService;

    /** 知识库直接检索（不经过对话）：fast 粗召回，deep 粗召回 + 精排；scope 选内容/标题 */
    @PostMapping("/search")
    public Result<List<Map<String, Object>>> search(@Valid @RequestBody Requests.Search req) {
        List<Map<String, Object>> results = aiClient.search(req.getQuery(), req.getMode(), req.getScope());
        // 用 fileName 批量回查 KbFile.id，前端据此调下载/预览；游离文件（未走上传流程）id 为 null
        List<String> names = results.stream()
            .map(r -> (String) r.get("fileName"))
            .filter(Objects::nonNull)
            .distinct()
            .toList();
        Map<String, Long> idMap = fileService.mapIdsByFileNames(names);
        for (Map<String, Object> r : results) {
            r.put("fileId", idMap.get(r.get("fileName")));
        }
        return Result.ok(results);
    }

    /** 检索结果的全文预览：按 fileName 转发 AI 服务，不依赖 KbFile 登记（游离文件也能看）。
     *  已入库文件属公共知识库，登录即可访问；AI 服务查不到该文件会返回错误。 */
    @GetMapping("/search/document-content")
    public Result<Map<String, Object>> documentContent(@RequestParam("file_name") String fileName) {
        try {
            return Result.ok(aiClient.documentContent(fileName));
        } catch (Exception e) {
            throw new BusinessException("加载全文失败：" + e.getMessage());
        }
    }

    @GetMapping("/users")
    public Result<PageResult<Map<String, Object>>> users(
            @RequestParam(required = false) String keyword,
            @RequestParam(defaultValue = "1") int page,
            @RequestParam(defaultValue = "10") int size) {
        LoginUser.requireAdmin();
        return Result.ok(userService.page(keyword, page, size));
    }

    @PutMapping("/users/{id}/status")
    public Result<Void> updateStatus(@PathVariable Long id, @Valid @RequestBody Requests.UserStatus req) {
        LoginUser.requireAdmin();
        userService.updateStatus(id, req.getStatus());
        return Result.ok();
    }

    @PutMapping("/users/{id}/role")
    public Result<Void> updateRole(@PathVariable Long id, @Valid @RequestBody Requests.UserRole req) {
        LoginUser.requireAdmin();
        userService.updateRole(id, req.getRole());
        return Result.ok();
    }

    @PutMapping("/users/{id}/department")
    public Result<Void> updateDepartment(
            @PathVariable Long id, @Valid @RequestBody Requests.UserDepartment req) {
        LoginUser.requireAdmin();
        userService.updateDepartment(id, req.getDepartment());
        return Result.ok();
    }

    @PutMapping("/users/{id}/password")
    public Result<Void> resetPassword(@PathVariable Long id, @Valid @RequestBody Requests.UserPassword req) {
        LoginUser.requireAdmin();
        userService.resetPassword(id, req);
        return Result.ok();
    }

    @GetMapping("/stats")
    public Result<Map<String, Object>> stats() {
        Map<String, Object> data = new java.util.HashMap<>(userService.stats());
        // 平台侧指标：向量规模 / Token 消耗 / MCP / 评测 / 中间件健康
        data.put("overview", safeOverview());
        data.put("tokenStatus", safeTokenStatus());
        data.put("quota", safeQuota());
        data.put("health", safeHealth());
        try {
            if (LoginUser.current().isAdmin()) {
                data.put("eval", safeEval());
            }
        } catch (Exception ignored) {
            // 未登录上下文异常时跳过评测数据
        }
        return Result.ok(data);
    }

    private Map<String, Object> safeOverview() {
        try {
            return aiClient.opsOverview();
        } catch (Exception e) {
            return Map.of("error", e.getMessage());
        }
    }

    private Map<String, Object> safeTokenStatus() {
        try {
            return aiClient.tokenStatus();
        } catch (Exception e) {
            return Map.of("enabled", false, "error", e.getMessage());
        }
    }

    private Map<String, Object> safeQuota() {
        try {
            return aiClient.myQuota();
        } catch (Exception e) {
            return Map.of("error", e.getMessage());
        }
    }

    private Map<String, Object> safeHealth() {
        try {
            return aiClient.opsHealth();
        } catch (Exception e) {
            return Map.of("overall", "unknown", "error", e.getMessage());
        }
    }

    private Map<String, Object> safeEval() {
        try {
            return aiClient.evalDashboard(10);
        } catch (Exception e) {
            return Map.of("error", e.getMessage());
        }
    }
}
