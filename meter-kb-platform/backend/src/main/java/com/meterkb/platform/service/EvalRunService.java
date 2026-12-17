package com.meterkb.platform.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.meterkb.platform.entity.EvalRun;
import com.meterkb.platform.mapper.EvalRunMapper;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

import java.util.Map;

/**
 * 评测批次状态与聚合指标回写。
 * 独立成服务是为了打破 EvalService ↔ EvalRunner 的循环依赖：
 * 两者都依赖本服务，彼此不再直接互相注入。
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class EvalRunService {

    private final EvalRunMapper runMapper;
    private final ObjectMapper objectMapper;

    /** 批次跑完：写入聚合指标并置为 DONE */
    public void saveMetrics(Long runId, Map<String, Object> metrics) {
        EvalRun run = runMapper.selectById(runId);
        if (run == null) {
            return;
        }
        run.setStatus(EvalRun.DONE);
        run.setCaseCount(intOf(metrics.get("total"), run.getCaseCount()));
        run.setPassCount(intOf(metrics.get("passed"), 0));
        run.setPassRate(doubleOf(metrics.get("passRate")));
        run.setAvgRecall(doubleOf(metrics.get("avgRecall")));
        run.setAvgPrecision(doubleOf(metrics.get("avgPrecision")));
        run.setAvgMrr(doubleOf(metrics.get("avgMrr")));
        run.setAvgBleu(doubleOf(metrics.get("avgBleu")));
        run.setAvgRouge(doubleOf(metrics.get("avgRouge")));
        run.setAvgCitation(doubleOf(metrics.get("avgCitation")));
        run.setAvgHallucination(doubleOf(metrics.get("avgHallucination")));
        try {
            run.setMetricsJson(objectMapper.writeValueAsString(metrics));
        } catch (Exception e) {
            log.warn("序列化评测聚合失败：{}", e.getMessage());
        }
        runMapper.updateById(run);
    }

    /** 批次异常：置为 FAILED 并记录原因 */
    public void markFailed(Long runId, String message) {
        EvalRun run = new EvalRun();
        run.setId(runId);
        run.setStatus(EvalRun.FAILED);
        run.setErrorMsg(message == null ? "评测执行异常" : message);
        runMapper.updateById(run);
    }

    public static Integer intOf(Object v, Integer def) {
        return v instanceof Number n ? n.intValue() : def;
    }

    public static Double doubleOf(Object v) {
        return v instanceof Number n ? n.doubleValue() : null;
    }
}
