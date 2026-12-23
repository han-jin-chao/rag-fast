package com.ecomai.platform.system.controller;

import com.ecomai.platform.aop.OperationLog;
import com.ecomai.platform.common.PageResult;
import com.ecomai.platform.common.Result;
import com.ecomai.platform.security.SecurityUtils;
import com.ecomai.platform.system.entity.SysAuditLog;
import com.ecomai.platform.system.service.AuditService;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/** 操作日志：/api/audit 全量（管理员），/api/audit/mine 我的操作日志。 */
@RestController
@RequestMapping("/api/audit")
@RequiredArgsConstructor
public class AuditController {

    private final AuditService auditService;

    @OperationLog(value = "操作日志分页", module = "审计")
    @GetMapping
    public Result<PageResult<SysAuditLog>> page(@RequestParam(defaultValue = "1") int page,
                                          @RequestParam(defaultValue = "10") int size,
                                          @RequestParam(required = false) String module,
                                          @RequestParam(required = false) String keyword) {
        SecurityUtils.requireAdmin();
        return Result.ok(auditService.page(page, size, module, keyword));
    }

    @OperationLog(value = "我的操作日志", module = "审计")
    @GetMapping({"/mine", "/我的操作日志"})
    public Result<PageResult<SysAuditLog>> mine(@RequestParam(defaultValue = "1") int page,
                                          @RequestParam(defaultValue = "10") int size) {
        return Result.ok(auditService.pageMine(page, size));
    }
}
