package com.meterkb.platform.controller;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.meterkb.platform.service.AiClient;
import lombok.RequiredArgsConstructor;
import org.springframework.http.MediaType;
import org.springframework.http.codec.ServerSentEvent;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;
import reactor.core.publisher.Flux;

import java.time.Duration;
import java.util.List;
import java.util.Map;

/**
 * 投标文件 / 技术规范书合规审核：独立接口，不绑定会话与 Agent 记忆。
 * 上传文件 → AI 服务解析文本 → 检索知识库依据 → 流式返回审核报告。
 */
@RestController
@RequestMapping("/api/bid-review")
@RequiredArgsConstructor
public class BidReviewController {

    private final AiClient aiClient;
    private final ObjectMapper objectMapper;

    @PostMapping(value = "/stream", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    public Flux<ServerSentEvent<String>> stream(
            @RequestParam("file") MultipartFile file,
            @RequestParam(value = "requirements", required = false) String requirements,
            @RequestParam(value = "confirmed", defaultValue = "false") boolean confirmed) {
        if (file == null || file.isEmpty()) {
            return Flux.just(sse(errorJson("请上传需要审核的投标文件或技术规范书")));
        }
        List<Map<String, String>> parsed;
        try {
            parsed = aiClient.extractAttachments(List.of(file));
        } catch (Exception e) {
            return Flux.just(sse(errorJson("文档解析服务调用失败：" + e.getMessage())));
        }
        if (parsed.isEmpty()) {
            return Flux.just(sse(errorJson("文档解析失败：未获取到内容")));
        }
        Map<String, String> first = parsed.get(0);
        String kind = first.getOrDefault("kind", "document");
        String text = first.getOrDefault("text", "");
        String fileName = first.getOrDefault("fileName", file.getOriginalFilename());
        if (!"document".equals(kind) || text.isBlank() || text.startsWith("（文档中未解析出文字")) {
            return Flux.just(sse(errorJson("文档解析失败：" + text)));
        }

        return aiClient.bidReviewStream(fileName, text, requirements, confirmed)
            .onErrorResume(e -> Flux.just(errorJson("AI 服务调用失败：" + e.getMessage())))
            .map(json -> ServerSentEvent.<String>builder(json).build())
            .timeout(Duration.ofMinutes(10));
    }

    private ServerSentEvent<String> sse(String json) {
        return ServerSentEvent.<String>builder(json).build();
    }

    private String errorJson(String message) {
        try {
            return objectMapper.writeValueAsString(Map.of("type", "error", "message", message));
        } catch (Exception e) {
            return "{\"type\":\"error\",\"message\":\"unknown\"}";
        }
    }
}
