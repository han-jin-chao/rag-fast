package com.ecomai.platform.mcp.registry.controller;

import com.ecomai.platform.aop.OperationLog;
import com.ecomai.platform.common.PageResult;
import com.ecomai.platform.common.Result;
import com.ecomai.platform.mcp.registry.entity.McpCallLog;
import com.ecomai.platform.mcp.registry.entity.McpRegistry;
import com.ecomai.platform.mcp.registry.service.McpRegistryService;
import com.ecomai.platform.security.SecurityUtils;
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

/** MCP 注册中心：注册 CRUD、调用日志、统计（写操作仅管理员）。 */
@RestController
@RequestMapping("/api/mcp/registry")
@RequiredArgsConstructor
public class McpRegistryController {

    private final McpRegistryService mcpRegistryService;

    // ==================== 注册 ====================

    @OperationLog(value = "MCP注册列表", module = "MCP注册中心")
    @GetMapping
    public Result<List<McpRegistry>> list(@RequestParam(required = false) String keyword) {
        return Result.ok(mcpRegistryService.listRegistry(keyword));
    }

    @OperationLog(value = "新增MCP注册", module = "MCP注册中心")
    @PostMapping
    public Result<McpRegistry> create(@RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        return Result.ok(mcpRegistryService.createRegistry(req));
    }

    @OperationLog(value = "更新MCP注册", module = "MCP注册中心")
    @PutMapping("/{id}")
    public Result<McpRegistry> update(@PathVariable Long id, @RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        return Result.ok(mcpRegistryService.updateRegistry(id, req));
    }

    @OperationLog(value = "删除MCP注册", module = "MCP注册中心")
    @DeleteMapping("/{id}")
    public Result<Boolean> delete(@PathVariable Long id) {
        SecurityUtils.requireAdmin();
        mcpRegistryService.deleteRegistry(id);
        return Result.ok(true);
    }

    // ==================== 调用日志 ====================

    @OperationLog(value = "记录MCP调用", module = "MCP注册中心")
    @PostMapping("/calls")
    public Result<McpCallLog> recordCall(@RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        return Result.ok(mcpRegistryService.recordCall(req));
    }

    @OperationLog(value = "MCP调用日志", module = "MCP注册中心")
    @GetMapping("/calls")
    public Result<PageResult<McpCallLog>> calls(@RequestParam(required = false) String serverName,
                                                @RequestParam(defaultValue = "1") int page,
                                                @RequestParam(defaultValue = "10") int size) {
        return Result.ok(mcpRegistryService.listCalls(serverName, page, size));
    }

    @OperationLog(value = "MCP注册统计", module = "MCP注册中心")
    @GetMapping("/stats")
    public Result<Map<String, Object>> stats() {
        return Result.ok(mcpRegistryService.stats());
    }
}