package com.meterkb.platform.service;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.scheduling.annotation.Async;
import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/**
 * 异步执行评测批次：调用 AI 服务跑完一批用例后，逐条落库并回写聚合指标。
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class EvalRunner {

    private final AiClient aiClient;
    private final EvalRunService evalRunService;
    private final EvalResultService evalResultService;

    @Async("taskExecutor")
    @SuppressWarnings("unchecked")
    public void execute(Long runId, List<Map<String, Object>> cases, String mode, int k) {
        try {
            log.info("开始执行评测批次 {}，模式 {}，用例数 {}", runId, mode, cases.size());
            Map<String, Object> resp = aiClient.evalRun(cases, mode, k);
            if (resp == null) {
                evalRunService.markFailed(runId, "AI 服务未返回结果");
                return;
            }
            Object casesObj = resp.get("cases");
            if (casesObj instanceof List<?> list) {
                List<Map<String, Object>> resultList = new ArrayList<>();
                for (Object o : list) {
                    if (o instanceof Map<?, ?> m) {
                        resultList.add((Map<String, Object>) m);
                    }
                }
                evalResultService.saveAll(runId, resultList);
            }
            Object metricsObj = resp.get("metrics");
            evalRunService.saveMetrics(runId, metricsObj instanceof Map<?, ?> mm
                    ? (Map<String, Object>) mm : Map.of());
            log.info("评测批次 {} 执行完成", runId);
        } catch (Exception e) {
            log.error("评测批次 {} 执行失败", runId, e);
            evalRunService.markFailed(runId, truncate(e.getMessage()));
        }
    }

    private static String truncate(String msg) {
        if (msg == null) {
            return "评测执行异常";
        }
        return msg.length() > 900 ? msg.substring(0, 900) : msg;
    }
}
