package com.ecomai.platform.assess.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.ecomai.platform.assess.entity.AssessCommission;
import com.ecomai.platform.assess.entity.AssessPeriod;
import com.ecomai.platform.assess.entity.AssessRule;
import com.ecomai.platform.assess.entity.AssessScore;
import com.ecomai.platform.assess.entity.AssessTarget;
import com.ecomai.platform.assess.mapper.AssessCommissionMapper;
import com.ecomai.platform.assess.mapper.AssessPeriodMapper;
import com.ecomai.platform.assess.mapper.AssessRuleMapper;
import com.ecomai.platform.assess.mapper.AssessScoreMapper;
import com.ecomai.platform.assess.mapper.AssessTargetMapper;
import com.ecomai.platform.common.BusinessException;
import com.ecomai.platform.common.PageResult;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;

/** 销售考核服务：周期、目标、规则、评分、提成、汇总统计。 */
@Service
@RequiredArgsConstructor
public class AssessService extends ServiceImpl<AssessPeriodMapper, AssessPeriod> {

    private final AssessTargetMapper targetMapper;
    private final AssessRuleMapper ruleMapper;
    private final AssessScoreMapper scoreMapper;
    private final AssessCommissionMapper commissionMapper;
    private final ObjectMapper objectMapper;

    // ==================== 周期 ====================

    public PageResult<AssessPeriod> periodPage(String keyword, int page, int size) {
        LambdaQueryWrapper<AssessPeriod> wrapper = new LambdaQueryWrapper<AssessPeriod>()
                .like(keyword != null && !keyword.isBlank(), AssessPeriod::getName, keyword)
                .orderByDesc(AssessPeriod::getId);
        Page<AssessPeriod> result = page(new Page<>(page, size), wrapper);
        return PageResult.of(result.getRecords(), result.getTotal());
    }

    public AssessPeriod periodDetail(Long id) {
        AssessPeriod period = getById(id);
        if (period == null) {
            throw new BusinessException("考核周期不存在");
        }
        return period;
    }

    public AssessPeriod createPeriod(Map<String, Object> req) {
        AssessPeriod period = new AssessPeriod();
        period.setName(str(req.get("name")));
        period.setStartDate(parseDate(req.get("startDate")));
        period.setEndDate(parseDate(req.get("endDate")));
        period.setStatus(str(req.getOrDefault("status", "OPEN")));
        if (period.getName() == null || period.getName().isBlank()) {
            throw new BusinessException("周期名称不能为空");
        }
        if (period.getStartDate() == null || period.getEndDate() == null) {
            throw new BusinessException("周期起止日期不能为空");
        }
        if (period.getEndDate().isBefore(period.getStartDate())) {
            throw new BusinessException("结束日期不能早于开始日期");
        }
        save(period);
        return period;
    }

    public AssessPeriod updatePeriod(Long id, Map<String, Object> req) {
        AssessPeriod period = periodDetail(id);
        if (req.containsKey("name")) {
            period.setName(str(req.get("name")));
        }
        if (req.containsKey("startDate")) {
            period.setStartDate(parseDate(req.get("startDate")));
        }
        if (req.containsKey("endDate")) {
            period.setEndDate(parseDate(req.get("endDate")));
        }
        if (req.containsKey("status")) {
            period.setStatus(str(req.get("status")));
        }
        if (period.getStartDate() != null && period.getEndDate() != null
                && period.getEndDate().isBefore(period.getStartDate())) {
            throw new BusinessException("结束日期不能早于开始日期");
        }
        updateById(period);
        return period;
    }

    @Transactional
    public void deletePeriod(Long id) {
        if (getById(id) == null) {
            throw new BusinessException("考核周期不存在");
        }
        removeById(id);
    }

    // ==================== 目标 ====================

    public PageResult<AssessTarget> targetPage(Long periodId, Long userId, int page, int size) {
        LambdaQueryWrapper<AssessTarget> wrapper = new LambdaQueryWrapper<AssessTarget>()
                .eq(periodId != null, AssessTarget::getPeriodId, periodId)
                .eq(userId != null, AssessTarget::getUserId, userId)
                .orderByAsc(AssessTarget::getUserId)
                .orderByDesc(AssessTarget::getId);
        Page<AssessTarget> result = new Page<>(page, size);
        targetMapper.selectPage(result, wrapper);
        return PageResult.of(result.getRecords(), result.getTotal());
    }

