package com.meterkb.platform.controller;

import com.meterkb.platform.common.Result;
import com.meterkb.platform.dto.Requests;
import com.meterkb.platform.service.AiClient;
import com.meterkb.platform.service.ChatService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.MediaType;
import org.springframework.http.codec.ServerSentEvent;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;
import reactor.core.publisher.Flux;

import java.util.List;
import java.util.Map;

/**
 * 流式问答接口：SSE 返回，事件 data 为 JSON：
 * {type:'tool',name} / {type:'tool_result',preview} / {type:'delta',content} / {type:'done'} / {type:'error',message}
 */
@RestController
@RequestMapping("/api/chat")
@RequiredArgsConstructor
public class ChatController {

    private final ChatService chatService;
    private final AiClient aiClient;

    @PostMapping(value = "/stream", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    public Flux<ServerSentEvent<String>> stream(@Valid @RequestBody Requests.ChatSend req) {
        return chatService.stream(req);
    }

    /**
     * 带附件的流式问答：multipart 字段 conversationId / question / mode / files。
     * 附件先交给 AI 服务解析（文档转文本、图片走视觉模型），再走原有 SSE 链路。
     */
    @PostMapping(value = "/stream-attachments", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    public Flux<ServerSentEvent<String>> streamWithAttachments(
            @RequestParam("conversationId") Long conversationId,
            @RequestParam("question") String question,
            @RequestParam(value = "mode", required = false) String mode,
            @RequestParam(value = "evalMode", required = false) Boolean evalMode,
            @RequestParam(value = "multi", required = false) Boolean multi,
            @RequestParam(value = "files", required = false) List<MultipartFile> files) {
        Requests.ChatSend req = new Requests.ChatSend();
        req.setConversationId(conversationId);
        req.setQuestion(question);
        req.setMode(mode == null || mode.isBlank() ? "auto" : mode);
        req.setEvalMode(Boolean.TRUE.equals(evalMode));
        req.setMulti(Boolean.TRUE.equals(multi));
        List<Map<String, String>> attachments = aiClient.extractAttachments(
                files == null ? List.of() : files);
        return chatService.stream(req, attachments);
    }
}
