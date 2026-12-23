package com.ecomai.platform.eval.service;

import com.ecomai.platform.eval.entity.EvalCase;
import com.ecomai.platform.eval.entity.EvalResult;
import com.ecomai.platform.eval.entity.EvalRun;
import com.ecomai.platform.eval.mapper.EvalCaseMapper;
import com.ecomai.platform.eval.mapper.EvalResultMapper;
import com.ecomai.platform.eval.mapper.EvalRunMapper;
import com.ecomai.platform.service.AiClient;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.scheduling.annotation.Async;
import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicReference;

/**
 * 评测执行器：调用单 Agent（multi=false）回答用例问题，再用本地规则打分。
 * 打分规则（非模型评分）：
 * 1) 关键词命中：期望要点按分隔符切分，答案包含的关键词占比，权重 70%；
 * 2) 长度合理度：答案长度与期望长度/最低长度的比例，权重 30%。
 * 通过阈值 60 分。异步执行，运行状态写 eval_run。
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class EvalRunner {

    private static final double PASS_THRESHOLD = 60.0;

    private final AiClient aiClient;
    private final EvalCaseMapper evalCaseMapper;
    private final EvalResultMapper evalResultMapper;
    private final EvalRunMapper evalRunMapper;

    @Async("taskExecutor")
    public void execute(Long runId, List<Long> caseIds, String mode) {
        EvalRun run = evalRunMapper.selectById(runId);
        if (run == null) {
            return;
        }
        run.setStatus("RUNNING");
        run.setTotal(caseIds.size());
        run.setPassed(0);
        run.setAvgScore(0f);
        evalRunMapper.updateById(run);

        int passed = 0;
        double scoreSum = 0;
        for (Long caseId : caseIds) {
            EvalCase c = evalCaseMapper.selectById(caseId);
            if (c == null) {
                continue;
            }
            String answer;
            double score;
            try {
                answer = callSingleAgent(c.getQuestion(), mode == null ? "fast" : mode);
                score = score(answer, c.getExpected());
            } catch (Exception e) {
                log.warn("用例 {} 执行失败：{}", caseId, e.getMessage());
                answer = "";
                score = 0;
            }
            boolean isPassed = score >= PASS_THRESHOLD;
            EvalResult result = new EvalResult();
            result.setRunId(runId);
            result.setCaseId(caseId);
            result.setQuestion(c.getQuestion());
            result.setAnswer(answer);
            result.setScore((float) score);
            result.setPassed(isPassed ? 1 : 0);
            evalResultMapper.insert(result);

            if (isPassed) {
                passed++;
            }
            scoreSum += score;
        }

        int total = caseIds.size();
        run.setStatus("SUCCESS");
        run.setPassed(passed);
        run.setAvgScore(total == 0 ? 0f : (float) (scoreSum / total));
        evalRunMapper.updateById(run);
    }

    /** 调用单 Agent 流式接口并拼接答案。 */
    private String callSingleAgent(String question, String mode) {
        StringBuilder answer = new StringBuilder();
        AtomicReference<String> eventRef = new AtomicReference<>("");
        Map<String, Object> body = new HashMap<>();
        body.put("question", question);
        body.put("thread_id", "eval-" + question.hashCode());
        body.put("mode", mode);
        body.put("multi", false);
        aiClient.streamChat(body, eventRef::set, data -> {
            String event = eventRef.get();
            if ("token".equals(event)) {
                String content = str(data.get("content"));
                if (!content.isEmpty()) {
                    answer.append(content);
                }
            } else if ("done".equals(event)) {
                String done = str(data.get("answer"));
                if (!done.isEmpty()) {
                    answer.setLength(0);
                    answer.append(done);
                }
            } else if ("error".equals(event)) {
                throw new IllegalStateException(str(data.get("message")));
            }
        }).blockLast(java.time.Duration.ofSeconds(90));
        return answer.toString();
    }

    /** 本地规则打分：关键词命中 70% + 长度合理度 30%，返回 0-100。 */
    public double score(String answer, String expected) {
        String a = answer == null ? "" : answer.toLowerCase();
        if (a.isBlank()) {
            return 0;
        }
        List<String> keywords = keywords(expected);
        double keywordScore = keywords.isEmpty()
                ? 0.5
                : keywords.stream().filter(k -> a.contains(k.toLowerCase())).count() / (double) keywords.size();
        int expectedLen = expected == null || expected.isBlank() ? 100 : expected.length();
        double lengthScore = Math.min(1.0, a.length() / (double) Math.max(20, expectedLen));
        double score = (keywordScore * 0.7 + lengthScore * 0.3) * 100;
        return Math.round(score * 10) / 10.0;
    }

    private List<String> keywords(String expected) {
        List<String> out = new ArrayList<>();
        if (expected == null || expected.isBlank()) {
            return out;
        }
        for (String part : expected.split("[,，;；、/\\s]+")) {
            String p = part.trim();
            if (p.length() >= 2) {
                out.add(p);
            }
        }
        return out;
    }

    private static String str(Object o) {
        return o == null ? "" : String.valueOf(o);
    }
}