    /** 批量保存目标：同周期同人同指标已存在则覆盖，否则新增。 */
    @Transactional
    public List<AssessTarget> saveTargets(Long periodId, List<Map<String, Object>> items) {
        if (periodId == null) {
            throw new BusinessException("periodId 不能为空");
        }
        if (items == null || items.isEmpty()) {
            throw new BusinessException("目标列表不能为空");
        }
        List<AssessTarget> saved = new ArrayList<>();
        for (Map<String, Object> item : items) {
            Long userId = num(item.get("userId")).longValue();
            String metricCode = str(item.get("metricCode"));
            if (userId == null || metricCode == null || metricCode.isBlank()) {
                throw new BusinessException("userId 与 metricCode 不能为空");
            }
            AssessTarget exist = targetMapper.selectOne(new LambdaQueryWrapper<AssessTarget>()
                    .eq(AssessTarget::getPeriodId, periodId)
                    .eq(AssessTarget::getUserId, userId)
                    .eq(AssessTarget::getMetricCode, metricCode)
                    , false);
            AssessTarget target = exist != null ? exist : new AssessTarget();
            target.setPeriodId(periodId);
            target.setUserId(userId);
            target.setMetricCode(metricCode);
            target.setMetricName(str(item.get("metricName")));
            target.setTargetValue(num(item.get("targetValue")).doubleValue());
            target.setUnit(str(item.get("unit")));
            Double weight = num(item.get("weight")).doubleValue();
            target.setWeight(weight != null ? weight : 1.0);
            if (item.containsKey("actualValue") && item.get("actualValue") != null) {
                target.setActualValue(num(item.get("actualValue")).doubleValue());
            } else if (exist == null) {
                target.setActualValue(null);
            }
            if (exist == null) {
                targetMapper.insert(target);
            } else {
                targetMapper.updateById(target);
            }
            saved.add(target);
        }
        return saved;
    }

    public AssessTarget updateTarget(Long id, Map<String, Object> req) {
        AssessTarget target = targetMapper.selectById(id);
        if (target == null) {
            throw new BusinessException("考核目标不存在");
        }
        if (req.containsKey("actualValue")) {
            target.setActualValue(req.get("actualValue") == null
                    ? null : num(req.get("actualValue")).doubleValue());
        }
        if (req.containsKey("targetValue")) {
            target.setTargetValue(num(req.get("targetValue")).doubleValue());
        }
        if (req.containsKey("weight")) {
            target.setWeight(num(req.get("weight")).doubleValue());
        }
        if (req.containsKey("metricName")) {
            target.setMetricName(str(req.get("metricName")));
        }
        if (req.containsKey("unit")) {
            target.setUnit(str(req.get("unit")));
        }
        targetMapper.updateById(target);
        return target;
    }

    // ==================== 规则 ====================

    public List<AssessRule> ruleList(String metricCode, Integer enabled) {
        return ruleMapper.selectList(new LambdaQueryWrapper<AssessRule>()
                .eq(metricCode != null && !metricCode.isBlank(), AssessRule::getMetricCode, metricCode)
                .eq(enabled != null, AssessRule::getEnabled, enabled)
                .orderByDesc(AssessRule::getId));
    }

    public AssessRule createRule(Map<String, Object> req) {
        AssessRule rule = new AssessRule();
        rule.setName(str(req.get("name")));
        rule.setMetricCode(str(req.get("metricCode")));
        rule.setRuleType(str(req.getOrDefault("ruleType", "LINEAR")));
        rule.setConfigJson(str(req.get("configJson")));
        rule.setRedLine(intVal(req.get("redLine"), 0));
        rule.setEnabled(intVal(req.get("enabled"), 1));
        if (rule.getName() == null || rule.getName().isBlank()
                || rule.getMetricCode() == null || rule.getMetricCode().isBlank()) {
            throw new BusinessException("规则名称与指标编码不能为空");
        }
        validateConfig(rule.getConfigJson());
        ruleMapper.insert(rule);
        return rule;
    }

