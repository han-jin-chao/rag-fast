package com.ecomai.platform.service;

import com.ecomai.platform.common.BusinessException;
import com.ecomai.platform.config.AppProperties;
import com.ecomai.platform.config.ResilienceConfig;
import com.ecomai.platform.security.LoginUser;
import com.ecomai.platform.security.SecurityUtils;
import io.github.resilience4j.circuitbreaker.CircuitBreaker;
import io.github.resilience4j.ratelimiter.RateLimiter;
import io.github.resilience4j.retry.Retry;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.core.io.Resource;
import org.springframework.http.MediaType;
import org.springframework.http.codec.ServerSentEvent;
import org.springframework.stereotype.Service;
import org.springframework.web.reactive.function.client.WebClient;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

import java.time.Duration;
import java.util.HashMap;
import java.util.Map;
import java.util.function.Consumer;
import java.util.function.Supplier;

/**
 * 对 ecom_kb AI 服务（FastAPI，默认 8002）的 WebClient 封装。
 * 业务层唯一 HTTP 出口。SSE 方法返回 Flux<String>（每个元素为一条事件的 data JSON）。
 */
@Slf4j
@Service
public class AiClient {

    private final WebClient webClient;
    private final AppProperties props;
    private final CircuitBreaker circuitBreaker;
    private final RateLimiter rateLimiter;
    private final Retry retry;

    public AiClient(WebClient webClient,
                    AppProperties props,
                    @Qualifier(ResilienceConfig.CB_AI_CLIENT) CircuitBreaker circuitBreaker,
                    @Qualifier(ResilienceConfig.RL_AI_CLIENT) RateLimiter rateLimiter,
                    @Qualifier(ResilienceConfig.RETRY_AI_CLIENT) Retry retry) {
        this.webClient = webClient;
        this.props = props;
        this.circuitBreaker = circuitBreaker;
        this.rateLimiter = rateLimiter;
        this.retry = retry;
    }

    public String baseUrl() {
        return props.getAiBaseUrl();
    }

    /**
     * 可靠性装饰：限流（20/s）→ 熔断（失败率 50% / 慢调用 70%）→ 重试（最多 3 次，指数退避）。
     * 重试放在最外层，保证每次重试都重新经过熔断器计数。
     */
    private <T> T resilient(Supplier<T> supplier) {
        // 用 resilience4j-core 原生 decorateSupplier 链式装饰（不依赖 decorators 模块）
        Supplier<T> rateLimited = RateLimiter.decorateSupplier(rateLimiter, supplier);
        Supplier<T> guarded = CircuitBreaker.decorateSupplier(circuitBreaker, rateLimited);
        Supplier<T> retried = Retry.decorateSupplier(retry, guarded);
        return retried.get();
    }

    private WebClient.RequestBodySpec post(String path) {
        WebClient.RequestBodySpec spec = webClient.post().uri(path);
        withIdentity(spec);
        return spec;
    }

    private WebClient.RequestHeadersSpec<?> get(String path) {
        WebClient.RequestHeadersSpec<?> spec = webClient.get().uri(path);
        withIdentity(spec);
        return spec;
    }

    private void withIdentity(WebClient.RequestHeadersSpec<?> spec) {
        LoginUser user = SecurityUtils.currentOrNull();
        if (user != null) {
            spec.header("X-User-Id", String.valueOf(user.id()))
                    .header("X-Username", user.username())
                    .header("X-User-Role", user.role())
                    .header("X-User-Department", user.department() == null ? "" : user.department());
        }
    }

    /** 单 Agent / 多 Agent 流式问答。onEvent 接收事件名，onData 接收解析后的 JSON。 */
    public Flux<String> streamChat(Map<String, Object> body, Consumer<String> onEvent, Consumer<Map<String, Object>> onData) {
        return post("/api/chat/stream")
                .contentType(MediaType.APPLICATION_JSON)
                .bodyValue(body)
                .accept(MediaType.TEXT_EVENT_STREAM)
                .retrieve()
                .bodyToFlux(new ParameterizedTypeReference<ServerSentEvent<String>>() {
                })
                .timeout(Duration.ofMinutes(5))
                .doOnNext(sse -> {
                    String ev = sse.event() == null ? "" : sse.event();
                    if (onEvent != null) {
                        onEvent.accept(ev);
                    }
                    String data = sse.data();
                    if (data != null && onData != null) {
                        onData.accept(parse(data));
                    }
                })
                .map(sse -> sse.data() == null ? "" : sse.data())
                .filter(data -> !data.isEmpty());
    }

    /** 普通 JSON 调用（受熔断 / 限流 / 重试保护）。 */
    public Map<String, Object> getJson(String path) {
        try {
            Map<?, ?> raw = resilient(() -> get(path).retrieve().bodyToMono(Map.class)
                    .block(Duration.ofSeconds(30)));
            return raw == null ? Map.of() : new HashMap<>((Map<String, Object>) raw);
        } catch (Exception e) {
            throw new BusinessException(502, "调用 AI 服务失败：" + e.getMessage());
        }
    }

    /** 普通 JSON 调用（受熔断 / 限流 / 重试保护）。 */
    public Map<String, Object> postJson(String path, Map<String, Object> body) {
        try {
            Map<?, ?> raw = resilient(() -> post(path)
                    .contentType(MediaType.APPLICATION_JSON)
                    .bodyValue(body)
                    .retrieve()
                    .bodyToMono(Map.class)
                    .block(Duration.ofSeconds(60)));
            return raw == null ? Map.of() : new HashMap<>((Map<String, Object>) raw);
        } catch (Exception e) {
            throw new BusinessException(502, "调用 AI 服务失败：" + e.getMessage());
        }
    }

    /** 文件上传到 AI 服务（受熔断 / 限流 / 重试保护）。 */
    public Map<String, Object> upload(String path, String filename, Resource resource, String contentType) {
        try {
            Map<?, ?> raw = resilient(() -> post(path)
                    .contentType(MediaType.MULTIPART_FORM_DATA)
                    .bodyValue(Map.of("file", resource))
                    .retrieve()
                    .bodyToMono(Map.class)
                    .block(Duration.ofMinutes(2)));
            return raw == null ? Map.of() : new HashMap<>((Map<String, Object>) raw);
        } catch (Exception e) {
            throw new BusinessException(502, "上传 AI 服务失败：" + e.getMessage());
        }
    }

    public Mono<Void> deleteAsync(String path) {
        return webClient.delete().uri(path).retrieve().bodyToMono(Void.class);
    }

    private Map<String, Object> parse(String json) {
        try {
            return new com.fasterxml.jackson.databind.ObjectMapper().readValue(json, Map.class);
        } catch (Exception e) {
            return Map.of();
        }
    }
}
