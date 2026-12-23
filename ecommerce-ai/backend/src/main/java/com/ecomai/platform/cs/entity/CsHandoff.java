package com.ecomai.platform.cs.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

import java.time.LocalDateTime;

/** AI 客服人工接管工单。status：QUEUED / ACCEPTED / FINISHED / ABANDONED。 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("cs_handoff")
public class CsHandoff extends BaseEntity {

    private Long conversationId;
    private Long userId;
    private String reason;
    /** QUEUED / ACCEPTED / FINISHED / ABANDONED */
    private String status;
    /** 队列优先级：0 紧急 / 1 普通，越小越优先 */
    private Integer queueLevel;
    private Long agentId;
    private String agentName;
    private LocalDateTime acceptTime;
    private LocalDateTime endTime;
}