package com.ecomai.platform.dw.controller;

import com.ecomai.platform.aop.OperationLog;
import com.ecomai.platform.common.PageResult;
import com.ecomai.platform.common.Result;
import com.ecomai.platform.dw.entity.DwDaily;
import com.ecomai.platform.dw.entity.DwEvent;
import com.ecomai.platform.dw.entity.DwExport;
import com.ecomai.platform.dw.entity.DwMetric;
import com.ecomai.platform.dw.entity.DwReport;
import com.ecomai.platform.dw.service.DwDataService;
import com.ecomai.platform.security.SecurityUtils;
import lombok.RequiredArgsConstructor;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.time.LocalDate;
import java.util.Map;

/** 数据中台：指标、埋点事件、聚合、报表、导出、概览（写操作仅管理员，track 除外）。 */
@RestController
@RequestMapping("/api/dw")
@RequiredArgsConstructor
public class DwController {

    private final DwDataService dwDataService;

    // ==================== 指标 ====================

    @OperationLog(value = "指标列表", module = "数据中台")
    @GetMapping("/metrics")
    public Result<PageResult<DwMetric>> metrics(@RequestParam(required = false) String keyword,
                                                @RequestParam(required = false) String category,
                                                @RequestParam(defaultValue = "1") int page,
                                                @RequestParam(defaultValue = "10") int size) {
        return Result.ok(dwDataService.metricPage(keyword, category, page, size));
    }

    @OperationLog(value = "新增指标", module = "数据中台")
    @PostMapping("/metrics")
    public Result<DwMetric> createMetric(@RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        return Result.ok(dwDataService.createMetric(req));
    }

    @OperationLog(value = "更新指标", module = "数据中台")
    @PutMapping("/metrics/{id}")
    public Result<DwMetric> updateMetric(@PathVariable Long id, @RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        return Result.ok(dwDataService.updateMetric(id, req));
    }

    @OperationLog(value = "删除指标", module = "数据中台")
    @DeleteMapping("/metrics/{id}")
    public Result<Boolean> deleteMetric(@PathVariable Long id) {
        SecurityUtils.requireAdmin();
        dwDataService.deleteMetric(id);
        return Result.ok(true);
    }

    // ==================== 事件 ====================

    @OperationLog(value = "上报事件", module = "数据中台")
    @PostMapping("/events/track")
    public Result<Map<String, Object>> track(@RequestBody Map<String, Object> req) {
        return Result.ok(dwDataService.track(req));
    }

    @OperationLog(value = "事件列表", module = "数据中台")
    @GetMapping("/events")
    public Result<PageResult<DwEvent>> events(@RequestParam(required = false) String eventName,
                                              @RequestParam(required = false) String channel,
                                              @RequestParam(required = false)
                                              @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate statDate,
                                              @RequestParam(defaultValue = "1") int page,
                                              @RequestParam(defaultValue = "10") int size) {
        return Result.ok(dwDataService.eventPage(eventName, channel, statDate, page, size));
    }

    // ==================== 聚合 ====================

    @OperationLog(value = "重算聚合", module = "数据中台")
    @PostMapping("/aggregate")
    public Result<Map<String, Object>> aggregate(@RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        return Result.ok(dwDataService.aggregate(req));
    }

    @OperationLog(value = "日报列表", module = "数据中台")
    @GetMapping("/daily")
    public Result<PageResult<DwDaily>> daily(@RequestParam(required = false) String metricCode,
                                             @RequestParam(required = false)
                                             @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate statDate,
                                             @RequestParam(required = false) String dimension,
                                             @RequestParam(defaultValue = "1") int page,
                                             @RequestParam(defaultValue = "10") int size) {
        return Result.ok(dwDataService.dailyPage(metricCode, statDate, dimension, page, size));
    }

    // ==================== 报表 ====================

    @OperationLog(value = "报表列表", module = "数据中台")
    @GetMapping("/reports")
    public Result<PageResult<DwReport>> reports(@RequestParam(required = false) String keyword,
                                                @RequestParam(required = false) String reportType,
                                                @RequestParam(defaultValue = "1") int page,
                                                @RequestParam(defaultValue = "10") int size) {
        return Result.ok(dwDataService.reportPage(keyword, reportType, page, size));
    }

    @OperationLog(value = "新增报表", module = "数据中台")
    @PostMapping("/reports")
    public Result<DwReport> createReport(@RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        return Result.ok(dwDataService.createReport(req));
    }

    @OperationLog(value = "更新报表", module = "数据中台")
    @PutMapping("/reports/{id}")
    public Result<DwReport> updateReport(@PathVariable Long id, @RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        return Result.ok(dwDataService.updateReport(id, req));
    }

    @OperationLog(value = "删除报表", module = "数据中台")
    @DeleteMapping("/reports/{id}")
    public Result<Boolean> deleteReport(@PathVariable Long id) {
        SecurityUtils.requireAdmin();
        dwDataService.deleteReport(id);
        return Result.ok(true);
    }

    @OperationLog(value = "构建报表", module = "数据中台")
    @PostMapping("/reports/build")
    public Result<Map<String, Object>> buildReport(@RequestBody Map<String, Object> req) {
        return Result.ok(dwDataService.buildReport(req));
    }

    // ==================== 导出 ====================

    @OperationLog(value = "导出列表", module = "数据中台")
    @GetMapping("/exports")
    public Result<PageResult<DwExport>> exports(@RequestParam(required = false) Long reportId,
                                                @RequestParam(defaultValue = "1") int page,
                                                @RequestParam(defaultValue = "10") int size) {
        return Result.ok(dwDataService.exportPage(reportId, page, size));
    }

    @OperationLog(value = "导出报表", module = "数据中台")
    @PostMapping("/exports")
    public Result<DwExport> export(@RequestBody Map<String, Object> req) {
        SecurityUtils.requireAdmin();
        return Result.ok(dwDataService.export(req));
    }

    // ==================== 概览 ====================

    @OperationLog(value = "数据中台概览", module = "数据中台")
    @GetMapping("/overview")
    public Result<Map<String, Object>> overview() {
        return Result.ok(dwDataService.overview());
    }
}