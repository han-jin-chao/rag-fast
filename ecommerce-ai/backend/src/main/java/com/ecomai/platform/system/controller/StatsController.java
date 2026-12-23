package com.ecomai.platform.system.controller;

import com.ecomai.platform.aop.OperationLog;
import com.ecomai.platform.common.Result;
import com.ecomai.platform.system.service.StatsService;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

/** 平台统计。 */
@RestController
@RequestMapping("/api/stats")
@RequiredArgsConstructor
public class StatsController {

    private final StatsService statsService;

    @OperationLog(value = "平台统计", module = "统计")
    @GetMapping
    public Result<Map<String, Object>> stats() {
        return Result.ok(statsService.stats());
    }
}
