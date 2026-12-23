package com.ecomai.platform.mcp.service;

import com.ecomai.platform.common.BusinessException;
import com.ecomai.platform.dto.Requests;
import com.ecomai.platform.service.AiClient;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.util.List;
import java.util.Map;

/** MCP 状态透传。当前 AI 契约只暴露 /api/mcp/status，未提供工具直连调用接口。 */
@Service
@RequiredArgsConstructor
public class McpService {

    private final AiClient aiClient;

    public Map<String, Object> status() {
        return aiClient.getJson("/api/mcp/status");
    }

    /** 从状态响应里抽取工具清单（兼容 name 列表与对象列表两种 AI 契约）。 */
    public List<Map<String, Object>> tools() {
        Map<String, Object> status = status();
        Object tools = status.get("toolDetails");
        if (!(tools instanceof List<?> list) || list.isEmpty()) {
            tools = status.get("tools");
        }
        if (tools instanceof List<?> list) {
            return list.stream()
                    .map(item -> {
                        if (item instanceof Map<?, ?> map) {
                            @SuppressWarnings("unchecked")
                            Map<String, Object> obj = (Map<String, Object>) map;
                            return obj;
                        }
                        // 旧契约只给工具名，补齐 name 字段供前端展示
                        return Map.<String, Object>of("name", String.valueOf(item), "description", "");
                    })
                    .toList();
        }
        return List.of();
    }

    /** 无对应 AI 接口，返回明确错误，避免静默失败。 */
    public Map<String, Object> call(Requests.McpCall req) {
        throw new BusinessException(501,
                "AI 服务未提供 MCP 工具直连调用接口（当前契约仅支持 /api/mcp/status），请通过 MCP 客户端调用工具："
                        + req.getName());
    }
}
