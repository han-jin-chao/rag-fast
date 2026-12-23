package com.ecomai.platform.mcp.controller;

import com.ecomai.platform.aop.OperationLog;
import com.ecomai.platform.common.Result;
import com.ecomai.platform.dto.Requests;
import com.ecomai.platform.mcp.service.McpService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;
import java.util.Map;

/** MCP 状态与工具清单。 */
@RestController
@RequestMapping("/api/mcp")
@RequiredArgsConstructor
public class McpController {

    private final McpService mcpService;

    @OperationLog(value = "MCP状态", module = "MCP")
    @GetMapping("/status")
    public Result<Map<String, Object>> status() {
        return Result.ok(mcpService.status());
    }

    @OperationLog(value = "MCP工具清单", module = "MCP")
    @GetMapping("/tools")
    public Result<List<Map<String, Object>>> tools() {
        return Result.ok(mcpService.tools());
    }

    @OperationLog(value = "MCP工具调用", module = "MCP")
    @PostMapping("/call")
    public Result<Map<String, Object>> call(@Valid @RequestBody Requests.McpCall req) {
        return Result.ok(mcpService.call(req));
    }
}
