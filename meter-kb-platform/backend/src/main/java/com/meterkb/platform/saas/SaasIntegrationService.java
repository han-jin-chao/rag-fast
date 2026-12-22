package com.meterkb.platform.saas;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.meterkb.platform.common.BusinessException;
import com.meterkb.platform.device.entity.DeviceChannel;
import com.meterkb.platform.device.entity.DeviceTestPlan;
import com.meterkb.platform.device.entity.DeviceTestRun;
import com.meterkb.platform.device.mapper.DeviceChannelMapper;
import com.meterkb.platform.device.mapper.DeviceTestPlanMapper;
import com.meterkb.platform.device.mapper.DeviceTestRunMapper;
import com.meterkb.platform.saas.entity.SaasIntegration;
import com.meterkb.platform.saas.entity.SaasMessageLog;
import com.meterkb.platform.saas.mapper.SaasIntegrationMapper;
import com.meterkb.platform.saas.mapper.SaasMessageLogMapper;
import com.meterkb.platform.saas.SaasController.SaveRequest;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * SaaS 集成中心：渠道接入、连通性验证、消息推送与推送审计。
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class SaasIntegrationService {

    private final SaasIntegrationMapper integrationMapper;
    private final SaasMessageLogMapper messageLogMapper;
    private final SaasPusher pusher;
    private final DeviceTestRunMapper runMapper;
    private final DeviceTestPlanMapper planMapper;
    private final DeviceChannelMapper channelMapper;

    /** 渠道元数据：前端据此动态渲染配置表单与接入指引 */
    public List<Map<String, Object>> providers() {
        List<Map<String, Object>> list = new ArrayList<>();
        list.add(provider("FEISHU", "飞书 / Lark", "AliwangwangOutlined",
                "支持自定义机器人 Webhook 与自建应用机器人两种方式，可推送交互式卡片。",
                List.of(
                        field("webhookUrl", "机器人 Webhook 地址", "text", false,
                                "https://open.feishu.cn/open-apis/bot/v2/hook/xxxx",
                                "群设置 → 群机器人 → 添加「自定义机器人」后复制地址"),
                        field("appId", "App ID", "text", false, "cli_xxx",
                                "使用自建应用机器人时填写，需开通 im:message 权限"),
                        field("appSecret", "App Secret", "password", false, "",
                                "使用自建应用机器人时填写"),
                        field("receiveId", "接收群 chat_id", "text", false, "oc_xxx",
                                "应用机器人必填，可通过群信息或通讯录接口获取"),
                        field("secret", "加签密钥", "password", false, "",
                                "为机器人开启「签名校验」后填写，平台会自动加签"),
                        field("baseUrl", "开放平台域名", "text", false, "https://open.feishu.cn",
                                "Lark 国际版可改为 https://open.larksuite.com")
                )));
        list.add(provider("WECHAT_WORK", "企业微信", "WechatOutlined",
                "通过群机器人 Webhook 推送 markdown 消息。",
                List.of(
                        field("webhookUrl", "群机器人 Webhook 地址", "text", true,
                                "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=xxxx",
                                "群聊 → 添加群机器人 → 复制地址"),
                        field("secret", "备注", "text", false, "", "企业微信机器人通常无需加签")
                )));
        list.add(provider("DINGTALK", "钉钉", "DingdingOutlined",
                "通过群机器人 Webhook 推送 markdown 消息，支持加签。",
                List.of(
                        field("webhookUrl", "群机器人 Webhook 地址", "text", true,
                                "https://oapi.dingtalk.com/robot/send?access_token=xxxx",
                                "群设置 → 智能群助手 → 添加机器人 → 自定义"),
                        field("secret", "加签密钥", "password", false, "",
                                "机器人安全设置选择「加签」时填写")
                )));
        list.add(provider("GENERIC", "通用 Webhook", "CloudOutlined",
                "向任意 HTTPS 地址投递 JSON 报文，可对接自建 SaaS、工单或运维平台。",
                List.of(
                        field("webhookUrl", "回调地址", "text", true,
                                "https://your-saas.example.com/hooks/device",
                                "平台将 POST {title, content, scene, timestamp, source}")
                )));
        return list;
    }

    public Map<String, Object> listIntegrations() {
        List<SaasIntegration> all = integrationMapper.selectList(
                new LambdaQueryWrapper<SaasIntegration>()
                        .orderByDesc(SaasIntegration::getEnabled)
                        .orderByDesc(SaasIntegration::getUpdateTime));
        List<Map<String, Object>> rows = new ArrayList<>();
        for (SaasIntegration it : all) {
            rows.add(describe(it, true));
        }
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("total", rows.size());
        result.put("items", rows);
        return result;
    }

    public Map<String, Object> get(Long id) {
        return describe(require(id), true);
    }

    @Transactional(rollbackFor = Exception.class)
    public Map<String, Object> save(SaveRequest body, Long id) {
        SaasIntegration it = id == null ? new SaasIntegration() : require(id);
        boolean create = id == null;
        if (create) {
            it.setEnabled(1);
            it.setStatus("UNVERIFIED");
        }
        it.setName(trimToNull(body.name(), it.getName()));
        it.setProvider(trimToNull(body.provider(), it.getProvider()));
        it.setBaseUrl(trimToNull(body.baseUrl(), it.getBaseUrl()));
        it.setWebhookUrl(trimToNull(body.webhookUrl(), it.getWebhookUrl()));
        it.setAppId(trimToNull(body.appId(), it.getAppId()));
        it.setReceiveId(trimToNull(body.receiveId(), it.getReceiveId()));
        it.setRemark(trimToNull(body.remark(), it.getRemark()));
        if (body.enabled() != null) {
            it.setEnabled(body.enabled() ? 1 : 0);
        }
        // 密钥留空表示不修改，避免列表脱敏后把掩码写回库
        if (body.appSecret() != null && !body.appSecret().isBlank()) {
            it.setAppSecret(body.appSecret().trim());
        }
        if (body.secret() != null && !body.secret().isBlank()) {
            it.setSecret(body.secret().trim());
        }
        if (isBlank(it.getProvider())) {
            throw new BusinessException("请选择渠道类型");
        }
        if (create) {
            integrationMapper.insert(it);
        } else {
            integrationMapper.updateById(it);
        }
        return describe(it, true);
    }

    @Transactional(rollbackFor = Exception.class)
    public void delete(Long id) {
        require(id);
        integrationMapper.deleteById(id);
    }

    /** 连通性验证：发送一张测试卡片并回写状态 */
    public Map<String, Object> test(Long id) {
        SaasIntegration it = require(id);
        pusher.validate(it);
        SaasPusher.Outcome outcome = pusher.push(it, "设备通讯 · 连通性测试",
                "这是一条来自 **智衡 · 企业知识中枢** 设备通讯模块的测试消息。\n\n"
                        + "- 渠道：`" + it.getName() + "`\n"
                        + "- 场景：`MANUAL`\n"
                        + "- 收到即表示接入配置正确，可用于告警与测试报告推送。", "MANUAL");
        it.setStatus(outcome.isSuccess() ? "ONLINE" : "OFFLINE");
        it.setLastVerifiedAt(LocalDateTime.now());
        integrationMapper.updateById(it);
        recordLog(it, "MANUAL", "设备通讯 · 连通性测试", "SaaS 集成连通性测试", outcome);
        return describe(it, true);
    }

    /** 手动推送 */
    public Map<String, Object> push(Long id, String scene, String title, String content) {
        SaasIntegration it = require(id);
        pusher.validate(it);
        SaasPusher.Outcome outcome = pusher.push(it, title, content, scene);
        recordLog(it, scene, title, content, outcome);
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("success", outcome.isSuccess());
        result.put("costMs", outcome.getCostMs());
        result.put("response", outcome.getResponse());
        result.put("errorMsg", outcome.getErrorMsg());
        return result;
    }

    /** 按运行批次生成报告并推送到全部启用的渠道 */
    public Map<String, Object> pushDeviceReport(Long runId) {
        DeviceTestRun run = runMapper.selectById(runId);
        if (run == null) {
            throw new BusinessException("运行批次不存在：" + runId);
        }
        DeviceTestPlan plan = run.getPlanId() == null ? null : planMapper.selectById(run.getPlanId());
        DeviceChannel channel = plan != null && plan.getChannelId() != null
                ? channelMapper.selectById(plan.getChannelId()) : null;
        String planName = plan == null ? run.getPlanName() : plan.getName();
        String channelName = channel == null ? "-" : channel.getName();
        int total = run.getTotal() == null ? run.getPassed() + run.getFailed() : run.getTotal();
        int passed = run.getPassed() == null ? 0 : run.getPassed();
        int failed = run.getFailed() == null ? 0 : run.getFailed();
        String title = reportTitle(planName, run.getStatus());
        String content = reportContent(planName, channelName, run.getStatus(), total, passed, failed)
                + (run.getErrorMsg() == null ? "" : "\n\n> 异常信息：" + run.getErrorMsg());
        List<Map<String, Object>> results = pushToEnabled("DEVICE_REPORT", title, content);
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("runId", runId);
        result.put("results", results);
        result.put("successCount", results.stream().filter(r -> Boolean.TRUE.equals(r.get("success"))).count());
        result.put("targetCount", results.size());
        return result;
    }

    /** 推送到全部启用的渠道，返回每个渠道的结果；供设备告警/报告自动调用 */
    public List<Map<String, Object>> pushToEnabled(String scene, String title, String content) {
        List<SaasIntegration> enabled = integrationMapper.selectList(
                new LambdaQueryWrapper<SaasIntegration>()
                        .eq(SaasIntegration::getEnabled, 1)
                        .isNotNull(SaasIntegration::getWebhookUrl));
        List<Map<String, Object>> results = new ArrayList<>();
        for (SaasIntegration it : enabled) {
            try {
                pusher.validate(it);
                SaasPusher.Outcome outcome = pusher.push(it, title, content, scene);
                recordLog(it, scene, title, content, outcome);
                Map<String, Object> row = new LinkedHashMap<>();
                row.put("integrationId", it.getId());
                row.put("integrationName", it.getName());
                row.put("success", outcome.isSuccess());
                row.put("errorMsg", outcome.getErrorMsg());
                results.add(row);
            } catch (Exception e) {
                log.warn("自动推送跳过渠道 {}：{}", it.getName(), e.getMessage());
            }
        }
        return results;
    }

    public List<Map<String, Object>> logs(Long integrationId, int limit) {
        LambdaQueryWrapper<SaasMessageLog> w = new LambdaQueryWrapper<SaasMessageLog>()
                .eq(integrationId != null, SaasMessageLog::getIntegrationId, integrationId)
                .orderByDesc(SaasMessageLog::getId)
                .last("OFFSET 0 ROWS FETCH NEXT " + Math.max(1, Math.min(limit, 200)) + " ROWS ONLY");
        List<SaasMessageLog> rows = messageLogMapper.selectList(w);
        List<Map<String, Object>> list = new ArrayList<>();
        for (SaasMessageLog row : rows) {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("id", row.getId());
            m.put("integrationId", row.getIntegrationId());
            m.put("integrationName", row.getIntegrationName());
            m.put("provider", row.getProvider());
            m.put("scene", row.getScene());
            m.put("title", row.getTitle());
            m.put("content", row.getContent());
            m.put("status", row.getStatus());
            m.put("costMs", row.getCostMs());
            m.put("response", row.getResponse());
            m.put("errorMsg", row.getErrorMsg());
            m.put("createTime", row.getCreateTime());
            list.add(m);
        }
        return list;
    }

    public Map<String, Object> overview() {
        int total = Math.toIntExact(integrationMapper.selectCount(
                new LambdaQueryWrapper<SaasIntegration>()));
        int enabled = Math.toIntExact(integrationMapper.selectCount(
                new LambdaQueryWrapper<SaasIntegration>().eq(SaasIntegration::getEnabled, 1)));
        int online = Math.toIntExact(integrationMapper.selectCount(
                new LambdaQueryWrapper<SaasIntegration>().eq(SaasIntegration::getStatus, "ONLINE")));
        LocalDateTime dayStart = LocalDate.now().atStartOfDay();
        List<SaasMessageLog> today = messageLogMapper.selectList(
                new LambdaQueryWrapper<SaasMessageLog>()
                        .ge(SaasMessageLog::getCreateTime, dayStart));
        int success = 0;
        for (SaasMessageLog row : today) {
            if ("SUCCESS".equals(row.getStatus())) {
                success++;
            }
        }
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("total", total);
        result.put("enabled", enabled);
        result.put("online", online);
        result.put("todayPush", today.size());
        result.put("todaySuccess", success);
        result.put("todayFailed", today.size() - success);
        result.put("successRate", today.isEmpty() ? null : Math.round(success * 10000.0 / today.size()) / 100.0);
        return result;
    }

    private void recordLog(SaasIntegration it, String scene, String title, String content,
                           SaasPusher.Outcome outcome) {
        SaasMessageLog row = new SaasMessageLog();
        row.setIntegrationId(it.getId());
        row.setIntegrationName(it.getName());
        row.setProvider(it.getProvider());
        row.setScene(scene);
        row.setTitle(cut(title, 300));
        row.setContent(content);
        row.setStatus(outcome.isSuccess() ? "SUCCESS" : "FAILED");
        row.setCostMs(outcome.getCostMs());
        row.setResponse(cut(outcome.getResponse(), 900));
        row.setErrorMsg(cut(outcome.getErrorMsg(), 900));
        messageLogMapper.insert(row);
    }

    private Map<String, Object> describe(SaasIntegration it, boolean mask) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("id", it.getId());
        m.put("name", it.getName());
        m.put("provider", it.getProvider());
        m.put("baseUrl", it.getBaseUrl());
        m.put("webhookUrl", mask ? maskWebhook(it.getWebhookUrl()) : it.getWebhookUrl());
        m.put("appId", it.getAppId());
        m.put("appSecret", mask ? maskSecret(it.getAppSecret()) : it.getAppSecret());
        m.put("secret", mask ? maskSecret(it.getSecret()) : it.getSecret());
        m.put("receiveId", it.getReceiveId());
        m.put("enabled", it.getEnabled());
        m.put("status", it.getStatus());
        m.put("lastVerifiedAt", it.getLastVerifiedAt());
        m.put("remark", it.getRemark());
        m.put("createTime", it.getCreateTime());
        m.put("updateTime", it.getUpdateTime());
        return m;
    }

    private String maskWebhook(String url) {
        if (url == null || url.isBlank()) {
            return url;
        }
        return url.length() <= 24 ? "***" : url.substring(0, 24) + "…";
    }

    private String maskSecret(String secret) {
        if (secret == null || secret.isBlank()) {
            return null;
        }
        return secret.length() <= 4 ? "****" : "****" + secret.substring(secret.length() - 4);
    }

    private SaasIntegration require(Long id) {
        SaasIntegration it = integrationMapper.selectById(id);
        if (it == null) {
            throw new BusinessException("集成渠道不存在或已删除");
        }
        return it;
    }

    private Map<String, Object> provider(String code, String name, String icon, String description,
                                         List<Map<String, Object>> fields) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("code", code);
        m.put("name", name);
        m.put("icon", icon);
        m.put("description", description);
        m.put("fields", fields);
        return m;
    }

    private Map<String, Object> field(String name, String label, String type, boolean required,
                                      String placeholder, String tips) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("name", name);
        m.put("label", label);
        m.put("type", type);
        m.put("required", required);
        m.put("placeholder", placeholder);
        m.put("tips", tips);
        return m;
    }

    private String trimToNull(String value, String fallback) {
        if (value == null) {
            return fallback;
        }
        String trimmed = value.trim();
        return trimmed.isEmpty() ? fallback : trimmed;
    }

    private String cut(String value, int max) {
        if (value == null) {
            return null;
        }
        return value.length() <= max ? value : value.substring(0, max);
    }

    private boolean isBlank(String value) {
        return value == null || value.isBlank();
    }

    /** 供设备模块复用的静态入口：推送测试报告/告警 */
    public static String reportTitle(String planName, String status) {
        return "设备测试报告 · " + planName + " · " + status;
    }

    /** 生成设备测试报告的飞书 markdown 正文 */
    public static String reportContent(String planName, String channelName, String status,
                                       int total, int passed, int failed) {
        String emoji = "FAILED".equals(status) ? "❌" : "✅";
        return emoji + " **" + planName + "**\n\n"
                + "| 项目 | 值 |\n| --- | --- |\n"
                + "| 通道 | " + safe(channelName) + " |\n"
                + "| 结论 | " + status + " |\n"
                + "| 步骤总数 | " + total + " |\n"
                + "| 通过 | " + passed + " |\n"
                + "| 失败 | " + failed + " |\n\n"
                + "来自 智衡 · 企业知识中枢 设备通讯模块";
    }

    private static String safe(String text) {
        return text == null ? "-" : text.replace("|", "/");
    }

}
