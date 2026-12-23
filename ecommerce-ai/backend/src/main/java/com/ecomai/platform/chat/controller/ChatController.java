package com.ecomai.platform.chat.controller;

import com.ecomai.platform.aop.OperationLog;
import com.ecomai.platform.chat.service.ChatService;
import com.ecomai.platform.dto.Requests;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.http.codec.ServerSentEvent;
import reactor.core.publisher.Flux;

/**
 * 流式问答入口：调用 AI 服务并透传 SSE 事件。
 * 后端只落库 chat_conversation / chat_message，不保存 AI 会话。
 */
@RestController
@RequestMapping("/api/chat")
@RequiredArgsConstructor
public class ChatController {

    private final ChatService chatService;

    @OperationLog(value = "流式问答", module = "对话")
    @PostMapping(value = "/stream", produces = "text/event-stream")
    public Flux<ServerSentEvent<String>> stream(@Valid @RequestBody Requests.ChatStream req) {
        return chatService.stream(req);
    }
}
