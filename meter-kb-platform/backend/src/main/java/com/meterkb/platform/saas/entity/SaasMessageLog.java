package com.meterkb.platform.saas.entity;

import com.meterkb.platform.entity.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/**
 * SaaS 消息推送记录：用于审计、排障与成功率统计。
 */
@Data
@EqualsAndHashCode(callSuper = true)
public class SaasMessageLog extends BaseEntity {

    private Long integrationId;

    private String integrationName;

    private String provider;

    /** 推送场景：DEVICE_ALARM / DEVICE_REPORT / ANALYSIS / MANUAL */
    private String scene;

    private String title;

    private String content;

    /** SUCCESS / FAILED */
    private String status;

    private Long costMs;

    /** 渠道返回内容摘要 */
    private String response;

    private String errorMsg;
}
