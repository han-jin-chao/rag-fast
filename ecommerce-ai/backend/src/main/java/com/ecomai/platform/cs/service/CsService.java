package com.ecomai.platform.cs.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.ecomai.platform.chat.entity.ChatConversation;
import com.ecomai.platform.chat.mapper.ChatConversationMapper;
import com.ecomai.platform.common.BusinessException;
import com.ecomai.platform.common.PageResult;
import com.ecomai.platform.cs.entity.CsHandoff;
import com.ecomai.platform.cs.entity.CsQcRecord;
import com.ecomai.platform.cs.entity.CsQcRule;
import com.ecomai.platform.cs.entity.CsSatisfaction;
import com.ecomai.platform.cs.entity.CsTag;
import com.ecomai.platform.cs.mapper.CsHandoffMapper;
import com.ecomai.platform.cs.mapper.CsQcRecordMapper;
import com.ecomai.platform.cs.mapper.CsQcRuleMapper;
import com.ecomai.platform.cs.mapper.CsSatisfactionMapper;
import com.ecomai.platform.cs.mapper.CsTagMapper;
import com.ecomai.platform.security.LoginUser;
import com.ecomai.platform.security.SecurityUtils;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** AI 客服增强服务：人工接管、满意度、标签、质检、概览统计。 */
@Service
@RequiredArgsConstructor
public class CsService extends ServiceImpl<CsHandoffMapper, CsHandoff> {

    private final CsSatisfactionMapper satisfactionMapper;
    private final CsTagMapper tagMapper;
    private final CsQcRuleMapper qcRuleMapper;
    private final CsQcRecordMapper qcRecordMapper;
    private final ChatConversationMapper chatConversationMapper;

    // ==================== 人工接管 ====================

    /** 发起转人工：校验会话归属（非管理员仅能转自己的会话），建 QUEUED 工单。 */
    public CsHandoff request(Map<String, Object> req) {
        Long conversationId = toLong(req.get("conversationId"));
        if (conversationId == null) {
            throw new BusinessException("conversationId 不能为空");
        }
        LoginUser user = SecurityUtils.current();
        ChatConversation conv = chatConversationMapper.selectById(conversationId);
        if (conv == null) {
            throw new BusinessException("会话不存在");
        }
        Long userId;
        if (user.isAdmin()) {
            userId = toLong(req.get("userId"));
            if (userId == null) {
                userId = conv.getUserId() != null ? conv.getUserId() : user.id();
            }
        } else {
            if (!user.id().equals(conv.getUserId())) {
                throw new BusinessException(403, "只能转接自己的会话");
            }
            userId = user.id();
        }
        String reason = str(req.get("reason"));
        CsHandoff handoff = new CsHandoff();
        handoff.setConversationId(conversationId);
        handoff.setUserId(userId);
        handoff.setReason(reason);
        handoff.setStatus("QUEUED");
        handoff.setQueueLevel("URGENT".equalsIgnoreCase(reason.trim()) ? 0 : 1);
        save(handoff);
        return handoff;
    }

    /** 待接入队列：按 queue_level、create_time 升序。 */
    public List<CsHandoff> queue() {
        return list(new LambdaQueryWrapper<CsHandoff>()
                .eq(CsHandoff::getStatus, "QUEUED")
                .orderByAsc(CsHandoff::getQueueLevel)
                .orderByAsc(CsHandoff::getCreateTime));
    }

    public CsHandoff accept(Long id) {
        CsHandoff handoff = handoffDetail(id);
        LoginUser user = SecurityUtils.current();
        handoff.setAgentId(user.id());
        handoff.setAgentName(user.username());
        handoff.setStatus("ACCEPTED");
        handoff.setAcceptTime(LocalDateTime.now());
        updateById(handoff);
        return handoff;
    }

    public CsHandoff finish(Long id) {
        CsHandoff handoff = handoffDetail(id);
        handoff.setStatus("FINISHED");
        handoff.setEndTime(LocalDateTime.now());
        updateById(handoff);
        return handoff;
    }

