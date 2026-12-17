package com.meterkb.platform.controller;

import com.meterkb.platform.common.Result;
import com.meterkb.platform.service.AiClient;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

/**
 * 运维监控：全链路健康检查、入库进度、平台总览。登录即可查看（便于值班排障）。
 */
@RestController
@RequestMapping("/api/ops")
@RequiredArgsConstructor
public class OpsController {

    private final AiClient aiClient;

    /** 各中间件 + MCP + AI 服务健康状态与告警 */
    @GetMapping("/health")
    public Result<Map<String, Object>> health() {
        return Result.ok(aiClient.opsHealth());
    }

    /** 文件入库 / 解析 / 索引构建全链路进度 */
    @GetMapping("/ingest/progress")
    public Result<Map<String, Object>> ingestProgress() {
        return Result.ok(aiClient.opsIngestProgress());
    }

    /** 平台总览指标 */
    @GetMapping("/overview")
    public Result<Map<String, Object>> overview() {
        return Result.ok(aiClient.opsOverview());
    }
}
