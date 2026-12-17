package com.meterkb.platform.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.meterkb.platform.common.BusinessException;
import com.meterkb.platform.dto.Requests;
import com.meterkb.platform.entity.EvalResult;
import com.meterkb.platform.mapper.EvalResultMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * 评测结果持久化与查询：逐条指标、人工打分。
 */
@Service
@RequiredArgsConstructor
public class EvalResultService {

    private final EvalResultMapper resultMapper;
    private final EvalRunService evalRunService;

    /** 批量写入某批次的逐条结果（AI 服务返回 camelCase） */
    public void saveAll(Long runId, List<Map<String, Object>> cases) {
        for (Map<String, Object> r : cases) {
            EvalResult e = new EvalResult();
            e.setRunId(runId);
            e.setCaseId(longOf(r.get("id")));
            e.setGroupName(str(r.get("group")));
            e.setQuestion(str(r.get("question")));
            e.setExpectedAnswer(str(r.get("expectedAnswer")));
            e.setExpectedDocs(joinList(r.get("expectedDocs")));
            e.setRankedDocs(joinList(r.get("rankedDocs")));
            e.setAnswer(str(r.get("answer")));
            e.setRecallAtK(EvalRunService.doubleOf(r.get("recallAtK")));
            e.setPrecisionAtK(EvalRunService.doubleOf(r.get("precisionAtK")));
            e.setMrr(EvalRunService.doubleOf(r.get("mrr")));
            e.setHitAtK(EvalRunService.doubleOf(r.get("hitAtK")));
            e.setCitationAccuracy(EvalRunService.doubleOf(r.get("citationAccuracy")));
            e.setHallucinationRate(EvalRunService.doubleOf(r.get("hallucinationRate")));
            e.setUnsupported(joinList(r.get("unsupported")));
            e.setBleu(EvalRunService.doubleOf(r.get("bleu")));
            e.setRougeL(EvalRunService.doubleOf(r.get("rougeL")));
            e.setPassed(boolOf(r.get("passed")) ? 1 : 0);
            e.setFailReason(str(r.get("failReason")));
            e.setErrorMsg(str(r.get("errorMsg")));
            e.setLatencyMs(longOf(r.get("latencyMs")));
            resultMapper.insert(e);
        }
    }

    public List<Map<String, Object>> listByRun(Long runId) {
        return resultMapper.selectList(new LambdaQueryWrapper<EvalResult>()
                        .eq(EvalResult::getRunId, runId)
                        .orderByAsc(EvalResult::getId))
                .stream().map(this::toVo).toList();
    }

    public void deleteByRun(Long runId) {
        resultMapper.delete(new LambdaQueryWrapper<EvalResult>().eq(EvalResult::getRunId, runId));
    }

    /** 人工打分：评分 1-5 + 错误类型 + 备注，均可选（留空即清空该项） */
    public Map<String, Object> score(Requests.ManualScore req) {
        EvalResult e = resultNotNull(req.resultId);
        e.setManualScore(req.score);
        e.setManualErrorType(req.errorType);
        e.setManualComment(req.comment);
        resultMapper.updateById(e);
        return toVo(e);
    }

    public EvalResult resultNotNull(Long id) {
        EvalResult e = resultMapper.selectById(id);
        if (e == null) {
            throw new BusinessException("评测结果不存在");
        }
        return e;
    }

    public Map<String, Object> toVo(EvalResult e) {
        Map<String, Object> vo = new HashMap<>();
        vo.put("id", e.getId());
        vo.put("runId", e.getRunId());
        vo.put("caseId", e.getCaseId());
        vo.put("groupName", e.getGroupName());
        vo.put("question", e.getQuestion());
        vo.put("expectedAnswer", e.getExpectedAnswer());
        vo.put("expectedDocs", e.getExpectedDocs());
        vo.put("rankedDocs", e.getRankedDocs());
        vo.put("answer", e.getAnswer());
        vo.put("recallAtK", e.getRecallAtK());
        vo.put("precisionAtK", e.getPrecisionAtK());
        vo.put("mrr", e.getMrr());
        vo.put("hitAtK", e.getHitAtK());
        vo.put("citationAccuracy", e.getCitationAccuracy());
        vo.put("hallucinationRate", e.getHallucinationRate());
        vo.put("unsupported", e.getUnsupported());
        vo.put("bleu", e.getBleu());
        vo.put("rougeL", e.getRougeL());
        vo.put("passed", e.getPassed() != null && e.getPassed() == 1);
        vo.put("failReason", e.getFailReason());
        vo.put("errorMsg", e.getErrorMsg());
        vo.put("latencyMs", e.getLatencyMs());
        vo.put("manualScore", e.getManualScore());
        vo.put("manualErrorType", e.getManualErrorType());
        vo.put("manualComment", e.getManualComment());
        return vo;
    }

    private static String str(Object v) {
        return v == null ? null : String.valueOf(v);
    }

    private static Long longOf(Object v) {
        return v instanceof Number n ? n.longValue() : null;
    }

    private static boolean boolOf(Object v) {
        return v instanceof Boolean b ? b : (v instanceof Number n && n.intValue() != 0);
    }

    /** List<String> 或逗号串统一成逗号分隔字符串 */
    private static String joinList(Object v) {
        if (v == null) {
            return null;
        }
        if (v instanceof List<?> list) {
            return list.stream().map(String::valueOf).reduce((a, b) -> a + "," + b).orElse(null);
        }
        return String.valueOf(v);
    }
}
