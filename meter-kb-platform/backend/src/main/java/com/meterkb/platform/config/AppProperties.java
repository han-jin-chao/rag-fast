package com.meterkb.platform.config;

import lombok.Data;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.stereotype.Component;

/**
 * 业务自定义配置（对应 application.yml 的 app 节点）。
 */
@Data
@Component
@ConfigurationProperties(prefix = "app")
public class AppProperties {

    /** AI 桥接服务地址 */
    private String aiBaseUrl;
    /** 调用 AI 服务的内部共享密钥（对应 AI_INTERNAL_TOKEN，空则不发送） */
    private String aiInternalToken;
    /** 上传文件保存目录 */
    private String uploadDir;
    /** 知识库文档目录（审核通过后复制到这里，供增量入库扫描） */
    private String docsDir;
    /** JWT 签名密钥 */
    private String jwtSecret;
    /** token 有效期（小时） */
    private int jwtExpireHours;
}
