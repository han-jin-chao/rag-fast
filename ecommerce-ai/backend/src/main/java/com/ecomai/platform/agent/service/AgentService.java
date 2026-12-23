package com.ecomai.platform.agent.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.ecomai.platform.agent.entity.AgentEvent;
import com.ecomai.platform.agent.entity.AgentRun;
import com.ecomai.platform.agent.mapper.AgentEventMapper;
import com.ecomai.platform.agent.mapper.AgentRunMapper;
import com.ecomai.platform.common.BusinessException;
import com.ecomai.platform.common.PageResult;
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
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

/** 多 Agent 协作：图结构、运行记录、SSE 流式执行，并把事件逐条落 agent_event。 */
@Slf4j
@Service
@RequiredArgsConstructor
public class AgentService extends ServiceImpl<AgentRunMapper, AgentRun> {

    private final AgentEventMapper agentEventMapper;
    private final AiClient aiClient;
    private final ObjectMapper objectMapper;

    public Map<String, Object> graph() {
        return aiClient.getJson("/api/graph");
    }

    public PageResult<AgentRun> pageRuns(int page, int size, String keyword) {
        LoginUser user = SecurityUtils.current();
        LambdaQueryWrapper<AgentRun> wrapper = new LambdaQueryWrapper<AgentRun>()
                .like(keyword != null && !keyword.isBlank(), AgentRun::getTask, keyword)
                .eq(!user.isAdmin(), AgentRun::getUserId, user.id())
                .orderByDesc(AgentRun::getId);
        Page<AgentRun> result = page(new Page<>(page, size), wrapper);
        return PageResult.of(result.getRecords(), result.getTotal());
    }

    public Map<String, Object> runDetail(String runId) {
        AgentRun run = getByRunId(runId);
        if (run == null) {
            throw new BusinessException("运行记录不存在");
        }
        LoginUser user = SecurityUtils.current();
        if (!user.isAdmin() && !run.getUserId().equals(user.id())) {
            throw new BusinessException("运行记录不存在");
        }
        List<AgentEvent> events = agentEventMapper.selectList(
                new LambdaQueryWrapper<AgentEvent>()
                        .eq(AgentEvent::getRunId, runId)
                        .orderByAsc(AgentEvent::getSeq));
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("run", run);
        data.put("events", events);
        return data;
    }

    /** 多 Agent 流式执行：每个事件落 agent_event，结束时写 agent_run 状态。 */
    public Flux<ServerSentEvent<String>> runStream(Requests.AgentRun req) {
        LoginUser user = SecurityUtils.current();
        String runId = UUID.randomUUID().toString().replace("-", "");
        String mode = req.getMode() == null || req.getMode().isBlank() ? "deep" : req.getMode();

        AgentRun run = new AgentRun();
        run.setRunId(runId);
        run.setUserId(user.id());
        run.setTask(req.getTask());
        run.setMode(mode);
        run.setStatus("RUNNING");
        save(run);

        long start = System.currentTimeMillis();
        AtomicInteger seq = new AtomicInteger(0);
        AtomicReference<String> eventRef = new AtomicReference<>("");
        AtomicReference<String> answer = new AtomicReference<>("");
        AtomicReference<String> error = new AtomicReference<>();

        Map<String, Object> body = new HashMap<>();
        body.put("question", req.getTask());
        body.put("mode", mode);
        body.put("thread_id", req.getThreadId() == null || req.getThreadId().isBlank()
                ? runId : req.getThreadId());
        body.put("multi", true);

        Flux<String> raw = aiClient.streamChat(body,
                        event -> eventRef.set(event),
                        data -> {
                            String event = eventRef.get();
                            if ("done".equals(event)) {
                                answer.set(str(data.get("answer")));
                            } else if ("error".equals(event)) {
                                error.set(str(data.get("message")));
                            }
                        })
                .onErrorResume(e -> {
                    String msg = "多 Agent 协作失败：" + e.getMessage();
                    error.set(msg);
                    return Flux.just(errorJson(msg));
                });

        return raw
                .doOnNext(json -> persistEvent(runId, seq.getAndIncrement(), eventRef.get(), json))
                .doOnComplete(() -> finishRun(runId, error.get() == null ? "SUCCESS" : "FAILED",
                        answer.get(), start))
                .map(json -> ServerSentEvent.<String>builder(json)
                        .event(eventRef.get())
                        .build())
                .timeout(Duration.ofMinutes(15));
    }

    private void persistEvent(String runId, int seq, String eventType, String json) {
        try {
            AgentEvent event = new AgentEvent();
            event.setRunId(runId);
            event.setSeq(seq);
            event.setEventType(eventType);
            event.setNode(extractNode(json));
            event.setPayload(json.length() > 4000 ? json.substring(0, 4000) : json);
            agentEventMapper.insert(event);
        } catch (Exception e) {
            log.warn("agent_event 落库失败 runId={}：{}", runId, e.getMessage());
        }
    }

    private String extractNode(String json) {
        try {
            Map<?, ?> map = objectMapper.readValue(json, Map.class);
            Object node = map.get("node") != null ? map.get("node") : map.get("agent");
            return node == null ? null : String.valueOf(node);
        } catch (Exception e) {
            return null;
        }
    }

    private void finishRun(String runId, String status, String answer, long start) {
        try {
            LambdaUpdateWrapper<AgentRun> wrapper = new LambdaUpdateWrapper<AgentRun>()
                    .eq(AgentRun::getRunId, runId)
                    .set(AgentRun::getStatus, status)
                    .set(AgentRun::getAnswer, answer == null ? "" : answer)
                    .set(AgentRun::getDurationMs, System.currentTimeMillis() - start);
            update(wrapper);
        } catch (Exception e) {
            log.warn("agent_run 状态回写失败 runId={}：{}", runId, e.getMessage());
        }
    }

    private AgentRun getByRunId(String runId) {
        return getOne(new LambdaQueryWrapper<AgentRun>().eq(AgentRun::getRunId, runId));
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
}
