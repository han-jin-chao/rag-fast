package com.meterkb.platform.saas;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.meterkb.platform.saas.entity.SaasIntegration;
import lombok.Data;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;

import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import java.net.URI;
import java.net.URLEncoder;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.Base64;

/**
 * SaaS 渠道推送执行器：按渠道类型构造报文并投递，飞书同时支持自定义机器人与自建应用机器人。
 */
@Slf4j
@Component
public class SaasPusher {

    public static final String FEISHU = "FEISHU";
    public static final String WECHAT_WORK = "WECHAT_WORK";
    public static final String DINGTALK = "DINGTALK";
    public static final String GENERIC = "GENERIC";

    private static final String FEISHU_BASE = "https://open.feishu.cn";

    private final ObjectMapper om = new ObjectMapper();
    private final HttpClient http = HttpClient.newBuilder()
            .connectTimeout(Duration.ofSeconds(5))
            .build();

    @Data
    public static class Outcome {
        private boolean success;
        private long costMs;
        private String response;
        private String errorMsg;

        static Outcome ok(long costMs, String response) {
            Outcome o = new Outcome();
            o.success = true;
            o.costMs = costMs;
            o.response = response;
            return o;
        }

        static Outcome fail(long costMs, String errorMsg) {
            Outcome o = new Outcome();
            o.success = false;
            o.costMs = costMs;
            o.errorMsg = errorMsg;
            return o;
        }
    }

    /** 校验渠道是否具备投递条件 */
    public void validate(SaasIntegration it) {
        if (it.getWebhookUrl() == null || it.getWebhookUrl().isBlank()) {
            if (!FEISHU.equals(it.getProvider())
                    || isBlank(it.getAppId()) || isBlank(it.getAppSecret())) {
                throw new IllegalArgumentException("请先配置 Webhook 地址（飞书自建应用需填写 App ID 与 App Secret）");
            }
        }
        if (GENERIC.equals(it.getProvider()) && (it.getWebhookUrl() == null || it.getWebhookUrl().isBlank())) {
            throw new IllegalArgumentException("通用 Webhook 渠道必须填写 Webhook 地址");
        }
    }

    public Outcome push(SaasIntegration it, String title, String content, String scene) {
        long start = System.currentTimeMillis();
        try {
            String body;
            String url = it.getWebhookUrl();
            switch (it.getProvider() == null ? GENERIC : it.getProvider().toUpperCase()) {
                case FEISHU -> {
                    if (!isBlank(it.getAppId()) && !isBlank(it.getAppSecret())) {
                        return pushFeishuApp(it, title, content, scene, start);
                    }
                    body = feishuCard(title, content, scene);
                    url = signFeishu(url, it.getSecret());
                }
                case WECHAT_WORK -> body = wechatMarkdown(title, content);
                case DINGTALK -> {
                    body = dingtalkMarkdown(title, content);
                    url = signDingtalk(url, it.getSecret());
                }
                default -> body = genericPayload(title, content, scene);
            }
            HttpResponse<String> resp = send(url, body);
            return parse(resp, start);
        } catch (Exception e) {
            log.warn("SaaS 推送失败 provider={} name={}: {}", it.getProvider(), it.getName(), e.getMessage());
            String msg = e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage();
            return Outcome.fail(System.currentTimeMillis() - start, msg);
        }
    }