    public AssessRule updateRule(Long id, Map<String, Object> req) {
        AssessRule rule = ruleMapper.selectById(id);
        if (rule == null) {
            throw new BusinessException("考核规则不存在");
        }
        if (req.containsKey("name")) {
            rule.setName(str(req.get("name")));
        }
        if (req.containsKey("metricCode")) {
            rule.setMetricCode(str(req.get("metricCode")));
        }
        if (req.containsKey("ruleType")) {
            rule.setRuleType(str(req.get("ruleType")));
        }
        if (req.containsKey("configJson")) {
            rule.setConfigJson(str(req.get("configJson")));
        }
        if (req.containsKey("redLine")) {
            rule.setRedLine(intVal(req.get("redLine"), 0));
        }
        if (req.containsKey("enabled")) {
            rule.setEnabled(intVal(req.get("enabled"), 1));
        }
        validateConfig(rule.getConfigJson());
        ruleMapper.updateById(rule);
        return rule;
    }

    @Transactional
    public void deleteRule(Long id) {
        if (ruleMapper.selectById(id) == null) {
            throw new BusinessException("考核规则不存在");
        }
        ruleMapper.deleteById(id);
    }

    private void validateConfig(String configJson) {
        if (configJson != null && !configJson.isBlank()) {
            try {
                objectMapper.readTree(configJson);
            } catch (Exception e) {
                throw new BusinessException("configJson 不是合法 JSON");
            }
        }
    }

    // ==================== 评分 ====================

    public PageResult<AssessScore> scorePage(Long periodId, Long userId, int page, int size) {
        LambdaQueryWrapper<AssessScore> wrapper = new LambdaQueryWrapper<AssessScore>()
                .eq(periodId != null, AssessScore::getPeriodId, periodId)
                .eq(userId != null, AssessScore::getUserId, userId)
                .orderByAsc(AssessScore::getUserId)
                .orderByAsc(AssessScore::getDimension);
        Page<AssessScore> result = new Page<>(page, size);
        scoreMapper.selectPage(result, wrapper);
        return PageResult.of(result.getRecords(), result.getTotal());
    }

    /** 保存评分：同周期同人同维度覆盖更新；末尾重算 finalScore 与排名并标记红线。 */
    @Transactional
    public List<AssessScore> saveScores(List<Map<String, Object>> items, Long gradedBy) {
        if (items == null || items.isEmpty()) {
            throw new BusinessException("评分列表不能为空");
        }
        List<Long> periods = new ArrayList<>();
        for (Map<String, Object> item : items) {
            Long periodId = num(item.get("periodId")).longValue();
            Long userId = num(item.get("userId")).longValue();
            String dimension = str(item.get("dimension"));
            if (periodId == null || userId == null || dimension == null || dimension.isBlank()) {
                throw new BusinessException("periodId、userId、dimension 不能为空");
            }
            AssessScore exist = scoreMapper.selectOne(new LambdaQueryWrapper<AssessScore>()
                    .eq(AssessScore::getPeriodId, periodId)
                    .eq(AssessScore::getUserId, userId)
                    .eq(AssessScore::getDimension, dimension)
                    , false);
            AssessScore score = exist != null ? exist : new AssessScore();
            score.setPeriodId(periodId);
            score.setUserId(userId);
            score.setDimension(dimension);
            score.setScore(num(item.get("score")).doubleValue());
            score.setWeight(item.get("weight") == null ? 1.0 : num(item.get("weight")).doubleValue());
            score.setGradedBy(gradedBy);
            if (item.containsKey("remark")) {
                score.setRemark(str(item.get("remark")));
            }
            if (exist == null) {
                scoreMapper.insert(score);
            } else {
                scoreMapper.updateById(score);
            }
            if (!periods.contains(periodId)) {
                periods.add(periodId);
            }
        }
        boolean hasRedLineRule = hasRedLineRule();
        List<AssessScore> result = new ArrayList<>();
        for (Long periodId : periods) {
            recalc(periodId);
            List<AssessScore> periodScores = scoreMapper.selectList(
                    new LambdaQueryWrapper<AssessScore>().eq(AssessScore::getPeriodId, periodId));
            markRedLine(periodScores, hasRedLineRule);
            result.addAll(periodScores);
        }
        return result;
    }

