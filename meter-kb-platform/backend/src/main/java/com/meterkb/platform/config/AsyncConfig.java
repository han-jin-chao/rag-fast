package com.meterkb.platform.config;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.annotation.AsyncConfigurer;
import org.springframework.scheduling.concurrent.ThreadPoolTaskExecutor;
import org.springframework.web.reactive.function.client.WebClient;

import java.util.concurrent.Executor;
import java.util.concurrent.ThreadPoolExecutor;

/**
 * WebClient（调用 AI 服务）+ 异步线程池（入库任务、操作日志）。
 */
@Configuration
public class AsyncConfig implements AsyncConfigurer {

    @Bean
    public WebClient webClient(AppProperties props) {
        WebClient.Builder builder = WebClient.builder().baseUrl(props.getAiBaseUrl());
        String token = props.getAiInternalToken();
        if (token != null && !token.isBlank()) {
            builder.defaultHeader("X-Internal-Token", token);
        }
        return builder.build();
    }

    /** 通用异步线程池：核心 4、最大 8、队列 200，满了由调用线程自己执行（不丢任务） */
    @Bean("taskExecutor")
    public ThreadPoolTaskExecutor taskExecutor() {
        ThreadPoolTaskExecutor executor = new ThreadPoolTaskExecutor();
        executor.setCorePoolSize(4);
        executor.setMaxPoolSize(8);
        executor.setQueueCapacity(200);
        executor.setThreadNamePrefix("platform-async-");
        executor.setRejectedExecutionHandler(new ThreadPoolExecutor.CallerRunsPolicy());
        executor.initialize();
        return executor;
    }

    /** 设备测试方案执行线程池：串行执行，避免多方案抢占同一串口 */
    @Bean("deviceExecutor")
    public ThreadPoolTaskExecutor deviceExecutor() {
        ThreadPoolTaskExecutor executor = new ThreadPoolTaskExecutor();
        executor.setCorePoolSize(2);
        executor.setMaxPoolSize(2);
        executor.setQueueCapacity(100);
        executor.setThreadNamePrefix("device-run-");
        executor.setRejectedExecutionHandler(new ThreadPoolExecutor.CallerRunsPolicy());
        executor.initialize();
        return executor;
    }

    @Override
    public Executor getAsyncExecutor() {
        return taskExecutor();
    }
}
