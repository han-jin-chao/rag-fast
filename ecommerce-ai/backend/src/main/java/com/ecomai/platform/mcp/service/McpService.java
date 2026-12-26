package com.ecomai.platform.mcp.service;

import com.ecomai.platform.common.BusinessException;
import com.ecomai.platform.dto.Requests;
import com.ecomai.platform.security.SecurityUtils;
import com.ecomai.platform.service.AiClient;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

import java.util.HashMap;
import java.util.List;
import java.util.Map;

/** MCP 状态透传与工具调用。 */
@Slf4j
@Service
@RequiredArgsConstructor
public class McpService {

    private final AiClient aiClient;

    public Map<String, Object> status() {
        return aiClient.getJson("/api/mcp/status");
    }

    /** 从状态响应里抽取工具清单（兼容 name 列表与对象列表两种 AI 契约）。 */    public List<Map<String, Object>> tools() {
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

    /**
     * 转发工具调用到 AI 服务 /api/mcp/call。
     * 请求：{name, args}；响应：{ok, result, tool} 或 {ok:false, error}。
     * AI 服务未部署该接口时返回 501，其它失败统一 502 且不含内部 URL。
     */
    public Map<String, Object> call(Requests.McpCall req) {
        // MCP 工具可能包含写操作（如 sync_product_spec），仅管理员可发起直连调用
        SecurityUtils.requireAdmin();
        String name = req.getName();
        if (name == null || name.isBlank()) {
            throw new BusinessException("工具名不能为空");
        }
        Map<String, Object> body = new HashMap<>();
        body.put("name", name);
        body.put("args", req.getArgs() == null ? Map.of() : req.getArgs());

        Map<String, Object> resp;
        try {
            resp = aiClient.postJson("/api/mcp/call", body);
        } catch (BusinessException e) {
            String msg = e.getMessage() == null ? "" : e.getMessage();
            if (msg.contains("404")) {
                // AI 服务尚未新增该接口
                throw new BusinessException(501, "AI 服务尚未提供 MCP 工具调用接口，请先升级 AI 服务");
            }
            log.warn("MCP 工具调用失败：{}", msg);
            throw new BusinessException(502, "调用 AI 服务失败：" + sanitize(msg));
        } catch (Exception e) {
            log.warn("MCP 工具调用异常：{}", e.getMessage());
            throw new BusinessException(502, "调用 AI 服务失败：" + sanitize(e.getMessage()));
        }

        Object ok = resp.get("ok");
        if (ok != null && !toBool(ok)) {
            Object error = resp.get("error");
            String msg = error == null ? "AI 服务返回失败" : sanitize(String.valueOf(error));
            throw new BusinessException(502, "MCP 工具调用失败：" + msg);
        }
        return resp;
    }

    private static boolean toBool(Object o) {
        if (o instanceof Boolean b) {
            return b;
        }
        if (o instanceof Number n) {
            return n.intValue() != 0;
        }
        return o != null && Boolean.parseBoolean(String.valueOf(o).trim());
    }

    /** 脱敏：去除内部 URL / 主机信息，避免向前端泄露服务地址。 */
    private static String sanitize(String s) {
        if (s == null) {
            return "";
        }
        return s.replaceAll("https?://\\S+", "***").trim();
    }
}