    /** 飞书自建应用机器人：先取 tenant_access_token，再以文本消息投递 */
    private Outcome pushFeishuApp(SaasIntegration it, String title, String content, String scene, long start) throws Exception {
        String base = blankToDefault(it.getBaseUrl(), FEISHU_BASE);
        ObjectNode tokenReq = om.createObjectNode();
        tokenReq.put("app_id", it.getAppId());
        tokenReq.put("app_secret", it.getAppSecret());
        HttpResponse<String> tokenResp = send(base + "/open-apis/auth/v3/tenant_access_token/internal",
                om.writeValueAsString(tokenReq));
        if (tokenResp.statusCode() != 200) {
            return Outcome.fail(System.currentTimeMillis() - start,
                    "获取 tenant_access_token 失败 HTTP " + tokenResp.statusCode());
        }
        JsonNode tokenNode = om.readTree(tokenResp.body());
        String token = tokenNode.path("tenant_access_token").asText("");
        if (isBlank(token)) {
            return Outcome.fail(System.currentTimeMillis() - start,
                    "tenant_access_token 为空：" + tokenResp.body());
        }
        String receiveId = isBlank(it.getReceiveId()) ? "" : it.getReceiveId();
        ObjectNode msg = om.createObjectNode();
        msg.put("receive_id", receiveId);
        msg.put("msg_type", "text");
        ObjectNode text = om.createObjectNode();
        text.put("text", title + "\n\n" + content);
        msg.set("content", om.valueToTree(om.writeValueAsString(text)));
        HttpRequest request = HttpRequest.newBuilder()
                .uri(URI.create(base + "/open-apis/im/v1/messages?receive_id_type=chat_id"))
                .timeout(Duration.ofSeconds(10))
                .header("Authorization", "Bearer " + token)
                .header("Content-Type", "application/json; charset=utf-8")
                .POST(HttpRequest.BodyPublishers.ofString(om.writeValueAsString(msg), StandardCharsets.UTF_8))
                .build();
        HttpResponse<String> resp = http.send(request, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));
        return parse(resp, start);
    }

    private HttpResponse<String> send(String url, String body) throws Exception {
        HttpRequest request = HttpRequest.newBuilder()
                .uri(URI.create(url.trim()))
                .timeout(Duration.ofSeconds(10))
                .header("Content-Type", "application/json; charset=utf-8")
                .POST(HttpRequest.BodyPublishers.ofString(body, StandardCharsets.UTF_8))
                .build();
        return http.send(request, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));
    }

    private Outcome parse(HttpResponse<String> resp, long start) {
        long cost = System.currentTimeMillis() - start;
        String body = resp.body() == null ? "" : resp.body();
        String brief = body.length() > 500 ? body.substring(0, 500) : body;
        if (resp.statusCode() != 200) {
            return Outcome.fail(cost, "HTTP " + resp.statusCode() + " " + brief);
        }
        try {
            JsonNode node = om.readTree(body);
            if (node.has("code") && node.path("code").asInt() != 0) {
                return Outcome.fail(cost, "渠道返回错误 code=" + node.path("code").asInt()
                        + " msg=" + node.path("msg").asText(""));
            }
            if (node.has("errcode") && node.path("errcode").asInt() != 0) {
                return Outcome.fail(cost, "渠道返回错误 errcode=" + node.path("errcode").asInt()
                        + " errmsg=" + node.path("errmsg").asText(""));
            }
        } catch (Exception ignore) {
            // 非 JSON 响应按成功处理
        }
        return Outcome.ok(cost, brief);
    }

    /** 飞书交互式卡片：颜色随场景变化，正文使用 lark_md */
    private String feishuCard(String title, String content, String scene) throws Exception {
        String template = switch (scene == null ? "" : scene) {
            case "DEVICE_ALARM" -> "red";
            case "DEVICE_REPORT" -> "blue";
            case "ANALYSIS" -> "turquoise";
            default -> "grey";
        };
        ObjectNode card = om.createObjectNode();
        card.put("msg_type", "interactive");
        ObjectNode root = card.putObject("card");
        ObjectNode config = root.putObject("config");
        config.put("wide_screen_mode", true);
        ObjectNode header = root.putObject("header");
        ObjectNode headerTitle = header.putObject("title");
        headerTitle.put("tag", "plain_text");
        headerTitle.put("content", ellipsis(title, 100));
        header.put("template", template);
        ObjectNode element = root.putArray("elements").addObject();
        element.put("tag", "div");
        ObjectNode text = element.putObject("text");
        text.put("tag", "lark_md");
        text.put("content", content == null ? "" : content);
        return om.writeValueAsString(card);
    }

    private String wechatMarkdown(String title, String content) throws Exception {
        ObjectNode node = om.createObjectNode();
        node.put("msgtype", "markdown");
        ObjectNode md = node.putObject("markdown");
        md.put("content", "**" + title + "**\n\n" + (content == null ? "" : content));
        return om.writeValueAsString(node);
    }

    private String dingtalkMarkdown(String title, String content) throws Exception {
        ObjectNode node = om.createObjectNode();
        node.put("msgtype", "markdown");
        ObjectNode md = node.putObject("markdown");
        md.put("title", title);
        md.put("text", "### " + title + "\n\n" + (content == null ? "" : content));
        return om.writeValueAsString(node);
    }

    private String genericPayload(String title, String content, String scene) throws Exception {
        ObjectNode node = om.createObjectNode();
        node.put("title", title);
        node.put("content", content);
        node.put("scene", scene);
        node.put("timestamp", System.currentTimeMillis());
        node.put("source", "meter-kb-platform");
        return om.writeValueAsString(node);
    }

    /** 飞书自定义机器人加签：timestamp + "\n" + secret 做 HmacSHA256 后 base64 */
    private String signFeishu(String url, String secret) throws Exception {
        if (isBlank(secret)) {
            return url;
        }
        long timestamp = System.currentTimeMillis() / 1000;
        String stringToSign = timestamp + "\n" + secret;
        String sign = hmacBase64(stringToSign, secret);
        return url + (url.contains("?") ? "&" : "?") + "timestamp=" + timestamp + "&sign=" + sign;
    }

    /** 钉钉自定义机器人加签 */
    private String signDingtalk(String url, String secret) throws Exception {
        if (isBlank(secret)) {
            return url;
        }
        long timestamp = System.currentTimeMillis();
        String sign = URLEncoder.encode(hmacBase64(timestamp + "\n" + secret, secret),
                StandardCharsets.UTF_8);
        return url + (url.contains("?") ? "&" : "?") + "timestamp=" + timestamp + "&sign=" + sign;
    }

    private String hmacBase64(String data, String secret) throws Exception {
        Mac mac = Mac.getInstance("HmacSHA256");
        mac.init(new SecretKeySpec(secret.getBytes(StandardCharsets.UTF_8), "HmacSHA256"));
        return Base64.getEncoder().encodeToString(mac.doFinal(data.getBytes(StandardCharsets.UTF_8)));
    }

    private String ellipsis(String text, int max) {
        if (text == null) {
            return "";
        }
        return text.length() <= max ? text : text.substring(0, max);
    }

    private String blankToDefault(String value, String fallback) {
        return isBlank(value) ? fallback : value;
    }

    private boolean isBlank(String value) {
        return value == null || value.isBlank();
    }
}
