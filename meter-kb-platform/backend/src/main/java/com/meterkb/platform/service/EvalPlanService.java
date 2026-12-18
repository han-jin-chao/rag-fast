package com.meterkb.platform.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.meterkb.platform.common.BusinessException;
import com.meterkb.platform.dto.Requests;
import com.meterkb.platform.entity.EvalPlan;
import com.meterkb.platform.mapper.EvalPlanMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.util.List;
import java.util.Map;

/**
 * 评测方案管理：把一组评测参数沉淀为可复用方案。
 */
@Service
@RequiredArgsConstructor
public class EvalPlanService {

    private final EvalPlanMapper planMapper;
    private final ObjectMapper objectMapper;

    /** 方案列表（按更新时间倒序） */
    public List<Map<String, Object>> list() {
        return planMapper.selectList(new LambdaQueryWrapper<EvalPlan>()
                        .orderByDesc(EvalPlan::getUpdateTime))
                .stream().map(this::toVo).toList();
    }

    public Map<String, Object> detail(Long id) {
        return toVo(planNotNull(id));
    }

    /** 新建 / 更新方案 */
    public Map<String, Object> save(Requests.EvalPlanSave req, Long userId) {
        EvalPlan plan = req.id == null ? new EvalPlan() : planNotNull(req.id);
        plan.setName(req.name);
        plan.setMode(req.mode == null ? "deep" : req.mode);
        plan.setK(req.k == null ? 5 : req.k);
        plan.setGroupName(emptyToNull(req.groupName));
        plan.setPassThreshold(req.passThreshold);
        plan.setWeightsJson(emptyToNull(req.weightsJson));
        plan.setCaseIdsJson(writeIds(req.caseIds));
        if (req.id == null) {
            plan.setCreatedBy(userId);
            planMapper.insert(plan);
        } else {
            planMapper.updateById(plan);
        }
        return toVo(plan);
    }

    public void delete(Long id) {
        planMapper.deleteById(planNotNull(id).getId());
    }

    private EvalPlan planNotNull(Long id) {
        EvalPlan plan = id == null ? null : planMapper.selectById(id);
        if (plan == null) {
            throw new BusinessException("评测方案不存在");
        }
        return plan;
    }

    /** caseIds 列表 <-> JSON 字符串 */
    private String writeIds(List<Long> ids) {
        if (ids == null || ids.isEmpty()) {
            return null;
        }
        try {
            return objectMapper.writeValueAsString(ids);
        } catch (JsonProcessingException e) {
            return null;
        }
    }

    private static String emptyToNull(String s) {
        return s == null || s.isBlank() ? null : s.trim();
    }

    private Map<String, Object> toVo(EvalPlan p) {
        // 字段可能为空，不能用 Map.of（不允许 null 值）
        Map<String, Object> vo = new java.util.HashMap<>();
        vo.put("id", p.getId());
        vo.put("name", p.getName() == null ? "" : p.getName());
        vo.put("mode", p.getMode() == null ? "deep" : p.getMode());
        vo.put("k", p.getK() == null ? 5 : p.getK());
        vo.put("groupName", p.getGroupName() == null ? "" : p.getGroupName());
        vo.put("passThreshold", p.getPassThreshold());
        vo.put("weightsJson", p.getWeightsJson() == null ? "" : p.getWeightsJson());
        vo.put("caseIdsJson", p.getCaseIdsJson() == null ? "" : p.getCaseIdsJson());
        vo.put("createTime", p.getCreateTime() == null ? "" : p.getCreateTime().toString());
        return vo;
    }
}
