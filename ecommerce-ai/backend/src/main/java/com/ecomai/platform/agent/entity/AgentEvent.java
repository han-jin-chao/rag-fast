package com.ecomai.platform.agent.entity;

import com.baomidou.mybatisplus.annotation.FieldFill;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.time.LocalDateTime;

/** 多 Agent 协作事件流水。表无 deleted，故不继承 BaseEntity。 */
@Data
@TableName("agent_event")
public class AgentEvent {

    @TableId(type = IdType.AUTO)
    private Long id;

    private String runId;
    private Integer seq;
    /** event / token / tool / done / error */
    private String eventType;
    private String node;
    /** 事件原始 JSON */
    private String payload;

    @TableField(fill = FieldFill.INSERT)
    private LocalDateTime createTime;
}
