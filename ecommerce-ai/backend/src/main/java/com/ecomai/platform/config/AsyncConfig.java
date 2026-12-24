package com.ecomai.platform.config;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.concurrent.ThreadPoolTaskExecutor;
import org.springframework.web.reactive.function.client.WebClient;

import java.util.concurrent.Executor;

@Configuration
public class AsyncConfig {

    @Bean
    public WebClient webClient(AppProperties props) {
        WebClient.Builder builder = WebClient.builder().baseUrl(props.getAiBaseUrl());
        String internalToken = props.getAiInternalToken();
        if (internalToken != null && !internalToken.isBlank()) {
            // AI 服务内部鉴权：携带共享密钥，避免被 401 拦截
            builder.defaultHeader("X-Internal-Token", internalToken);
        }
        return builder.build();
    }

    @Bean(name = "taskExecutor")
    public Executor taskExecutor() {
        ThreadPoolTaskExecutor executor = new ThreadPoolTaskExecutor();
        executor.setCorePoolSize(4);
        executor.setMaxPoolSize(16);
        executor.setQueueCapacity(200);
        executor.setThreadNamePrefix("ecom-async-");
        executor.initialize();
        return executor;
    }
}
