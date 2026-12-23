package com.ecomai.platform.chat.entity;

import com.baomidou.mybatisplus.annotation.FieldFill;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.time.LocalDateTime;

/** 对话消息。表无 deleted 字段，故不继承 BaseEntity。 */
@Data
@TableName("chat_message")
public class ChatMessage {

    @TableId(type = IdType.AUTO)
    private Long id;

    private Long conversationId;
    private Long userId;
    /** user / assistant */
    private String role;
    private String content;
    /** 工具 / 多 Agent 事件轨迹（JSON 数组），仅 assistant 消息 */
    private String trace;
    private String mode;
    private Integer multi;

    @TableField(fill = FieldFill.INSERT)
    private LocalDateTime createTime;

    @TableField(fill = FieldFill.INSERT_UPDATE)
    private LocalDateTime updateTime;
}
