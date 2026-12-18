package com.meterkb.platform.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.meterkb.platform.dto.Requests;
import com.meterkb.platform.entity.ChatConversation;
import com.meterkb.platform.entity.ChatEvalTrace;
import com.meterkb.platform.security.LoginUser;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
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
 * 评测模式下额外记录一轮问答轨迹，并回传一个 eval_trace 事件供前端一键沉淀用例。
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class ChatService {

    private final ConversationService conversationService;
    private final AiClient aiClient;
    private final FileService fileService;
    private final ChatEvalTraceService traceService;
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
        long startAt = System.currentTimeMillis();
        // 登录态只能在请求线程取，Reactor 回调线程拿不到 SecurityContext
        LoginUser loginUser = LoginUser.current();

        // 多 Agent 协作模式：本轮问题交给「调度/检索/撰写/评审」协作图处理
        boolean multi = Boolean.TRUE.equals(req.getMulti());
        Flux<String> aiFlux = (multi
                ? multiAgentFlux(conv.getThreadId(), req.getQuestion(), mode)
                : aiClient.chatStream(conv.getThreadId(), req.getQuestion(), mode, attachments))
            // 异常时把错误转成 error 事件，前端能看到原因而不是连接莫名断开
            .onErrorResume(e -> Flux.just(errorJson(
                    (multi ? "多 Agent 协作失败：" : "AI 服务调用失败：") + e.getMessage())))
            .doOnNext(json -> {
                collectAnswer(json, answer);
                collectTrace(json, trace);
            })
            // 流结束后把完整回答 + 工具调用轨迹落库；评测模式额外记录轨迹
            .concatWith(Flux.defer(() -> {
                String full = answer.toString();
                if (!full.isBlank()) {
                    conversationService.saveMessage(
                            conv.getId(), "assistant", full, toJson(trace));
                }
                if (Boolean.TRUE.equals(req.getEvalMode()) && !full.isBlank()) {
                    try {
                        ChatEvalTrace saved = traceService.record(conv, req, full, mode, startAt, loginUser);
                        return Flux.just(traceJson(saved));
                    } catch (Exception e) {
                        // 轨迹记录失败不能影响正常回答
                        log.warn("记录评测轨迹失败：{}", e.getMessage());
                        return Flux.empty();
                    }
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
                // 命中企业技能时记录技能标识，供历史消息回显「已加载技能」
                if (node.has("skillName")) {
                    route.put("skillId", node.path("skillId").asText(""));
                    route.put("skillName", node.path("skillName").asText(""));
                    route.put("skillVersion", node.path("skillVersion").asText(""));
                }
                trace.add(route);
            } else if ("done".equals(type)) {
                String actionStats = node.path("actionStats").asText("");
                if (!actionStats.isBlank()) {
                    Map<String, Object> stats = new LinkedHashMap<>();
                    stats.put("actionStats", actionStats);
                    trace.add(stats);
                }
            } else if ("warn".equals(type)) {
                Map<String, Object> warn = new LinkedHashMap<>();
                warn.put("warn", node.path("message").asText(""));
                trace.add(warn);
            } else if ("ma".equals(type)) {
                // 多 Agent 协作轨迹：保留角色 / 事件类型 / 文本，供前端渲染时间线
                Map<String, Object> step = new LinkedHashMap<>();
                step.put("agent", node.path("agent").asText(""));
                step.put("kind", node.path("kind").asText(""));
                step.put("text", node.path("text").asText(""));
                if (node.has("next")) {
                    step.put("next", node.path("next").asText());
                }
                trace.add(step);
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

    /**
     * 多 Agent 协作流：把协作图事件转译为对话协议。
     * 调度/角色起止/工具/告警统一包装为 ma 事件（保留角色与类型），
     * 完成时把最终答案补成一条 delta，保证回答正文与落库口径和普通问答一致。
     */
    private Flux<String> multiAgentFlux(String threadId, String question, String mode) {
        return aiClient.agentRunStream(question, mode, threadId)
            .flatMap(json -> {
                JsonNode node;
                try {
                    node = objectMapper.readTree(json);
                } catch (Exception e) {
                    return Flux.just(json);
                }
                String type = node.path("type").asText();
                if ("done".equals(type)) {
                    String answer = node.path("answer").asText("");
                    if (!answer.isBlank()) {
                        return Flux.just(deltaJson(answer), json);
                    }
                    return Flux.just(json);
                }
                if ("error".equals(type)) {
                    // 补齐 message 字段，前端 error 分支才能显示失败原因
                    ObjectNode copy = (ObjectNode) node.deepCopy();
                    if (copy.path("message").asText().isBlank()) {
                        copy.put("message", node.path("text").asText("多 Agent 协作失败"));
                    }
                    return Flux.just(copy.toString());
                }
                ObjectNode wrapped = objectMapper.createObjectNode();
                wrapped.put("type", "ma");
                wrapped.put("agent", node.path("agent").asText(""));
                wrapped.put("kind", type);
                wrapped.put("text", node.path("text").asText(""));
                if (node.has("next")) {
                    wrapped.put("next", node.path("next").asText());
                }
                if (node.has("evidence")) {
                    wrapped.put("evidence", node.path("evidence").asInt());
                }
                if (node.has("passed")) {
                    wrapped.put("passed", node.path("passed").asBoolean());
                }
                if (node.has("score")) {
                    wrapped.put("score", node.path("score").asDouble());
                }
                return Flux.just(wrapped.toString());
            });
    }

    /** 构造一条 delta 事件（多 Agent 答案一次性下发） */
    private String deltaJson(String content) {
        try {
            return objectMapper.writeValueAsString(Map.of("type", "delta", "content", content));
        } catch (Exception e) {
            return "{\"type\":\"delta\",\"content\":\"\"}";
        }
    }

    private String errorJson(String message) {
        try {
            return objectMapper.writeValueAsString(Map.of("type", "error", "message", message));
        } catch (Exception e) {
            return "{\"type\":\"error\",\"message\":\"unknown\"}";
        }
    }

    /** 评测轨迹回传事件：前端据此把 traceId 挂到本轮回答上，支持一键沉淀用例 */
    private String traceJson(ChatEvalTrace trace) {
        try {
            return objectMapper.writeValueAsString(Map.of(
                    "type", "eval_trace",
                    "id", trace.getId(),
                    "conversationId", trace.getConversationId() == null ? "" : trace.getConversationId()));
        } catch (Exception e) {
            return "{\"type\":\"eval_trace\"}";
        }
    }

    private static String abbreviate(String text, int max) {
        return text.length() <= max ? text : text.substring(0, max) + "...";
    }
}
