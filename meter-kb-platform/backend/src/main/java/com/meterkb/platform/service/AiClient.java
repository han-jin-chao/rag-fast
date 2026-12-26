package com.meterkb.platform.service;

import com.meterkb.platform.common.BusinessException;
import com.meterkb.platform.security.LoginUser;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.core.io.Resource;
import org.springframework.http.MediaType;
import org.springframework.http.client.MultipartBodyBuilder;
import org.springframework.stereotype.Component;
import org.springframework.web.reactive.function.client.WebClient;
import org.springframework.web.multipart.MultipartFile;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

import java.time.Duration;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.TreeSet;

/**
 * AI 服务客户端：把 HTTP 细节收敛在这里，业务层只拿到普通对象 / SSE 流。
 */
@Component
public class AiClient {

    private final WebClient webClient;

    public AiClient(WebClient webClient) {
        this.webClient = webClient;
    }

    /** 发起流式问答，返回 AI 服务的 SSE 事件（data 为 JSON 字符串） */
    public Flux<String> chatStream(String threadId, String question, String mode) {
        return chatStream(threadId, question, mode, List.of());
    }

    /** 流式问答（SSE），事件为 JSON 字符串；attachments 为已解析的附件文本 */
    public Flux<String> chatStream(
            String threadId, String question, String mode, List<Map<String, String>> attachments) {
        Map<String, Object> body = new HashMap<>();
        body.put("thread_id", threadId);
        body.put("question", question);
        body.put("mode", mode);
        body.put("attachments", attachments == null ? List.of() : attachments);
        LoginUser user = LoginUser.current();
        body.put("user_id", String.valueOf(user.id()));
        body.put("username", user.username());
        body.put("role", user.role());
        body.put("department", user.department() == null ? "" : user.department());
        return webClient.post()
            .uri("/chat")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue(body)
            .retrieve()
            .bodyToFlux(new ParameterizedTypeReference<org.springframework.http.codec.ServerSentEvent<String>>() {})
            .mapNotNull(event -> event.data());
    }

    /** 投标/技术规范书合规审核（SSE 流），返回 AI 服务的事件 JSON 字符串 */
    public Flux<String> bidReviewStream(
            String fileName, String documentText, String requirements, boolean confirmed) {
        Map<String, Object> body = new HashMap<>();
        body.put("file_name", fileName == null ? "" : fileName);
        body.put("document_text", documentText == null ? "" : documentText);
        body.put("requirements", requirements == null ? "" : requirements);
        body.put("confirmed", confirmed);
        return withIdentity(webClient.post()
            .uri("/review/bid")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue(body))
            .retrieve()
            .bodyToFlux(new ParameterizedTypeReference<org.springframework.http.codec.ServerSentEvent<String>>() {})
            .mapNotNull(event -> event.data());
    }

    /** 把当前登录用户身份传给 AI 服务（仅用于技能授权/审计，AI 不信任外部直连身份） */
    private WebClient.RequestHeadersSpec<?> withIdentity(WebClient.RequestHeadersSpec<?> spec) {
        LoginUser user = LoginUser.current();
        return spec.header("X-User-Id", String.valueOf(user.id()))
            .header("X-Username", java.net.URLEncoder.encode(
                user.username(), java.nio.charset.StandardCharsets.UTF_8))
            .header("X-User-Role", user.role())
            .header("X-User-Department", java.net.URLEncoder.encode(
                user.department() == null ? "" : user.department(),
                java.nio.charset.StandardCharsets.UTF_8));
    }

