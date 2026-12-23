package com.ecomai.platform.cs.controller;

import com.ecomai.platform.aop.OperationLog;
import com.ecomai.platform.common.PageResult;
import com.ecomai.platform.common.Result;
import com.ecomai.platform.cs.entity.CsHandoff;
import com.ecomai.platform.cs.entity.CsQcRecord;
import com.ecomai.platform.cs.entity.CsQcRule;
import com.ecomai.platform.cs.entity.CsSatisfaction;
import com.ecomai.platform.cs.entity.CsTag;
import com.ecomai.platform.cs.service.CsService;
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

import java.util.List;
import java.util.Map;

/** AI 客服增强：人工接管、满意度、标签、质检、概览（管理类接口仅管理员）。 */
@RestController
@RequestMapping("/api/cs")
@RequiredArgsConstructor
public class CsController {

    private final CsService csService;

    // ==================== 人工接管 ====================

    @OperationLog(value = "发起转人工", module = "AI客服")
    @PostMapping("/handoff")
    public Result<CsHandoff> request(@RequestBody Map<String, Object> req) {
        return Result.ok(csService.request(req));
    }

    @OperationLog(value = "待接入队列", module = "AI客服")
    @GetMapping("/handoff/queue")
    public Result<List<CsHandoff>> queue() {
        SecurityUtils.requireAdmin();
        return Result.ok(csService.queue());
    }

    @OperationLog(value = "接入工单", module = "AI客服")
    @PostMapping("/handoff/{id}/accept")
    public Result<CsHandoff> accept(@PathVariable Long id) {
        SecurityUtils.requireAdmin();
        return Result.ok(csService.accept(id));
    }

    @OperationLog(value = "完成工单", module = "AI客服")
    @PostMapping("/handoff/{id}/finish")
    public Result<CsHandoff> finish(@PathVariable Long id) {
        SecurityUtils.requireAdmin();
        return Result.ok(csService.finish(id));
    }

    @OperationLog(value = "放弃工单", module = "AI客服")
    @PostMapping("/handoff/{id}/abandon")
    public Result<CsHandoff> abandon(@PathVariable Long id) {
        SecurityUtils.requireAdmin();
        return Result.ok(csService.abandon(id));
    }

    @OperationLog(value = "转人工工单列表", module = "AI客服")
    @GetMapping("/handoff")
    public Result<PageResult<CsHandoff>> handoffs(@RequestParam(required = false) String status,
                                                  @RequestParam(required = false) Long conversationId,
                                                  @RequestParam(required = false) Long userId,
                                                  @RequestParam(defaultValue = "1") int page,
                                                  @RequestParam(defaultValue = "10") int size) {
        return Result.ok(csService.handoffPage(status, conversationId, userId, page, size));
    }

    // ==================== 满意度 ====================

    @OperationLog(value = "提交满意度", module = "AI客服")
    @PostMapping("/satisfaction")
    public Result<CsSatisfaction> submitSatisfaction(@RequestBody Map<String, Object> req) {
        return Result.ok(csService.submitSatisfaction(req));
    }

    @OperationLog(value = "满意度列表", module = "AI客服")
    @GetMapping("/satisfaction")
    public Result<List<CsSatisfaction>> satisfactions(@RequestParam(required = false) Long conversationId) {
        return Result.ok(csService.satisfactionList(conversationId));
    }

    // ==================== 标签 ====================

    @OperationLog(value = "标签列表", module = "AI客服")
    @GetMapping("/tags")
    public Result<List<CsTag>> tags(@RequestParam(required = false) Long conversationId) {
        return Result.ok(csService.tags(conversationId));
    }

    @OperationLog(value = "新增标签", module = "AI客服")
    @PostMapping("/tags")
    public Result<CsTag> addTag(@RequestBody Map<String, Object> req) {
        return Result.ok(csService.addTag(toLong(req.get("conversationId")), toStr(req.get("tagName"))));
    }

    @OperationLog(value = "删除标签", module = "AI客服")
    @DeleteMapping("/tags/{id}")
    public Result<Boolean> removeTag(@PathVariable Long id) {
        csService.removeTag(id);
        return Result.ok(true);
    }

    // ==================== 质检规则 ====================

    @OperationLog(value = "质检规则列表", module = "AI客服")
    @GetMapping("/qc-rules")
    public Result<List<CsQcRule>> qcRules(@RequestParam(required = false) Integer enabled) {
        return Result.ok(csService.qcRules(enabled));
    }

    @OperationLog(value = "新增质检规则", module = "AI客服")
    @PostMapping("/qc-rules")
    public Result<CsQcRule> createQcRule(@RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        return Result.ok(csService.createQcRule(req));
    }

    @OperationLog(value = "更新质检规则", module = "AI客服")
    @PutMapping("/qc-rules/{id}")
    public Result<CsQcRule> updateQcRule(@PathVariable Long id, @RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        return Result.ok(csService.updateQcRule(id, req));
    }

    @OperationLog(value = "删除质检规则", module = "AI客服")
    @DeleteMapping("/qc-rules/{id}")
    public Result<Boolean> deleteQcRule(@PathVariable Long id) {
        SecurityUtils.requireAdmin();
        csService.deleteQcRule(id);
        return Result.ok(true);
    }

    // ==================== 质检 ====================

    @OperationLog(value = "消息质检扫描", module = "AI客服")
    @PostMapping("/qc/scan")
    public Result<List<CsQcRecord>> scan(@RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        return Result.ok(csService.scanMessage(req));
    }

    @OperationLog(value = "质检记录/扣分合计", module = "AI客服")
    @GetMapping("/qc/records")
    public Result<Object> qcRecords(@RequestParam(required = false) Long conversationId,
                                    @RequestParam(required = false) String status) {
        if (conversationId != null) {
            return Result.ok(csService.scored(conversationId));
        }
        return Result.ok(csService.qcRecords(null, status));
    }

    @OperationLog(value = "质检记录复核", module = "AI客服")
    @PostMapping("/qc/records/{id}/review")
    public Result<CsQcRecord> reviewQcRecord(@PathVariable Long id, @RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        return Result.ok(csService.reviewQcRecord(id, req));
    }

    // ==================== 概览 ====================

    @OperationLog(value = "客服概览", module = "AI客服")
    @GetMapping("/overview")
    public Result<Map<String, Object>> overview() {
        SecurityUtils.requireAdmin();
        return Result.ok(csService.overview());
    }

    // ==================== 工具 ====================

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

    private static String toStr(Object o) {
        return o == null ? "" : String.valueOf(o);
    }
}