    public CsHandoff abandon(Long id) {
        CsHandoff handoff = handoffDetail(id);
        handoff.setStatus("ABANDONED");
        handoff.setEndTime(LocalDateTime.now());
        updateById(handoff);
        return handoff;
    }

    public PageResult<CsHandoff> handoffPage(String status, Long conversationId, Long userId, int page, int size) {
        LambdaQueryWrapper<CsHandoff> wrapper = new LambdaQueryWrapper<CsHandoff>()
                .eq(status != null && !status.isBlank(), CsHandoff::getStatus, status)
                .eq(conversationId != null, CsHandoff::getConversationId, conversationId)
                .eq(userId != null, CsHandoff::getUserId, userId)
                .orderByDesc(CsHandoff::getId);
        Page<CsHandoff> result = page(new Page<>(page, size), wrapper);
        return PageResult.of(result.getRecords(), result.getTotal());
    }

    private CsHandoff handoffDetail(Long id) {
        CsHandoff handoff = getById(id);
        if (handoff == null) {
            throw new BusinessException("转人工工单不存在");
        }
        return handoff;
    }

    // ==================== 满意度 ====================

    /** 提交满意度：score 限 1-5，同会话重复提交则更新。 */
    public CsSatisfaction submitSatisfaction(Map<String, Object> req) {
        Long conversationId = toLong(req.get("conversationId"));
        Integer score = toInt(req.get("score"));
        if (conversationId == null) {
            throw new BusinessException("conversationId 不能为空");
        }
        if (score == null || score < 1 || score > 5) {
            throw new BusinessException("评分必须为 1-5");
        }
        LoginUser user = SecurityUtils.currentOrNull();
        Long userId = toLong(req.get("userId"));
        if (userId == null && user != null) {
            userId = user.id();
        }
        CsSatisfaction exist = satisfactionMapper.selectOne(new LambdaQueryWrapper<CsSatisfaction>()
                .eq(CsSatisfaction::getConversationId, conversationId)
                , false);
        CsSatisfaction sat = exist != null ? exist : new CsSatisfaction();
        sat.setConversationId(conversationId);
        sat.setUserId(userId);
        sat.setScore(score);
        if (req.containsKey("tag")) {
            sat.setTag(str(req.get("tag")));
        }
        if (req.containsKey("comment")) {
            sat.setComment(str(req.get("comment")));
        }
        if (exist == null) {
            satisfactionMapper.insert(sat);
        } else {
            satisfactionMapper.updateById(sat);
        }
        return sat;
    }

    public List<CsSatisfaction> satisfactionList(Long conversationId) {
        return satisfactionMapper.selectList(new LambdaQueryWrapper<CsSatisfaction>()
                .eq(conversationId != null, CsSatisfaction::getConversationId, conversationId)
                .orderByDesc(CsSatisfaction::getId));
    }

    // ==================== 标签 ====================

    public List<CsTag> tags(Long conversationId) {
        return tagMapper.selectList(new LambdaQueryWrapper<CsTag>()
                .eq(conversationId != null, CsTag::getConversationId, conversationId)
                .orderByAsc(CsTag::getId));
    }

    /** 新增标签：同会话同名去重，已存在则直接返回。 */
    public CsTag addTag(Long conversationId, String tagName) {
        if (conversationId == null) {
            throw new BusinessException("conversationId 不能为空");
        }
        String name = tagName == null ? "" : tagName.trim();
        if (name.isEmpty()) {
            throw new BusinessException("标签名不能为空");
        }
        CsTag exist = tagMapper.selectOne(new LambdaQueryWrapper<CsTag>()
                .eq(CsTag::getConversationId, conversationId)
                .eq(CsTag::getTagName, name)
                , false);
        if (exist != null) {
            return exist;
        }
        CsTag tag = new CsTag();
        tag.setConversationId(conversationId);
        tag.setTagName(name);
        LoginUser user = SecurityUtils.currentOrNull();
        tag.setCreatedBy(user == null ? null : user.id());
        tagMapper.insert(tag);
        return tag;
    }