    /** 企业技能：目录（status 可空） */
    @SuppressWarnings("unchecked")
    public Map<String, Object> listSkills(String status) {
        return withIdentity(webClient.get()
            .uri(uriBuilder -> uriBuilder
                .path("/skills")
                .queryParamIfPresent("status", java.util.Optional.ofNullable(
                    status == null || status.isBlank() ? null : status))
                .build()))
            .retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofSeconds(30));
    }

    /** 企业技能：详情（含提示词正文） */
    @SuppressWarnings("unchecked")
    public Map<String, Object> getSkill(String skillId) {
        return withIdentity(webClient.get().uri("/skills/{id}", skillId)).retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofSeconds(30));
    }

    /** 企业技能：热加载目录 */
    @SuppressWarnings("unchecked")
    public Map<String, Object> reloadSkills() {
        return withIdentity(webClient.post().uri("/skills/reload")).retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofSeconds(30));
    }

    /** 企业技能：启用/停用 */
    @SuppressWarnings("unchecked")
    public Map<String, Object> setSkillStatus(String skillId, String status) {
        return withIdentity(webClient.post().uri("/skills/{id}/status", skillId)
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue(Map.of("status", status)))
            .retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofSeconds(30));
    }

    /** 企业技能：审计日志 */
    @SuppressWarnings("unchecked")
    public Map<String, Object> skillAudit(int limit) {
        return withIdentity(webClient.get().uri("/skills/audit?limit={limit}", limit)).retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofSeconds(30));
    }

    /** 企业技能：流式执行，返回 SSE 的 JSON 事件字符串 */
    public Flux<String> skillRunStream(
            String skillId, Map<String, Object> inputs, boolean confirmed) {
        Map<String, Object> body = new HashMap<>();
        body.put("inputs", inputs == null ? Map.of() : inputs);
        body.put("confirmed", confirmed);
        return withIdentity(webClient.post().uri("/skills/{id}/run", skillId)
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue(body))
            .retrieve()
            .bodyToFlux(new ParameterizedTypeReference<org.springframework.http.codec.ServerSentEvent<String>>() {})
            .mapNotNull(event -> event.data());
    }

    /** 删除会话在 AI 侧的记忆（工作记忆 + 归档） */
    public void deleteSession(String threadId) {
        webClient.delete().uri("/sessions/{id}", threadId).retrieve().toBodilessEntity().block();
    }

    /** 触发增量入库（AI 服务内部异步执行，这里只拿到受理结果） */
    public void triggerIngest() {
        webClient.post().uri("/ingest").retrieve().toBodilessEntity().block();
    }

    /** 入库任务状态：{running, last_result, last_time} */
    public Map<String, Object> ingestStatus() {
        return webClient.get().uri("/ingest/status").retrieve()
            .bodyToMono(new ParameterizedTypeReference<Map<String, Object>>() {})
            .block();
    }

    /** 直接检索知识库；scope=content 按内容 / title 按标题。
     *  AI 服务降级时会返回空数组并带 X-Degraded 头，这里转为明确的业务错误，
     *  避免前端把「检索失败」误当成「没有结果」。 */
    public List<Map<String, Object>> search(String query, String mode, String scope) {
        Map<String, Object> body = new HashMap<>();
        body.put("query", query);
        body.put("mode", mode == null ? "fast" : mode);
        body.put("scope", scope == null ? "content" : scope);
        return webClient.post().uri("/search")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue(body)
            .exchangeToMono(response -> {
                // AI 侧降级标记为 "1"（不是 "true"），这里按非空且非 "0" 判定
                String degraded = response.headers().asHttpHeaders().getFirst("X-Degraded");
                boolean isDegraded = degraded != null && !"0".equalsIgnoreCase(degraded.trim());
                return response
                    .bodyToMono(new ParameterizedTypeReference<List<Map<String, Object>>>() {})
                    .defaultIfEmpty(new ArrayList<>())
                    .flatMap(list -> isDegraded
                        ? Mono.error(new BusinessException(503, "检索服务暂时不可用，请稍后重试"))
                        : Mono.just(list));
            })
            .block(Duration.ofSeconds(60));
    }

    /** 读取已入库文件全文纯文本（转发 AI 服务 /document/content） */
    public Map<String, Object> documentContent(String fileName) {
        return webClient.get()
            .uri(uriBuilder -> uriBuilder
                .path("/document/content")
                .queryParam("file_name", fileName)
                .build())
            .retrieve()
            .bodyToMono(new ParameterizedTypeReference<Map<String, Object>>() {})
            .block(Duration.ofSeconds(60));
    }

    /** 删除已入库文档（向量 + 物理文件） */
    public List<Map<String, Object>> listVectorFiles() {
        @SuppressWarnings("unchecked")
        Map<String, Object> data = webClient.get()
            .uri("/documents")
            .retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofSeconds(60));
        Object files = data == null ? null : data.get("files");
        if (files instanceof List<?> list) {
            @SuppressWarnings("unchecked")
            List<Map<String, Object>> typed = (List<Map<String, Object>>) list;
            return typed;
        }
        return List.of();
    }

    /** 只删某文件的向量，保留物理文档（可重新增量入库） */
    public void deleteVectors(String fileName) {
        Map<String, String> body = Map.of("file_name", fileName);
        webClient.post()
            .uri("/vectors/delete")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue(body)
            .retrieve()
            .bodyToMono(Void.class)
            .block(Duration.ofSeconds(60));
    }

    /** 一键清空全部向量（保留物理文档） */
    public void clearVectors() {
        webClient.post()
            .uri("/documents/clear")
            .retrieve()
            .bodyToMono(Void.class)
            .block(Duration.ofSeconds(60));
    }

    /** 子母索引结构：某文件的母块列表及每个母块下的子块（供前端可视化） */
    public Map<String, Object> documentChunks(String fileName) {
        return webClient.get()
            .uri(uriBuilder -> uriBuilder
                .path("/documents/{fileName}/chunks")
                .build(fileName))
            .retrieve()
            .bodyToMono(new ParameterizedTypeReference<Map<String, Object>>() {})
            .block(Duration.ofSeconds(60));
    }

    /** 重建索引：清空全部向量后重新入库，使子母切块/母块关系立即生效 */
    public void rebuildIndex() {
        webClient.post()
            .uri("/documents/rebuild")
            .retrieve()
            .toBodilessEntity()
            .block();
    }

    /** 把用户附件原样转给 AI 服务解析（文档转文本 / 图片走视觉模型） */
    public List<Map<String, String>> extractAttachments(List<MultipartFile> files) {
        MultipartBodyBuilder builder = new MultipartBodyBuilder();
        int added = 0;
        for (MultipartFile file : files) {
            if (file == null || file.isEmpty()) {
                continue;
            }
            builder.part("files", file.getResource());
            added++;
        }
        if (added == 0) {
            return List.of();
        }
        @SuppressWarnings("unchecked")
        List<Map<String, String>> parsed = webClient.post()
            .uri("/attachments")
            .contentType(MediaType.MULTIPART_FORM_DATA)
            .bodyValue(builder.build())
            .retrieve()
            .bodyToMono(List.class)
            .block(Duration.ofMinutes(10));
        return parsed == null ? List.of() : parsed;
    }

    public void deleteDocument(String fileName) {
        webClient.post().uri("/documents/delete")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue(Map.of("file_name", fileName))
            .retrieve()
            .toBodilessEntity()
            .block();
    }

    /**
     * 批量评测：把用例交给 AI 服务逐条跑检索 + 生成，返回 {cases:[...], metrics:{...}}。
     * 单条用例要过一次 LLM，整批耗时较长，调用方应放到异步线程。
     */
    @SuppressWarnings("unchecked")
    public Map<String, Object> evalRun(List<Map<String, Object>> cases, String mode, int k) {
        Map<String, Object> body = new HashMap<>();
        body.put("cases", cases);
        body.put("mode", mode);
        body.put("k", k);
        return webClient.post().uri("/eval/run")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue(body)
            .retrieve()
            .bodyToMono(new ParameterizedTypeReference<Map<String, Object>>() {})
            .block(Duration.ofMinutes(30));
    }

    // ==================== Token 计量与配额中台 ====================

    /** Token 计量总览（管理员）：全局用量 + 配额清单 + 开关 */
    @SuppressWarnings("unchecked")
    public Map<String, Object> tokenOverview(int days) {
        return withIdentity(webClient.get()
            .uri(uriBuilder -> uriBuilder.path("/token/overview").queryParam("days", days).build()))
            .retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofSeconds(30));
    }

    /** Token 计量开关与默认配额（所有登录用户） */
    @SuppressWarnings("unchecked")
    public Map<String, Object> tokenStatus() {
        return withIdentity(webClient.get().uri("/token/status"))
            .retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofSeconds(30));
    }

    /** 用量汇总；userId 仅管理员可指定他人，普通用户由 AI 服务强制收敛为本人 */
    @SuppressWarnings("unchecked")
    public Map<String, Object> tokenUsageSummary(int days, String userId) {
        return withIdentity(webClient.get()
            .uri(uriBuilder -> {
                var b = uriBuilder.path("/token/usage/summary").queryParam("days", days);
                if (userId != null && !userId.isBlank()) {
                    b = b.queryParam("user_id", userId);
                }
                return b.build();
            }))
            .retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofSeconds(30));
    }

    /** 调用明细流水 */
    @SuppressWarnings("unchecked")
    public Map<String, Object> tokenUsageRecords(int limit, int offset, String scene) {
        return withIdentity(webClient.get()
            .uri(uriBuilder -> {
                var b = uriBuilder.path("/token/usage/records")
                    .queryParam("limit", limit).queryParam("offset", offset);
                if (scene != null && !scene.isBlank()) {
                    b = b.queryParam("scene", scene);
                }
                return b.build();
            }))
            .retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofSeconds(30));
    }

    /** 按天用量曲线 */
    @SuppressWarnings("unchecked")
    public Map<String, Object> tokenUsageDaily(int days) {
        return withIdentity(webClient.get()
            .uri(uriBuilder -> uriBuilder.path("/token/usage/daily").queryParam("days", days).build()))
            .retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofSeconds(30));
    }

    /** 我的 Token 配额与已用量 */
    @SuppressWarnings("unchecked")
    public Map<String, Object> myQuota() {
        return withIdentity(webClient.get().uri("/token/quota"))
            .retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofSeconds(30));
    }

    /** 全部用户配额清单（管理员） */
    @SuppressWarnings("unchecked")
    public Map<String, Object> quotaList() {
        return withIdentity(webClient.get().uri("/token/quota/list"))
            .retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofSeconds(30));
    }

    /** 管理员分配 / 调整某用户的 Token 配额 */
    @SuppressWarnings("unchecked")
    public Map<String, Object> assignQuota(Map<String, Object> body) {
        return withIdentity(webClient.post().uri("/token/quota")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue(body))
            .retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofSeconds(30));
    }

    /** 管理员把某用户当前周期已用量清零 */
    @SuppressWarnings("unchecked")
    public Map<String, Object> resetQuota(String userId) {
        return withIdentity(webClient.post()
            .uri("/token/quota/{userId}/reset", userId))
            .retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofSeconds(30));
    }

    // ==================== 运行时配置中心（管理员） ====================

    /** 敏感配置键（大小写不敏感）：这些键的值返回前端前一律脱敏；持久化文件仍存真实值 */
    private static final Set<String> SENSITIVE_KEYS = Set.of(
        "api_key", "apikey", "api_secret", "apisecret", "api_token", "apitoken",
        "token", "access_token", "refresh_token", "id_token",
        "password", "passwd", "pwd",
        "secret", "secret_key", "app_secret", "client_secret");

    /** 读取当前生效配置 + 前端 schema（敏感字段脱敏后返回） */
    @SuppressWarnings("unchecked")
    public Map<String, Object> getConfig() {
        return (Map<String, Object>) maskSensitive(readRawConfig());
    }

    /**
     * 部分更新配置（只提交需要修改的段与键）：
     * <p>1) 前端回传的脱敏值（含 ****）视为「不修改」，剔除后保留原值；
     * <p>2) changed 由「更新前的持久化配置」与「合并后的配置」深度比较得出，只含真正变化的点号路径；
     * <p>3) 响应中的敏感字段脱敏后再返回。
     */
    @SuppressWarnings("unchecked")
    public Map<String, Object> updateConfig(Map<String, Object> patch) {
        Map<String, Object> before = readRawConfig();
        Map<String, Object> cleaned = stripMaskedValues(patch);
        if (cleaned.isEmpty()) {
            // 提交的全是脱敏值：无需调用下游，直接按「无变化」返回
            Map<String, Object> empty = new LinkedHashMap<>();
            empty.put("saved", List.of());
            empty.put("changed", List.of());
            empty.put("config", maskSensitive(before));
            return empty;
        }
        Map<String, Object> raw = withIdentity(webClient.put().uri("/config")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue(cleaned))
            .retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofSeconds(30));

        Map<String, Object> resp = raw == null ? new LinkedHashMap<>() : new LinkedHashMap<>(raw);
        Object afterConfig = resp.get("config");
        Map<String, Object> after = afterConfig instanceof Map<?, ?> m
            ? castMap(m) : readRawConfig();
        resp.put("changed", diffChanged(before, after));
        return (Map<String, Object>) maskSensitive(resp);
    }

    /** 读取未脱敏的生效配置（内部使用：用于更新前快照与回填比较） */
    @SuppressWarnings("unchecked")
    private Map<String, Object> readRawConfig() {
        Map<String, Object> raw = withIdentity(webClient.get().uri("/config"))
            .retrieve()
            .bodyToMono(new ParameterizedTypeReference<Map<String, Object>>() {})
            .block(Duration.ofSeconds(30));
        return raw == null ? new LinkedHashMap<>() : raw;
    }

    /** 递归剔除前端回传的脱敏值（敏感键且值含 ****），这些键保持原值不被覆盖 */
    @SuppressWarnings("unchecked")
    private static Map<String, Object> stripMaskedValues(Map<String, Object> patch) {
        Map<String, Object> out = new LinkedHashMap<>();
        if (patch == null) {
            return out;
        }
        for (Map.Entry<String, Object> e : patch.entrySet()) {
            String key = e.getKey();
            Object value = e.getValue();
            if (value instanceof Map<?, ?> child) {
                Map<String, Object> cleanedChild = stripMaskedValues(castMap(child));
                // 整段都是脱敏值时直接丢弃该段，避免写入空段
                if (!cleanedChild.isEmpty()) {
                    out.put(key, cleanedChild);
                }
            } else if (isSensitiveKey(key) && isMaskedValue(value)) {
                // 脱敏值代表「用户没改」，跳过该键
                continue;
            } else {
                out.put(key, value);
            }
        }
        return out;
    }

    /** 深度比较两份配置，返回值发生变化的点号路径（如 chat.temperature），按字典序排序 */
    private static List<String> diffChanged(Map<String, Object> before, Map<String, Object> after) {
        Map<String, Object> flatBefore = new LinkedHashMap<>();
        Map<String, Object> flatAfter = new LinkedHashMap<>();
        flattenConfig("", before, flatBefore);
        flattenConfig("", after, flatAfter);
        Set<String> keys = new TreeSet<>();
        keys.addAll(flatBefore.keySet());
        keys.addAll(flatAfter.keySet());
        List<String> changed = new ArrayList<>();
        for (String key : keys) {
            if (!Objects.equals(flatBefore.get(key), flatAfter.get(key))) {
                changed.add(key);
            }
        }
        return changed;
    }

    /** 把配置拍平成「点号路径 → 叶子值」，排除 schema / path 等元数据 */
    private static void flattenConfig(String prefix, Object node, Map<String, Object> out) {
        if (!(node instanceof Map<?, ?> map)) {
            return;
        }
        for (Map.Entry<?, ?> entry : map.entrySet()) {
            String key = String.valueOf(entry.getKey());
            if (prefix.isEmpty() && ("schema".equals(key) || "path".equals(key))) {
                continue;
            }
            String path = prefix.isEmpty() ? key : prefix + "." + key;
            Object value = entry.getValue();
            if (value instanceof Map<?, ?>) {
                flattenConfig(path, value, out);
            } else {
                out.put(path, value);
            }
        }
    }

    /** 递归脱敏：Map 中命中敏感键的字符串值做掩码，其余结构原样保留 */
    private static Object maskSensitive(Object node) {
        if (node instanceof Map<?, ?> map) {
            Map<String, Object> out = new LinkedHashMap<>(map.size());
            for (Map.Entry<?, ?> e : map.entrySet()) {
                String key = String.valueOf(e.getKey());
                Object value = e.getValue();
                if (isSensitiveKey(key) && value instanceof String s) {
                    out.put(key, maskSecret(s));
                } else {
                    out.put(key, maskSensitive(value));
                }
            }
            return out;
        }
        if (node instanceof List<?> list) {
            List<Object> out = new ArrayList<>(list.size());
            for (Object item : list) {
                out.add(maskSensitive(item));
            }
            return out;
        }
        return node;
    }

    /** 掩码单个密钥：保留前 3 位 + **** + 末 4 位；长度不足 8 位整体替换为 **** */
    private static String maskSecret(String value) {
        if (value == null || value.length() < 8) {
            return "****";
        }
        return value.substring(0, 3) + "****" + value.substring(value.length() - 4);
    }

    /** 判断键名是否为敏感键（大小写不敏感，兼容 llm.api_key、token.lite_api_key 这类点号/后缀形式） */
    private static boolean isSensitiveKey(String key) {
        if (key == null) {
            return false;
        }
        String k = key.trim().toLowerCase(Locale.ROOT);
        int dot = k.lastIndexOf('.');
        if (dot >= 0) {
            k = k.substring(dot + 1);
        }
        if (SENSITIVE_KEYS.contains(k)) {
            return true;
        }
        // 前缀/后缀变体：lite_api_key、judge_api_key、openai_api_key、jwt_secret 等
        return k.endsWith("_api_key") || k.endsWith("api_key")
            || k.endsWith("_secret") || k.endsWith("_token")
            || k.endsWith("_password") || k.startsWith("api_key");
    }

    /** 值是否为前端回传的脱敏占位（含 ****） */
    private static boolean isMaskedValue(Object value) {
        return value instanceof String s && s.contains("****");
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Object> castMap(Map<?, ?> map) {
        return (Map<String, Object>) map;
    }

    /** 清空覆盖文件，恢复代码默认值 */
    @SuppressWarnings("unchecked")
    public Map<String, Object> resetConfig() {
        return withIdentity(webClient.delete().uri("/config"))
            .retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofSeconds(30));
    }

    // ==================== 多 Agent 协作 ====================

    /** 工作流拓扑（节点 / 边 / 触发条件），供前端渲染协作图 */
    @SuppressWarnings("unchecked")
    public Map<String, Object> agentGraph() {
        return withIdentity(webClient.get().uri("/agents/graph"))
            .retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofSeconds(15));
    }

    /** 历史协作记录摘要 */
    @SuppressWarnings("unchecked")
    public List<Map<String, Object>> agentRuns(int limit) {
        return withIdentity(webClient.get()
            .uri(uriBuilder -> uriBuilder.path("/agents/runs").queryParam("limit", limit).build()))
            .retrieve()
            .bodyToMono(new ParameterizedTypeReference<List<Map<String, Object>>>() {})
            .block(Duration.ofSeconds(15));
    }

    /** 单条协作完整轨迹；记录不存在时抛 404，与其他详情接口风格一致 */
    @SuppressWarnings("unchecked")
    public Map<String, Object> agentRunDetail(String runId) {
        Map<String, Object> detail = withIdentity(webClient.get().uri("/agents/runs/{runId}", runId))
            .retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofSeconds(15));
        // AI 服务对不存在的 runId 返回 200 + {"error":"not found"}，这里转成业务 404
        if (detail == null || detail.isEmpty() || detail.containsKey("error")) {
            throw new BusinessException(404, "运行记录不存在");
        }
        return detail;
    }

    /** 发起多 Agent 协作任务（SSE），事件为 JSON 字符串 */
    public Flux<String> agentRunStream(String task, String mode, String threadId) {
        Map<String, Object> body = new HashMap<>();
        body.put("task", task);
        body.put("mode", mode == null ? "deep" : mode);
        body.put("thread_id", threadId == null ? "" : threadId);
        return withIdentity(webClient.post().uri("/agents/run")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue(body))
            .retrieve()
            .bodyToFlux(new ParameterizedTypeReference<org.springframework.http.codec.ServerSentEvent<String>>() {})
            .mapNotNull(event -> event.data());
    }

    /** 人工确认后从断点续跑多 Agent 任务（SSE），事件与 agentRunStream 相同 */
    public Flux<String> agentResumeStream(String threadId, String action, String note) {
        Map<String, Object> body = new HashMap<>();
        body.put("action", action == null ? "proceed" : action);
        body.put("note", note == null ? "" : note);
        return withIdentity(webClient.post()
            .uri("/agents/runs/{threadId}/resume", threadId)
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue(body))
            .retrieve()
            .bodyToFlux(new ParameterizedTypeReference<org.springframework.http.codec.ServerSentEvent<String>>() {})
            .mapNotNull(event -> event.data());
    }

    // ==================== 运维监控 ====================

    /** 全链路健康检查 */
    @SuppressWarnings("unchecked")
    public Map<String, Object> opsHealth() {
        return webClient.get().uri("/ops/health").retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofSeconds(20));
    }

    /** 入库全链路进度 */
    @SuppressWarnings("unchecked")
    public Map<String, Object> opsIngestProgress() {
        return webClient.get().uri("/ops/ingest/progress").retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofSeconds(15));
    }

    /** 平台总览指标 */
    @SuppressWarnings("unchecked")
    public Map<String, Object> opsOverview() {
        return webClient.get().uri("/ops/overview").retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofSeconds(20));
    }

    // ==================== 评测仪表盘与优化 ====================

    /** 评测仪表盘聚合 */
    @SuppressWarnings("unchecked")
    public Map<String, Object> evalDashboard(int limit) {
        return withIdentity(webClient.get()
            .uri(uriBuilder -> uriBuilder.path("/eval/ragas/dashboard")
                .queryParam("limit", limit).build()))
            .retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofSeconds(30));
    }

    /** 优化规则清单 */
    @SuppressWarnings("unchecked")
    public Map<String, Object> optimizeRules() {
        return withIdentity(webClient.get().uri("/eval/ragas/optimize/rules"))
            .retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofSeconds(15));
    }

    /** 基于某次评测生成优化建议（只读） */
    @SuppressWarnings("unchecked")
    public Map<String, Object> optimizeSuggest(String runId) {
        return withIdentity(webClient.post()
            .uri(uriBuilder -> uriBuilder.path("/eval/ragas/optimize/suggest")
                .queryParamIfPresent("run_id",
                    java.util.Optional.ofNullable(runId == null || runId.isBlank() ? null : runId))
                .build())
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue(Map.of()))
            .retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofSeconds(30));
    }

    /** 应用优化建议到运行时配置中心（ruleIds 为空表示全部） */
    @SuppressWarnings("unchecked")
    public Map<String, Object> optimizeApply(String runId, List<String> ruleIds) {
        Map<String, Object> body = new HashMap<>();
        body.put("run_id", runId == null ? "" : runId);
        body.put("rule_ids", ruleIds == null ? List.of() : ruleIds);
        return withIdentity(webClient.post().uri("/eval/ragas/optimize/apply")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue(body))
            .retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofSeconds(30));
    }

    /** 切换规则自动优化开关与模式 */
    @SuppressWarnings("unchecked")
    public Map<String, Object> optimizeAuto(boolean enabled, String mode) {
        return withIdentity(webClient.post().uri("/eval/ragas/optimize/auto")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue(Map.of("enabled", enabled, "mode", mode == null ? "suggest" : mode)))
            .retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofSeconds(15));
    }

    // ==================== 设备通讯 ====================

    /** 设备说明书文本 → 协议帧结构 spec JSON（含字段布局 / 字节序 / 校验） */
    @SuppressWarnings("unchecked")
    public Map<String, Object> deviceParseSpec(String name, String text) {
        return withIdentity(webClient.post().uri("/device/parse-spec")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue(Map.of(
                "name", name == null ? "" : name,
                "text", text == null ? "" : text)))
            .retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofMinutes(2));
    }

    /** 依据协议 spec 生成发送报文测试方案（步骤 JSON + 建议） */
    @SuppressWarnings("unchecked")
    public Map<String, Object> deviceGeneratePlan(String spec, String name) {
        return withIdentity(webClient.post().uri("/device/generate-plan")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue(Map.of(
                "spec", spec == null ? "" : spec,
                "name", name == null ? "" : name)))
            .retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofMinutes(2));
    }

    /** 报文解析结果 + 异常诊断建议 */
    @SuppressWarnings("unchecked")
    public Map<String, Object> deviceAnalyzeFrame(
            String spec, String section, String hex, String question, String parse) {
        return withIdentity(webClient.post().uri("/device/analyze-frame")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue(Map.of(
                "spec", spec == null ? "" : spec,
                "section", section == null ? "response" : section,
                "hex", hex == null ? "" : hex,
                "question", question == null ? "" : question,
                "parse", parse == null ? "" : parse)))
            .retrieve()
            .bodyToMono(Map.class)
            .block(Duration.ofMinutes(2));
    }
}
