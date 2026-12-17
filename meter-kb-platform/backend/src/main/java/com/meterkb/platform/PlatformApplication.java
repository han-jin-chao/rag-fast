package com.meterkb.platform;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.context.properties.ConfigurationPropertiesScan;
import org.springframework.scheduling.annotation.EnableAsync;

/**
 * 电表知识库企业级平台后端入口。
 *
 * 分层：controller → service → mapper(MyBatis-Plus) → SQL Server；
 * AI 能力经 ai-service(FastAPI) 桥接，Redis 承担 token / 限流 / 分布式锁。
 */
@EnableAsync
@ConfigurationPropertiesScan
@SpringBootApplication
public class PlatformApplication {

    public static void main(String[] args) {
        SpringApplication.run(PlatformApplication.class, args);
    }
}
