package com.ecomai.platform.chat.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/** 对话会话。AI 侧 thread_id 由 userId + conversationId 计算，不单独落库。 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("chat_conversation")
public class ChatConversation extends BaseEntity {

    private Long userId;
    private String title;
    /** fast / deep */
    private String mode;
    /** 是否多 Agent 协作模式：0 否 / 1 是 */
    private Integer multi;
}
