package com.ecomai.platform.agent.controller;

import com.ecomai.platform.agent.entity.AgentRun;
import com.ecomai.platform.agent.service.AgentService;
import com.ecomai.platform.aop.OperationLog;
import com.ecomai.platform.common.PageResult;
import com.ecomai.platform.common.Result;
import com.ecomai.platform.dto.Requests;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.codec.ServerSentEvent;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import reactor.core.publisher.Flux;

import java.util.Map;

/** 多 Agent 工作台：图结构、运行记录、流式执行。 */
@RestController
@RequestMapping("/api/agents")
@RequiredArgsConstructor
public class AgentStudioController {

    private final AgentService agentService;

    @OperationLog(value = "查询协作图", module = "多Agent")
    @GetMapping("/graph")
    public Result<Map<String, Object>> graph() {
        return Result.ok(agentService.graph());
    }

    @OperationLog(value = "运行记录分页", module = "多Agent")
    @GetMapping("/runs")
    public Result<PageResult<AgentRun>> runs(@RequestParam(defaultValue = "1") int page,
                                       @RequestParam(defaultValue = "10") int size,
                                       @RequestParam(required = false) String keyword) {
        return Result.ok(agentService.pageRuns(page, size, keyword));
    }

    @OperationLog(value = "运行详情", module = "多Agent")
    @GetMapping("/runs/{runId}")
    public Result<Map<String, Object>> runDetail(@PathVariable String runId) {
        return Result.ok(agentService.runDetail(runId));
    }

    @OperationLog(value = "多Agent协作执行", module = "多Agent")
    @PostMapping(value = "/run", produces = "text/event-stream")
    public Flux<ServerSentEvent<String>> run(@Valid @RequestBody Requests.AgentRun req) {
        return agentService.runStream(req);
    }
}
