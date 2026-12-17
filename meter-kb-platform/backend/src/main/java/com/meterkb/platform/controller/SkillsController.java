package com.meterkb.platform.controller;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.meterkb.platform.common.Result;
import com.meterkb.platform.service.AiClient;
import lombok.RequiredArgsConstructor;
import org.springframework.http.MediaType;
import org.springframework.http.codec.ServerSentEvent;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import reactor.core.publisher.Flux;

import java.time.Duration;
import java.util.HashMap;
import java.util.Map;

/**
 * 企业级 Skill 管理接口：技能目录、详情、热加载、启停、审计、流式运行。
 */
@RestController
@RequestMapping("/api/skills")
@RequiredArgsConstructor
public class SkillsController {

    private final AiClient aiClient;
    private final ObjectMapper objectMapper;

    @GetMapping
    public Result<Map<String, Object>> list(
            @RequestParam(value = "status", required = false) String status) {
        return Result.ok(aiClient.listSkills(status));
    }

    @GetMapping("/audit")
    public Result<Map<String, Object>> audit(
            @RequestParam(value = "limit", defaultValue = "50") int limit) {
        return Result.ok(aiClient.skillAudit(Math.max(1, Math.min(limit, 500))));
    }

    @PostMapping("/reload")
    public Result<Map<String, Object>> reload() {
        return Result.ok(aiClient.reloadSkills());
    }

    @GetMapping("/{skillId}")
    public Result<Map<String, Object>> detail(@PathVariable String skillId) {
        return Result.ok(aiClient.getSkill(skillId));
    }

    @PostMapping("/{skillId}/status")
    public Result<Map<String, Object>> setStatus(
            @PathVariable String skillId, @RequestBody Map<String, String> body) {
        String status = body == null ? "" : body.getOrDefault("status", "");
        return Result.ok(aiClient.setSkillStatus(skillId, status));
    }

    @PostMapping(value = "/{skillId}/run", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    @SuppressWarnings("unchecked")
    public Flux<ServerSentEvent<String>> run(
            @PathVariable String skillId, @RequestBody Map<String, Object> body) {
        Map<String, Object> inputs = new HashMap<>();
        Object raw = body == null ? null : body.get("inputs");
        if (raw instanceof Map<?, ?> map) {
            map.forEach((k, v) -> inputs.put(String.valueOf(k), v));
        }
        boolean confirmed = body != null && Boolean.TRUE.equals(body.get("confirmed"));
        return aiClient.skillRunStream(skillId, inputs, confirmed)
            .onErrorResume(e -> Flux.just(errorJson("AI 服务调用失败：" + e.getMessage())))
            .map(json -> ServerSentEvent.<String>builder(json).build())
            .timeout(Duration.ofMinutes(10));
    }

    private String errorJson(String message) {
        try {
            return objectMapper.writeValueAsString(Map.of("type", "error", "message", message));
        } catch (Exception e) {
            return "{\"type\":\"error\",\"message\":\"unknown\"}";
        }
    }
}
