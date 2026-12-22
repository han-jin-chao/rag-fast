package com.meterkb.platform.saas;

import com.meterkb.platform.aop.OperationLog;
import com.meterkb.platform.common.Result;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.*;

import java.util.List;
import java.util.Map;

/**
 * SaaS 集成中心接口：渠道接入、连通性验证、消息推送与审计。
 */
@RestController
@RequestMapping("/api/saas")
@RequiredArgsConstructor
public class SaasController {

    private final SaasIntegrationService service;

    /** 保存请求：密钥留空表示不修改 */
    public record SaveRequest(
            String name,
            String provider,
            String baseUrl,
            String webhookUrl,
            String appId,
            String appSecret,
            String secret,
            String receiveId,
            Boolean enabled,
            String remark
    ) {
    }

    /** 手动推送请求 */
    public record PushRequest(String scene, String title, String content) {
    }

    /** 渠道元数据，前端动态渲染配置表单与接入指引 */
    @GetMapping("/providers")
    public Result<List<Map<String, Object>>> providers() {
        return Result.ok(service.providers());
    }

    @GetMapping("/overview")
    public Result<Map<String, Object>> overview() {
        return Result.ok(service.overview());
    }

    @GetMapping("/integrations")
    public Result<Map<String, Object>> list() {
        return Result.ok(service.listIntegrations());
    }

    @GetMapping("/integrations/{id}")
    public Result<Map<String, Object>> detail(@PathVariable Long id) {
        return Result.ok(service.get(id));
    }

    @OperationLog("保存 SaaS 集成渠道")
    @PostMapping("/integrations")
    public Result<Map<String, Object>> create(@RequestBody SaveRequest body) {
        return Result.ok(service.save(body, null));
    }

    @OperationLog("更新 SaaS 集成渠道")
    @PutMapping("/integrations/{id}")
    public Result<Map<String, Object>> update(@PathVariable Long id, @RequestBody SaveRequest body) {
        return Result.ok(service.save(body, id));
    }

    @OperationLog("删除 SaaS 集成渠道")
    @DeleteMapping("/integrations/{id}")
    public Result<Void> delete(@PathVariable Long id) {
        service.delete(id);
        return Result.ok();
    }

    @OperationLog("验证 SaaS 渠道连通性")
    @PostMapping("/integrations/{id}/test")
    public Result<Map<String, Object>> test(@PathVariable Long id) {
        return Result.ok(service.test(id));
    }

    @OperationLog("推送 SaaS 消息")
    @PostMapping("/integrations/{id}/push")
    public Result<Map<String, Object>> push(@PathVariable Long id, @RequestBody PushRequest body) {
        String scene = body == null || body.scene() == null ? "MANUAL" : body.scene();
        String title = body == null || body.title() == null ? "设备通讯 · 手动推送" : body.title();
        String content = body == null ? "" : body.content();
        return Result.ok(service.push(id, scene, title, content));
    }

    /** 按设备测试运行批次生成报告并推送到全部已启用渠道 */
    @OperationLog("推送设备测试报告")
    @PostMapping("/device-report/{runId}")
    public Result<Map<String, Object>> pushDeviceReport(@PathVariable Long runId) {
        return Result.ok(service.pushDeviceReport(runId));
    }

    @GetMapping("/integrations/{id}/logs")
    public Result<List<Map<String, Object>>> logs(@PathVariable Long id,
                                                  @RequestParam(defaultValue = "50") int limit) {
        return Result.ok(service.logs(id, limit));
    }

    @GetMapping("/logs")
    public Result<List<Map<String, Object>>> listLogs(
            @RequestParam(required = false) Long integrationId,
            @RequestParam(defaultValue = "50") int limit) {
        return Result.ok(service.logs(integrationId, limit));
    }
}
