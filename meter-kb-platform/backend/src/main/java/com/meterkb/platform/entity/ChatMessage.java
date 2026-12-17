package com.meterkb.platform.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;
import lombok.EqualsAndHashCode;

/** 对话消息 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("chat_message")
public class ChatMessage extends BaseEntity {

    private Long conversationId;
    /** user / assistant */
    private String role;
    private String content;
    /** Agent 工具调用轨迹（JSON 数组：step/name/args/result），仅 assistant 消息 */
    private String trace;
}
