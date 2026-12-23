package com.ecomai.platform.eval.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.ecomai.platform.common.BusinessException;
import com.ecomai.platform.dto.Requests;
import com.ecomai.platform.eval.entity.EvalPlan;
import com.ecomai.platform.eval.mapper.EvalPlanMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.util.List;

/** 评测方案服务。 */
@Service
@RequiredArgsConstructor
public class EvalPlanService extends ServiceImpl<EvalPlanMapper, EvalPlan> {

    public List<EvalPlan> list() {
        return list(new LambdaQueryWrapper<EvalPlan>()
                .eq(EvalPlan::getEnabled, 1)
                .orderByDesc(EvalPlan::getId));
    }

    public EvalPlan detail(Long id) {
        EvalPlan plan = getById(id);
        if (plan == null) {
            throw new BusinessException("评测方案不存在");
        }
        return plan;
    }

    public EvalPlan save(Requests.EvalPlanSave req) {
        EvalPlan plan = req.getId() == null ? new EvalPlan() : detail(req.getId());
        plan.setName(req.getName());
        plan.setMode(req.getMode() == null || req.getMode().isBlank() ? "fast" : req.getMode());
        plan.setTopK(req.getTopK() == null ? 5 : req.getTopK());
        plan.setEnabled(req.getEnabled() == null ? 1 : (Boolean.TRUE.equals(req.getEnabled()) ? 1 : 0));
        if (req.getId() == null) {
            save(plan);
        } else {
            updateById(plan);
        }
        return plan;
    }

    public void delete(Long id) {
        if (getById(id) == null) {
            throw new BusinessException("评测方案不存在");
        }
        removeById(id);
    }
}
