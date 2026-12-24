package com.ecomai.platform.config;

import com.ecomai.platform.common.BusinessException;
import io.github.resilience4j.circuitbreaker.CircuitBreaker;
import io.github.resilience4j.circuitbreaker.CircuitBreakerConfig;
import io.github.resilience4j.core.IntervalFunction;
import io.github.resilience4j.ratelimiter.RateLimiter;
import io.github.resilience4j.ratelimiter.RateLimiterConfig;
import io.github.resilience4j.retry.Retry;
import io.github.resilience4j.retry.RetryConfig;
import io.github.resilience4j.timelimiter.TimeLimiter;
import io.github.resilience4j.timelimiter.TimeLimiterConfig;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.web.reactive.function.client.WebClientRequestException;
import org.springframework.web.reactive.function.client.WebClientResponseException;

import java.io.IOException;
import java.time.Duration;

/**
 * AI 服务出口的弹性配置（Resilience4j）：熔断 + 限流 + 超时 + 重试。
 *
 * 实例名常量供 {@link com.ecomai.platform.service.AiClient} 按名注入，
 * 由 AiClient 在 WebClient 调用处用 Decorators 组合装饰，避免依赖 AOP 注解生效顺序。
 */
@Configuration
public class ResilienceConfig {

    /** 熔断器实例名：AI 服务调用 */
    public static final String CB_AI_CLIENT = "aiClientCircuitBreaker";
    /** 限流器实例名：AI 服务调用 */
    public static final String RL_AI_CLIENT = "aiClientRateLimiter";
    /** 超时控制器实例名：AI 服务调用（供 @TimeLimiter / withTimeLimiter 使用） */
    public static final String TL_AI_CLIENT = "aiClientTimeLimiter";
    /** 重试器实例名：AI 服务调用 */
    public static final String RETRY_AI_CLIENT = "aiClientRetry";

    /**
     * 熔断器：失败率 50% 或慢调用比例 70%（慢调用阈值 10s）触发打开，打开后等待 10s 转半开。
     * 半开状态放行 5 次调用用于探测，探测期间自动转回。
     */
    @Bean(name = CB_AI_CLIENT)
    public CircuitBreaker aiClientCircuitBreaker() {
        CircuitBreakerConfig config = CircuitBreakerConfig.custom()
                .slidingWindowType(CircuitBreakerConfig.SlidingWindowType.COUNT_BASED)
                .slidingWindowSize(20)
                .minimumNumberOfCalls(10)
                .failureRateThreshold(50)
                .slowCallRateThreshold(70)
                .slowCallDurationThreshold(Duration.ofSeconds(10))
                .waitDurationInOpenState(Duration.ofSeconds(10))
                .permittedNumberOfCallsInHalfOpenState(5)
                .automaticTransitionFromOpenToHalfOpenEnabled(true)
                .build();
        return CircuitBreaker.of(CB_AI_CLIENT, config);
    }

    /** 限流器：20 次/秒，无等待时间，超限立即快速失败（RequestNotPermitted）。 */
    @Bean(name = RL_AI_CLIENT)
    public RateLimiter aiClientRateLimiter() {
        RateLimiterConfig config = RateLimiterConfig.custom()
                .limitForPeriod(20)
                .limitRefreshPeriod(Duration.ofSeconds(1))
                .timeoutDuration(Duration.ZERO)
                .build();
        return RateLimiter.of(RL_AI_CLIENT, config);
    }

    /** 超时控制器：60s，用于异步 / 响应式调用的超时兜底。 */
    @Bean(name = TL_AI_CLIENT)
    public TimeLimiter aiClientTimeLimiter() {
        TimeLimiterConfig config = TimeLimiterConfig.custom()
                .timeoutDuration(Duration.ofSeconds(60))
                .cancelRunningFuture(true)
                .build();
        return TimeLimiter.of(TL_AI_CLIENT, config);
    }

    /** 重试器：最多 3 次尝试（首次 + 2 次重试），指数退避 500ms → 1s，上限 5s。 */
    @Bean(name = RETRY_AI_CLIENT)
    public Retry aiClientRetry() {
        RetryConfig config = RetryConfig.custom()
                .maxAttempts(3)
                .intervalFunction(IntervalFunction.ofExponentialBackoff(
                        Duration.ofMillis(500), 2.0, Duration.ofSeconds(5)))
                .retryExceptionPredicate(ResilienceConfig::isRetryable)
                .build();
        return Retry.of(RETRY_AI_CLIENT, config);
    }

    /** 仅对可恢复的上游故障重试：连接类异常、5xx / 429 响应、以及包装后的 5xx 业务异常。 */
    private static boolean isRetryable(Throwable throwable) {
        if (throwable instanceof WebClientRequestException || throwable instanceof IOException) {
            return true;
        }
        if (throwable instanceof WebClientResponseException response) {
            return response.getStatusCode().is5xxServerError() || response.getStatusCode().value() == 429;
        }
        return throwable instanceof BusinessException business && business.getCode() >= 500;
    }
}