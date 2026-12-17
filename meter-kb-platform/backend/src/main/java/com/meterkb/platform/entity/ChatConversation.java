package com.meterkb.platform.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;
import lombok.EqualsAndHashCode;

/** 对话会话：一个会话对应 AI 侧一个 thread_id（即一份独立记忆） */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("chat_conversation")
public class ChatConversation extends BaseEntity {

    private Long userId;
    /** AI 侧记忆隔离 id，删除会话时据此删除工作记忆 + 归档 */
    private String threadId;
    private String title;
    /** fast 快速模式 / deep 深度模式 */
    private String mode;
}