    /** 重算某周期的 finalScore（用户加权总分）并按分数降序写 rankNo。 */
    private void recalc(Long periodId) {
        List<AssessScore> scores = scoreMapper.selectList(
                new LambdaQueryWrapper<AssessScore>().eq(AssessScore::getPeriodId, periodId));
        if (scores.isEmpty()) {
            return;
        }
        Map<Long, Double> finalByUser = new LinkedHashMap<>();
        for (Map.Entry<Long, List<AssessScore>> entry : scores.stream()
                .collect(Collectors.groupingBy(AssessScore::getUserId)).entrySet()) {
            double sumScoreWeight = 0;
            double sumWeight = 0;
            for (AssessScore s : entry.getValue()) {
                double w = s.getWeight() == null ? 1.0 : s.getWeight();
                sumScoreWeight += s.getScore() * w;
                sumWeight += w;
            }
            finalByUser.put(entry.getKey(), sumWeight == 0 ? 0 : sumScoreWeight / sumWeight);
        }
        // 排名按 finalScore 降序，同分并列同名次
        List<Map.Entry<Long, Double>> sorted = finalByUser.entrySet().stream()
                .sorted(Map.Entry.<Long, Double>comparingByValue(Comparator.reverseOrder()))
                .toList();
        Map<Long, Integer> rankByUser = new HashMap<>();
        int rank = 0;
        Double prev = null;
        for (int i = 0; i < sorted.size(); i++) {
            double v = sorted.get(i).getValue();
            if (prev == null || Double.compare(v, prev) != 0) {
                rank = i + 1;
                prev = v;
            }
            rankByUser.put(sorted.get(i).getKey(), rank);
        }
        for (AssessScore s : scores) {
            s.setFinalScore(finalByUser.get(s.getUserId()));
            s.setRankNo(rankByUser.get(s.getUserId()));
            scoreMapper.updateById(s);
        }
    }

    private boolean hasRedLineRule() {
        return ruleMapper.selectCount(new LambdaQueryWrapper<AssessRule>()
                .eq(AssessRule::getRedLine, 1)
                .eq(AssessRule::getEnabled, 1)) > 0;
    }

    private void markRedLine(List<AssessScore> scores, boolean hasRedLineRule) {
        if (!hasRedLineRule) {
            return;
        }
        // 同一用户所有维度行共享 finalScore，任一低于 60 即整组标红线
        scores.forEach(s -> s.setRedLine(s.getFinalScore() != null && s.getFinalScore() < 60));
    }

    /** 汇总统计：人数、平均分、最高分、红线人数。 */
    public Map<String, Object> summary(Long periodId) {
        if (periodId == null) {
            throw new BusinessException("periodId 不能为空");
        }
        List<AssessScore> scores = scoreMapper.selectList(
                new LambdaQueryWrapper<AssessScore>().eq(AssessScore::getPeriodId, periodId));
        Map<Long, Double> finalByUser = new LinkedHashMap<>();
        for (AssessScore s : scores) {
            finalByUser.putIfAbsent(s.getUserId(), s.getFinalScore() == null ? 0 : s.getFinalScore());
        }
        int headcount = finalByUser.size();
        double avg = headcount == 0 ? 0
                : finalByUser.values().stream().mapToDouble(Double::doubleValue).average().orElse(0);
        double max = headcount == 0 ? 0
                : finalByUser.values().stream().mapToDouble(Double::doubleValue).max().orElse(0);
        long redLineCount = headcount == 0 || !hasRedLineRule()
                ? 0
                : finalByUser.values().stream().filter(v -> v < 60).count();
        Map<String, Object> result = new HashMap<>();
        result.put("periodId", periodId);
        result.put("headcount", headcount);
        result.put("avgScore", Math.round(avg * 100.0) / 100.0);
        result.put("maxScore", Math.round(max * 100.0) / 100.0);
        result.put("redLineCount", redLineCount);
        return result;
    }

