package com.ecomai.platform.config;

import lombok.Data;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.stereotype.Component;

@Data
@Component
@ConfigurationProperties(prefix = "app")
public class AppProperties {

    private String aiBaseUrl = "http://localhost:8002";
    private String aiInternalToken = "dev-internal-token-change-me";
    private String uploadDir = "../ecom-uploads";
    private String docsDir = "../ecommerce-ai/data/docs";
    private String jwtSecret = "ecom-ai-platform-secret-key-please-change-in-prod-0123456789";
    private long jwtExpireHours = 24;

    public String uploadDir() {
        return uploadDir;
    }

    public String docsDir() {
        return docsDir;
    }
}
