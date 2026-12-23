package com.ecomai.platform.config.controller;

import com.ecomai.platform.aop.OperationLog;
import com.ecomai.platform.common.Result;
import com.ecomai.platform.config.service.RuntimeConfigService;
import lombok.RequiredArgsConstructor;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

/** 运行时配置（仅管理员）。 */
@RestController
@RequestMapping("/api/admin/config")
@RequiredArgsConstructor
@PreAuthorize("hasRole('ADMIN')")
public class ConfigController {

    private final RuntimeConfigService runtimeConfigService;

    @OperationLog(value = "查询运行时配置", module = "系统配置")
    @GetMapping
    public Result<Map<String, Object>> list() {
        return Result.ok(runtimeConfigService.mapView());
    }

    @OperationLog(value = "更新运行时配置", module = "系统配置")
    @PutMapping
    public Result<Map<String, Object>> update(@RequestBody Map<String, Object> body) {
        return Result.ok(runtimeConfigService.update(body));
    }

    @OperationLog(value = "重置运行时配置", module = "系统配置")
    @DeleteMapping
    public Result<Boolean> reset() {
        runtimeConfigService.reset();
        return Result.ok(true);
    }
}
