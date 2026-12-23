package com.ecomai.platform.assess.controller;

import com.ecomai.platform.aop.OperationLog;
import com.ecomai.platform.assess.entity.AssessCommission;
import com.ecomai.platform.assess.entity.AssessPeriod;
import com.ecomai.platform.assess.entity.AssessRule;
import com.ecomai.platform.assess.entity.AssessScore;
import com.ecomai.platform.assess.entity.AssessTarget;
import com.ecomai.platform.assess.service.AssessService;
import com.ecomai.platform.common.PageResult;
import com.ecomai.platform.common.Result;
import com.ecomai.platform.security.LoginUser;
import com.ecomai.platform.security.SecurityUtils;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/** 销售考核：周期、目标、规则、评分、提成、汇总统计（写操作仅管理员）。 */
@RestController
@RequestMapping("/api/assess")
@RequiredArgsConstructor
public class AssessController {

    private final AssessService assessService;

    // ==================== 周期 ====================

    @OperationLog(value = "考核周期列表", module = "销售考核")
    @GetMapping("/periods")
    public Result<PageResult<AssessPeriod>> periods(@RequestParam(required = false) String keyword,
                                                    @RequestParam(defaultValue = "1") int page,
                                                    @RequestParam(defaultValue = "10") int size) {
        return Result.ok(assessService.periodPage(keyword, page, size));
    }

    @OperationLog(value = "新增考核周期", module = "销售考核")
    @PostMapping("/periods")
    public Result<AssessPeriod> createPeriod(@RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        return Result.ok(assessService.createPeriod(req));
    }

    @OperationLog(value = "更新考核周期", module = "销售考核")
    @PutMapping("/periods/{id}")
    public Result<AssessPeriod> updatePeriod(@PathVariable Long id, @RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        return Result.ok(assessService.updatePeriod(id, req));
    }

    @OperationLog(value = "删除考核周期", module = "销售考核")
    @DeleteMapping("/periods/{id}")
    public Result<Boolean> deletePeriod(@PathVariable Long id) {
        SecurityUtils.requireAdmin();
        assessService.deletePeriod(id);
        return Result.ok(true);
    }

    @OperationLog(value = "考核周期详情", module = "销售考核")
    @GetMapping("/periods/{id}")
    public Result<AssessPeriod> periodDetail(@PathVariable Long id) {
        return Result.ok(assessService.periodDetail(id));
    }

    // ==================== 目标 ====================

    @OperationLog(value = "考核目标列表", module = "销售考核")
    @GetMapping("/targets")
    public Result<PageResult<AssessTarget>> targets(@RequestParam(required = false) Long periodId,
                                                    @RequestParam(required = false) Long userId,
                                                    @RequestParam(defaultValue = "1") int page,
                                                    @RequestParam(defaultValue = "10") int size) {
        return Result.ok(assessService.targetPage(periodId, userId, page, size));
    }

    @OperationLog(value = "批量保存考核目标", module = "销售考核")
    @PostMapping("/targets/batch")
    public Result<List<AssessTarget>> batchTargets(@RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        Object items = req.get("items");
        if (!(items instanceof List<?> list)) {
            throw new com.ecomai.platform.common.BusinessException("items 必须为数组");
        }
        List<Map<String, Object>> itemList = list.stream()
                .map(item -> (Map<String, Object>) item)
                .toList();
        return Result.ok(assessService.saveTargets(toLong(req.get("periodId")), itemList));
    }

    @OperationLog(value = "更新考核目标", module = "销售考核")
    @PutMapping("/targets/{id}")
    public Result<AssessTarget> updateTarget(@PathVariable Long id, @RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        return Result.ok(assessService.updateTarget(id, req));
    }

    // ==================== 规则 ====================

    @OperationLog(value = "考核规则列表", module = "销售考核")
    @GetMapping("/rules")
    public Result<List<AssessRule>> rules(@RequestParam(required = false) String metricCode,
                                          @RequestParam(required = false) Integer enabled) {
        return Result.ok(assessService.ruleList(metricCode, enabled));
    }

    @OperationLog(value = "新增考核规则", module = "销售考核")
    @PostMapping("/rules")
    public Result<AssessRule> createRule(@RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        return Result.ok(assessService.createRule(req));
    }

    @OperationLog(value = "更新考核规则", module = "销售考核")
    @PutMapping("/rules/{id}")
    public Result<AssessRule> updateRule(@PathVariable Long id, @RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        return Result.ok(assessService.updateRule(id, req));
    }

    @OperationLog(value = "删除考核规则", module = "销售考核")
    @DeleteMapping("/rules/{id}")
    public Result<Boolean> deleteRule(@PathVariable Long id) {
        SecurityUtils.requireAdmin();
        assessService.deleteRule(id);
        return Result.ok(true);
    }

    // ==================== 评分 ====================

    @OperationLog(value = "考核评分列表", module = "销售考核")
    @GetMapping("/scores")
    public Result<PageResult<AssessScore>> scores(@RequestParam(required = false) Long periodId,
                                                  @RequestParam(required = false) Long userId,
                                                  @RequestParam(defaultValue = "1") int page,
                                                  @RequestParam(defaultValue = "10") int size) {
        return Result.ok(assessService.scorePage(periodId, userId, page, size));
    }

    @OperationLog(value = "提交考核评分", module = "销售考核")
    @PostMapping("/scores")
    public Result<List<AssessScore>> saveScores(@RequestBody Object body) {
        SecurityUtils.requireAdmin();
        List<Map<String, Object>> items = normalize(body);
        LoginUser user = SecurityUtils.currentOrNull();
        return Result.ok(assessService.saveScores(items, user == null ? null : user.id()));
    }

    @OperationLog(value = "考核汇总统计", module = "销售考核")
    @GetMapping("/scores/summary")
    public Result<Map<String, Object>> summary(@RequestParam Long periodId) {
        return Result.ok(assessService.summary(periodId));
    }

    // ==================== 提成 ====================

    @OperationLog(value = "计算销售提成", module = "销售考核")
    @PostMapping("/commission/calc")
    public Result<AssessCommission> calcCommission(@RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        return Result.ok(assessService.calcCommission(
                toLong(req.get("periodId")), toLong(req.get("userId")), toDouble(req.get("baseAmount"))));
    }

    @OperationLog(value = "销售提成列表", module = "销售考核")
    @GetMapping("/commission")
    public Result<PageResult<AssessCommission>> commissions(@RequestParam(required = false) Long periodId,
                                                            @RequestParam(defaultValue = "1") int page,
                                                            @RequestParam(defaultValue = "10") int size) {
        return Result.ok(assessService.commissionPage(periodId, page, size));
    }

    // ==================== 工具 ====================

    /** 评分提交兼容单条对象与对象数组。 */
    private static List<Map<String, Object>> normalize(Object body) {
        List<Map<String, Object>> items = new ArrayList<>();
        if (body instanceof List<?> list) {
            for (Object o : list) {
                if (o instanceof Map<?, ?> m) {
                    items.add((Map<String, Object>) m);
                }
            }
        } else if (body instanceof Map<?, ?> m) {
            items.add((Map<String, Object>) m);
        }
        return items;
    }

    private static Long toLong(Object o) {
        return o == null ? null : Long.parseLong(String.valueOf(o));
    }

    private static Double toDouble(Object o) {
        return o == null ? null : Double.parseDouble(String.valueOf(o));
    }
}