    public void removeTag(Long id) {
        if (tagMapper.selectById(id) == null) {
            throw new BusinessException("标签不存在");
        }
        tagMapper.deleteById(id);
    }

    // ==================== 质检规则 ====================

    public List<CsQcRule> qcRules(Integer enabled) {
        return qcRuleMapper.selectList(new LambdaQueryWrapper<CsQcRule>()
                .eq(enabled != null, CsQcRule::getEnabled, enabled)
                .orderByDesc(CsQcRule::getId));
    }

    public CsQcRule createQcRule(Map<String, Object> req) {
        CsQcRule rule = new CsQcRule();
        rule.setName(str(req.get("name")));
        rule.setRuleType(str(req.getOrDefault("ruleType", "KEYWORD")));
        rule.setKeywords(str(req.get("keywords")));
        Double score = toDouble(req.get("score"));
        rule.setScore(score == null ? 0 : score);
        Integer enabled = toInt(req.get("enabled"));
        rule.setEnabled(enabled == null ? 1 : enabled);
        if (rule.getName().isBlank()) {
            throw new BusinessException("规则名称不能为空");
        }
        qcRuleMapper.insert(rule);
        return rule;
    }

    public CsQcRule updateQcRule(Long id, Map<String, Object> req) {
        CsQcRule rule = qcRuleMapper.selectById(id);
        if (rule == null) {
            throw new BusinessException("质检规则不存在");
        }
        if (req.containsKey("name")) {
            rule.setName(str(req.get("name")));
        }
        if (req.containsKey("ruleType")) {
            rule.setRuleType(str(req.get("ruleType")));
        }
        if (req.containsKey("keywords")) {
            rule.setKeywords(str(req.get("keywords")));
        }
        if (req.containsKey("score")) {
            rule.setScore(toDouble(req.get("score")));
        }
        if (req.containsKey("enabled")) {
            rule.setEnabled(toInt(req.get("enabled")));
        }
        qcRuleMapper.updateById(rule);
        return rule;
    }

    @Transactional
    public void deleteQcRule(Long id) {
        if (qcRuleMapper.selectById(id) == null) {
            throw new BusinessException("质检规则不存在");
        }
        qcRuleMapper.deleteById(id);
    }

    // ==================== 质检 ====================

    /** 扫描消息：遍历启用规则，keywords 逗号分隔做包含匹配（忽略大小写），命中写记录。 */
    @Transactional
    public List<CsQcRecord> scanMessage(Map<String, Object> req) {
        Long conversationId = toLong(req.get("conversationId"));
        Long messageId = toLong(req.get("messageId"));
        if (conversationId == null || messageId == null) {
            throw new BusinessException("conversationId 与 messageId 不能为空");
        }
        String content = str(req.get("content"));
        String lower = content.toLowerCase();
        List<CsQcRule> rules = qcRuleMapper.selectList(new LambdaQueryWrapper<CsQcRule>()
                .eq(CsQcRule::getEnabled, 1));
        List<CsQcRecord> created = new ArrayList<>();
        for (CsQcRule rule : rules) {
            if (!hit(rule.getKeywords(), lower)) {
                continue;
            }
            CsQcRecord record = new CsQcRecord();
            record.setConversationId(conversationId);
            record.setMessageId(messageId);
            record.setRuleId(rule.getId());
            record.setRuleName(rule.getName());
            record.setHitContent(content.length() > 120 ? content.substring(0, 120) : content);
            record.setDeductScore(rule.getScore() == null ? 0 : rule.getScore());
            record.setStatus("PENDING");
            qcRecordMapper.insert(record);
            created.add(record);
        }
        return created;
    }

