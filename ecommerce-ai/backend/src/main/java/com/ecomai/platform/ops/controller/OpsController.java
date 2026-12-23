package com.ecomai.platform.ops.controller;

import com.ecomai.platform.aop.OperationLog;
import com.ecomai.platform.common.Result;
import com.ecomai.platform.ops.service.OpsService;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

/** 运维观测：AI 健康、入库进度、聚合概览。 */
@RestController
@RequestMapping("/api/ops")
@RequiredArgsConstructor
public class OpsController {

    private final OpsService opsService;

    @OperationLog(value = "AI健康检查", module = "运维")
    @GetMapping("/health")
    public Result<Map<String, Object>> health() {
        return Result.ok(opsService.health());
    }

    @OperationLog(value = "入库进度", module = "运维")
    @GetMapping("/ingest/progress")
    public Result<Map<String, Object>> ingestProgress() {
        return Result.ok(opsService.ingestProgress());
    }

    @OperationLog(value = "运维概览", module = "运维")
    @GetMapping("/overview")
    public Result<Map<String, Object>> overview() {
        return Result.ok(opsService.overview());
    }
}