    // ==================== 提成 ====================

    /** 按规则 tiers 计算绩效系数并落提成记录；同周期同人覆盖更新。 */
    @Transactional
    public AssessCommission calcCommission(Long periodId, Long userId, Double baseAmount) {
        if (periodId == null || userId == null) {
            throw new BusinessException("periodId 与 userId 不能为空");
        }
        double finalScore = userFinalScore(periodId, userId);
        double factor = perfFactor(finalScore);
        double amount = baseAmount == null ? 0 : baseAmount;
        AssessCommission exist = commissionMapper.selectOne(new LambdaQueryWrapper<AssessCommission>()
                .eq(AssessCommission::getPeriodId, periodId)
                .eq(AssessCommission::getUserId, userId)
                , false);
        AssessCommission commission = exist != null ? exist : new AssessCommission();
        commission.setPeriodId(periodId);
        commission.setUserId(userId);
        commission.setBaseAmount(amount);
        commission.setPerfFactor(factor);
        commission.setCommission(amount * factor);
        if (exist == null) {
            commission.setStatus("DRAFT");
            commissionMapper.insert(commission);
        } else {
            commissionMapper.updateById(commission);
        }
        return commission;
    }

    /** 取用户在该周期的最终得分（各维度行 finalScore 一致，任取其一）。 */
    private double userFinalScore(Long periodId, Long userId) {
        List<AssessScore> scores = scoreMapper.selectList(new LambdaQueryWrapper<AssessScore>()
                .eq(AssessScore::getPeriodId, periodId)
                .eq(AssessScore::getUserId, userId));
        for (AssessScore s : scores) {
            if (s.getFinalScore() != null) {
                return s.getFinalScore();
            }
        }
        return 0;
    }

    /** 解析启用规则的 tiers 配置：命中最高 min 档取对应 factor，无配置/未命中则 1。 */
    private double perfFactor(double finalScore) {
        List<AssessRule> rules = ruleMapper.selectList(new LambdaQueryWrapper<AssessRule>()
                .eq(AssessRule::getEnabled, 1)
                .isNotNull(AssessRule::getConfigJson));
        double best = 1;
        double bestMin = Double.MIN_VALUE;
        for (AssessRule rule : rules) {
            JsonNode tiers;
            try {
                tiers = objectMapper.readTree(rule.getConfigJson()).path("tiers");
            } catch (Exception e) {
                continue;
            }
            if (!tiers.isArray()) {
                continue;
            }
            for (JsonNode tier : tiers) {
                double min = tier.path("min").asDouble(Double.NEGATIVE_INFINITY);
                double factor = tier.path("factor").asDouble(1);
                if (finalScore >= min && min >= bestMin) {
                    bestMin = min;
                    best = factor;
                }
            }
        }
        return best;
    }

    public PageResult<AssessCommission> commissionPage(Long periodId, int page, int size) {
        LambdaQueryWrapper<AssessCommission> wrapper = new LambdaQueryWrapper<AssessCommission>()
                .eq(periodId != null, AssessCommission::getPeriodId, periodId)
                .orderByDesc(AssessCommission::getId);
        Page<AssessCommission> result = new Page<>(page, size);
        commissionMapper.selectPage(result, wrapper);
        return PageResult.of(result.getRecords(), result.getTotal());
    }

    // ==================== 工具 ====================

    private static String str(Object o) {
        return o == null ? "" : String.valueOf(o);
    }

    private static Number num(Object o) {
        if (o == null) {
            return 0;
        }
        if (o instanceof Number n) {
            return n;
        }
        return Double.parseDouble(o.toString());
    }

    private static int intVal(Object o, int def) {
        return o == null ? def : (int) num(o).doubleValue();
    }

    private static java.time.LocalDate parseDate(Object o) {
        if (o == null) {
            return null;
        }
        return java.time.LocalDate.parse(str(o));
    }
}
