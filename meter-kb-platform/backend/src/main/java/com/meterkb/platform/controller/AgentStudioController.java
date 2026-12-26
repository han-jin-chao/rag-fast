package com.meterkb.platform.controller;

import com.meterkb.platform.common.Result;
import com.meterkb.platform.service.AiClient;
import lombok.RequiredArgsConstructor;
import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;
import reactor.core.publisher.Flux;

import java.io.IOException;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;

/**
 * 多 Agent 协作工作台：工作流拓扑、任务发起（SSE 实时轨迹）、历史记录查询。
 */
@RestController
@RequestMapping("/api/agents")
@RequiredArgsConstructor
public class AgentStudioController {

    private final AiClient aiClient;

    /** 工作流拓扑（节点/边），供前端渲染协作图 */
    @GetMapping("/graph")
    public Result<Map<String, Object>> graph() {
        return Result.ok(aiClient.agentGraph());
    }

    /** 历史协作摘要 */
    @GetMapping("/runs")
    public Result<List<Map<String, Object>>> runs(
            @RequestParam(defaultValue = "20") int limit) {
        return Result.ok(aiClient.agentRuns(limit));
    }

    /** 单条协作完整轨迹 */
    @GetMapping("/runs/{runId}")
    public Result<Map<String, Object>> runDetail(@PathVariable String runId) {
        return Result.ok(aiClient.agentRunDetail(runId));
    }

    /**
     * 发起协作任务并以 SSE 推送调度轨迹。这里用 SseEmitter 适配 MVC，
     * 订阅 AI 服务的 Flux 流，逐事件转发给前端。
     */
    @PostMapping(value = "/run", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    public SseEmitter run(@RequestParam String task,
                          @RequestParam(defaultValue = "deep") String mode,
                          @RequestParam(required = false) String threadId) {
        return stream(aiClient.agentRunStream(task, mode, threadId));
    }

    /**
     * 人工确认后从断点续跑多 Agent 任务（SSE）。
     * 与 /run 使用同一套事件类型；threadId 对应挂起时的会话线程。
     */
    @PostMapping(value = "/runs/{threadId}/resume", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    public SseEmitter resume(@PathVariable String threadId,
                             @RequestBody(required = false) Map<String, Object> body) {
        Map<String, Object> safeBody = body == null ? Map.of() : body;
        String action = String.valueOf(safeBody.getOrDefault("action", "proceed"));
        String note = String.valueOf(safeBody.getOrDefault("note", ""));
        return stream(aiClient.agentResumeStream(threadId, action, note));
    }

    /** 把 AI 服务的 SSE Flux 逐事件转发到 SseEmitter。 */
    private SseEmitter stream(Flux<String> stream) {
        SseEmitter emitter = new SseEmitter(0L); // 不超时：多 Agent 任务耗时较长
        var executor = Executors.newSingleThreadExecutor();
        executor.submit(() -> {
            CountDownLatch latch = new CountDownLatch(1);
            stream.subscribe(
                    data -> {
                        try {
                            emitter.send(SseEmitter.event().data(data));
                        } catch (IOException e) {
                            emitter.completeWithError(e);
                            latch.countDown();
                        }
                    },
                    err -> {
                        emitter.completeWithError(err);
                        latch.countDown();
                    },
                    () -> {
                        emitter.complete();
                        latch.countDown();
                    });
            try {
                latch.await();
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                emitter.completeWithError(e);
            } finally {
                executor.shutdown();
            }
        });
        return emitter;
    }
}
