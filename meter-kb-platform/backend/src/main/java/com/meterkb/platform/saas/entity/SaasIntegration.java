package com.meterkb.platform.saas.entity;

import com.meterkb.platform.entity.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

import java.time.LocalDateTime;

/**
 * SaaS 集成渠道：飞书 / 企业微信 / 钉钉 / 通用 Webhook。
 */
@Data
@EqualsAndHashCode(callSuper = true)
public class SaasIntegration extends BaseEntity {

    /** 渠道名称，如「飞书-设备告警群」 */
    private String name;

    /** 渠道类型：FEISHU / WECHAT_WORK / DINGTALK / GENERIC */
    private String provider;

    /** 开放平台域名，飞书默认 https://open.feishu.cn，Lark 国际版可改 */
    private String baseUrl;

    /** 自定义机器人 Webhook 地址（飞书/企微/钉钉） */
    private String webhookUrl;

    /** 应用 App ID（飞书应用机器人） */
    private String appId;

    /** 应用 App Secret（飞书应用机器人） */
    private String appSecret;

    /** 机器人加签密钥（飞书/钉钉） */
    private String secret;

    /** 消息接收标识：群 chat_id / open_id / 邮箱 */
    private String receiveId;

    /** 是否启用：1 启用 / 0 停用 */
    private Integer enabled;

    /** 连通状态：ONLINE / OFFLINE / UNVERIFIED */
    private String status;

    /** 最近一次连通性验证时间 */
    private LocalDateTime lastVerifiedAt;

    private String remark;
}
