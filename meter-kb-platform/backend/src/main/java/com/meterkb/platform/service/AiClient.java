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

import java.time.Duration;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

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

    /** 直接检索知识库；scope=content 按内容 / title 按标题 */
    public List<Map<String, Object>> search(String query, String mode, String scope) {
        Map<String, Object> body = new HashMap<>();
        body.put("query", query);
        body.put("mode", mode == null ? "fast" : mode);
        body.put("scope", scope == null ? "content" : scope);
        return webClient.post().uri("/search")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue(body)
            .retrieve()
            .bodyToMono(new ParameterizedTypeReference<List<Map<String, Object>>>() {})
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
}
