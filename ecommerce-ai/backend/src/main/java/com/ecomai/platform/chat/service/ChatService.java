package com.ecomai.platform.chat.service;

import com.ecomai.platform.chat.entity.ChatConversation;
import com.ecomai.platform.chat.mapper.ChatConversationMapper;
import com.ecomai.platform.chat.mapper.ChatMessageMapper;
import com.ecomai.platform.dto.Requests;
import com.ecomai.platform.security.LoginUser;
import com.ecomai.platform.security.SecurityUtils;
import com.ecomai.platform.service.AiClient;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.codec.ServerSentEvent;
import org.springframework.stereotype.Service;
import reactor.core.publisher.Flux;

import java.time.Duration;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicReference;

/**
 * 流式问答：把 AI 服务 SSE 事件透传给前端，并在流结束后把回答与轨迹落库。
 * 单 Agent：token / tool / done / error；多 Agent：event（协作事件）/ done / error。
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class ChatService {

    private final ChatConversationMapper conversationMapper;
    private final ChatMessageMapper messageMapper;
    private final ConversationService conversationService;
    private final AiClient aiClient;
    private final ObjectMapper objectMapper;

    public Flux<ServerSentEvent<String>> stream(Requests.ChatStream req) {
        LoginUser user = SecurityUtils.current();
        ChatConversation conv = resolveConversation(user, req);
        String mode = (req.getMode() == null || req.getMode().isBlank())
                ? conv.getMode() : req.getMode();
        boolean multi = Boolean.TRUE.equals(req.getMulti())
                || (req.getMulti() == null && conv.getMulti() != null && conv.getMulti() == 1);

        conversationService.saveMessage(conv.getId(), user.id(), "user", req.getQuestion(),
                null, mode, multi ? 1 : 0);
        if ("新对话".equals(conv.getTitle())) {
            conv.setTitle(abbreviate(req.getQuestion(), 20));
        }
        conv.setMode(mode);
        conv.setMulti(multi ? 1 : 0);
        conversationMapper.updateById(conv);

        StringBuilder answer = new StringBuilder();
        List<Map<String, Object>> trace = new ArrayList<>();
        AtomicReference<String> eventRef = new AtomicReference<>("");
        AtomicReference<String> errorMsg = new AtomicReference<>();

        Map<String, Object> body = new HashMap<>();
        body.put("question", req.getQuestion());
        body.put("thread_id", threadId(user, conv));
        body.put("mode", mode);
        body.put("multi", multi);

        Flux<String> aiFlux = aiClient.streamChat(body,
                        event -> eventRef.set(event),
                        data -> collect(eventRef.get(), data, answer, trace, errorMsg))
                .onErrorResume(e -> {
                    String msg = "AI 服务调用失败：" + e.getMessage();
                    errorMsg.set(msg);
                    return Flux.just(errorJson(msg));
                })
                .concatWith(Flux.defer(() -> {
                    String finalAnswer = answer.toString();
                    if (!finalAnswer.isBlank()) {
                        conversationService.saveMessage(conv.getId(), user.id(), "assistant",
                                finalAnswer, toJson(trace), mode, multi ? 1 : 0);
                    }
                    return Flux.empty();
                }));

        return aiFlux
                .map(json -> ServerSentEvent.<String>builder(json)
                        .event(eventRef.get())
                        .build())
                .timeout(Duration.ofMinutes(10));
    }

    /** 会话定位：显式传入 conversationId 时校验归属；为空则新建会话。 */
    private ChatConversation resolveConversation(LoginUser user, Requests.ChatStream req) {
        if (req.getConversationId() == null) {
            ChatConversation c = new ChatConversation();
            c.setUserId(user.id());
            c.setTitle("新对话");
            c.setMode(req.getMode() == null || req.getMode().isBlank() ? "fast" : req.getMode());
            c.setMulti(Boolean.TRUE.equals(req.getMulti()) ? 1 : 0);
            conversationMapper.insert(c);
            return c;
        }
        return conversationService.getOwn(req.getConversationId());
    }

    /** AI 侧 thread_id：按用户 + 会话隔离，避免跨账号串记忆。 */
    private String threadId(LoginUser user, ChatConversation conv) {
        return user.id() + "_" + conv.getId();
    }

    private void collect(String event, Map<String, Object> data, StringBuilder answer,
                         List<Map<String, Object>> trace, AtomicReference<String> errorMsg) {
        if (data == null) {
            return;
        }
        switch (event) {
            case "token" -> {
                String content = str(data.get("content"));
                if (!content.isEmpty()) {
                    answer.append(content);
                }
            }
            case "tool" -> {
                Map<String, Object> step = new LinkedHashMap<>();
                step.put("name", str(data.get("name")));
                step.put("content", str(data.get("content")));
                trace.add(step);
            }
            case "event" -> {
                // 多 Agent 协作事件：保留完整事件对象，供前端渲染时间线
                Map<String, Object> ev = new LinkedHashMap<>(data);
                trace.add(ev);
            }
            case "done" -> {
                String done = str(data.get("answer"));
                if (!done.isEmpty()) {
                    answer.setLength(0);
                    answer.append(done);
                }
            }
            case "error" -> errorMsg.set(str(data.get("message")));
            default -> {
            }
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

    private String errorJson(String message) {
        try {
            return objectMapper.writeValueAsString(Map.of("type", "error", "message", message));
        } catch (Exception e) {
            return "{\"type\":\"error\",\"message\":\"unknown\"}";
        }
    }

    private static String str(Object o) {
        return o == null ? "" : String.valueOf(o);
    }

    private static String abbreviate(String text, int max) {
        if (text == null) {
            return "新对话";
        }
        return text.length() <= max ? text : text.substring(0, max) + "...";
    }
}