    private boolean hit(String keywords, String lowerContent) {
        if (keywords == null || keywords.isBlank()) {
            return false;
        }
        for (String kw : keywords.split(",")) {
            String k = kw.trim();
            if (!k.isEmpty() && lowerContent.contains(k.toLowerCase())) {
                return true;
            }
        }
        return false;
    }

    /** 某会话质检扣分合计与明细。 */
    public Map<String, Object> scored(Long conversationId) {
        if (conversationId == null) {
            throw new BusinessException("conversationId 不能为空");
        }
        List<CsQcRecord> records = qcRecordMapper.selectList(new LambdaQueryWrapper<CsQcRecord>()
                .eq(CsQcRecord::getConversationId, conversationId)
                .orderByDesc(CsQcRecord::getId));
        double total = records.stream()
                .mapToDouble(r -> r.getDeductScore() == null ? 0 : r.getDeductScore())
                .sum();
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("conversationId", conversationId);
        result.put("totalDeduct", Math.round(total * 100.0) / 100.0);
        result.put("count", records.size());
        result.put("records", records);
        return result;
    }

    public List<CsQcRecord> qcRecords(Long conversationId, String status) {
        return qcRecordMapper.selectList(new LambdaQueryWrapper<CsQcRecord>()
                .eq(conversationId != null, CsQcRecord::getConversationId, conversationId)
                .eq(status != null && !status.isBlank(), CsQcRecord::getStatus, status)
                .orderByDesc(CsQcRecord::getId));
    }

    public CsQcRecord reviewQcRecord(Long id, Map<String, Object> req) {
        CsQcRecord record = qcRecordMapper.selectById(id);
        if (record == null) {
            throw new BusinessException("质检记录不存在");
        }
        String status = str(req.get("status"));
        if (!"CONFIRMED".equals(status) && !"IGNORED".equals(status)) {
            throw new BusinessException("复核状态必须为 CONFIRMED 或 IGNORED");
        }
        LoginUser user = SecurityUtils.currentOrNull();
        record.setStatus(status);
        record.setReviewedBy(user == null ? null : user.id());
        qcRecordMapper.updateById(record);
        return record;
    }

    // ==================== 概览 ====================

    /** 概览统计：会话数、转人工数、待接入数、平均满意度、质检命中数。 */
    public Map<String, Object> overview() {
        long conversationCount = chatConversationMapper.selectCount(null);
        long handoffCount = count();
        long pendingCount = count(new LambdaQueryWrapper<CsHandoff>().eq(CsHandoff::getStatus, "QUEUED"));
        long qcHitCount = qcRecordMapper.selectCount(null);
        List<CsSatisfaction> sats = satisfactionMapper.selectList(null);
        double avg = sats.stream()
                .mapToInt(s -> s.getScore() == null ? 0 : s.getScore())
                .average()
                .orElse(0);
        Map<String, Object> result = new HashMap<>();
        result.put("conversationCount", conversationCount);
        result.put("handoffCount", handoffCount);
        result.put("pendingCount", pendingCount);
        result.put("avgSatisfaction", Math.round(avg * 100.0) / 100.0);
        result.put("qcHitCount", qcHitCount);
        return result;
    }

    // ==================== 工具 ====================

    private static String str(Object o) {
        return o == null ? "" : String.valueOf(o);
    }

    private static Long toLong(Object o) {
        if (o == null) {
            return null;
        }
        if (o instanceof Number n) {
            return n.longValue();
        }
        String s = o.toString().trim();
        return s.isEmpty() ? null : Long.parseLong(s);
    }

    private static Integer toInt(Object o) {
        if (o == null) {
            return null;
        }
        if (o instanceof Number n) {
            return n.intValue();
        }
        String s = o.toString().trim();
        return s.isEmpty() ? null : (int) Double.parseDouble(s);
    }

    private static Double toDouble(Object o) {
        if (o == null) {
            return null;
        }
        if (o instanceof Number n) {
            return n.doubleValue();
        }
        String s = o.toString().trim();
        return s.isEmpty() ? null : Double.parseDouble(s);
    }
}