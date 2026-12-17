package com.meterkb.platform.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.meterkb.platform.dto.Requests;
import com.meterkb.platform.entity.ChatConversation;
import lombok.RequiredArgsConstructor;
import org.springframework.http.codec.ServerSentEvent;
import org.springframework.stereotype.Service;
import reactor.core.publisher.Flux;

import java.time.Duration;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 流式问答：把 AI 服务的 SSE 事件原样透传给前端，并在流结束时把回答落库。
 */
@Service
@RequiredArgsConstructor
public class ChatService {

    private final ConversationService conversationService;
    private final AiClient aiClient;
    private final ObjectMapper objectMapper;

    public Flux<ServerSentEvent<String>> stream(Requests.ChatSend req) {
        return stream(req, List.of());
    }

    /**
     * 带附件的流式问答：attachments 已由 AI 服务解析为文本，随本轮问题一起参与检索与回答。
     */
    public Flux<ServerSentEvent<String>> stream(
            Requests.ChatSend req, List<Map<String, String>> attachments) {
        // 工具调用轨迹（决策日志）：随 assistant 消息落库，供前端回溯与运维排查
        List<Map<String, Object>> trace = new ArrayList<>();
        ChatConversation conv = conversationService.getOwn(req.getConversationId());
        String mode = req.getMode() == null ? conv.getMode() : req.getMode();

        // 先落库用户消息、更新会话（首轮用问题前 20 字作标题）
        conversationService.saveMessage(conv.getId(), "user", req.getQuestion());
        conv.setMode(mode);
        if ("新对话".equals(conv.getTitle())) {
            conv.setTitle(abbreviate(req.getQuestion(), 20));
        }
        conversationService.updateById(conv);

        StringBuilder answer = new StringBuilder();

        Flux<String> aiFlux = aiClient.chatStream(conv.getThreadId(), req.getQuestion(), mode, attachments)
            // 异常时把错误转成 error 事件，前端能看到原因而不是连接莫名断开
            .onErrorResume(e -> Flux.just(errorJson("AI 服务调用失败：" + e.getMessage())))
            .doOnNext(json -> {
                collectAnswer(json, answer);
                collectTrace(json, trace);
            })
            // 流结束后把完整回答 + 工具调用轨迹落库
            .concatWith(Flux.defer(() -> {
                String full = answer.toString();
                if (!full.isBlank()) {
                    conversationService.saveMessage(
                            conv.getId(), "assistant", full, toJson(trace));
                }
                return Flux.empty();
            }));

        return aiFlux
            .map(json -> ServerSentEvent.<String>builder(json).build())
            // 与 nginx proxy_read_timeout(600s) 对齐：并发时深度模式更慢，避免后端先断流
            .timeout(Duration.ofMinutes(10));
    }

    /** 从 AI 事件里抽取工具调用 / 分流 / 告警，组成决策轨迹 */
    private void collectTrace(String json, List<Map<String, Object>> trace) {
        try {
            JsonNode node = objectMapper.readTree(json);
            String type = node.path("type").asText();
            if ("tool".equals(type)) {
                Map<String, Object> step = new LinkedHashMap<>();
                step.put("step", node.path("step").asInt(trace.size() + 1));
                step.put("name", node.path("name").asText(""));
                step.put("args", node.path("args").asText(""));
                step.put("valid", node.path("valid").asBoolean(true));
                step.put("reason", node.path("reason").asText(""));
                trace.add(step);
            } else if ("tool_result".equals(type) && !trace.isEmpty()) {
                trace.get(trace.size() - 1).put("result", node.path("preview").asText(""));
            } else if ("route".equals(type)) {
                Map<String, Object> route = new LinkedHashMap<>();
                route.put("mode", node.path("mode").asText(""));
                route.put("reason", node.path("reason").asText(""));
                trace.add(route);
            } else if ("done".equals(type)) {
                Map<String, Object> stats = new LinkedHashMap<>();
                stats.put("actionStats", node.path("actionStats").toString());
                trace.add(stats);
            } else if ("warn".equals(type)) {
                Map<String, Object> warn = new LinkedHashMap<>();
                warn.put("warn", node.path("message").asText(""));
                trace.add(warn);
            }
        } catch (Exception e) {
            // 轨迹记录失败不影响主流程
        }
    }

    private String toJson(List<Map<String, Object>> trace) {
        if (trace.isEmpty()) {
            return null;
        }
        try {
            return objectMapper.writeValueAsString(trace);
        } catch (Exception e) {
            return null;
        }
    }

    /** 从 AI 事件里抽取 delta 文本累加 */
    private void collectAnswer(String json, StringBuilder answer) {
        try {
            JsonNode node = objectMapper.readTree(json);
            if ("delta".equals(node.path("type").asText())) {
                answer.append(node.path("content").asText());
            }
        } catch (Exception e) {
            // 非 JSON 事件忽略
        }
    }

    private String errorJson(String message) {
        try {
            return objectMapper.writeValueAsString(Map.of("type", "error", "message", message));
        } catch (Exception e) {
            return "{\"type\":\"error\",\"message\":\"unknown\"}";
        }
    }

    private static String abbreviate(String text, int max) {
        return text.length() <= max ? text : text.substring(0, max) + "...";
    }
}
