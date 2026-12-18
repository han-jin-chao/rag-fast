package com.meterkb.platform.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;
import lombok.EqualsAndHashCode;

/**
 * 对话评测轨迹：评测模式开启时自动记录每轮问答，可一键沉淀为回归用例。
 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("chat_eval_trace")
public class ChatEvalTrace extends BaseEntity {

    private String conversationId;
    private Long messageId;
    private String question;
    private String answer;
    /** 来源文件名列表 JSON */
    private String sourcesJson;
    /** 该轮使用的对话模式 */
    private String mode;
    private Long latencyMs;
    /** 是否已沉淀为用例 */
    private Integer promoted;
    private Long userId;
    private String username;
}
