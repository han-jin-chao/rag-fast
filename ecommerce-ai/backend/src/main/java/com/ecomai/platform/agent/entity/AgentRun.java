package com.ecomai.platform.agent.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/** 多 Agent 协作运行记录。run_id 为后端生成的 UUID，供前端轮询。 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("agent_run")
public class AgentRun extends BaseEntity {

    private String runId;
    private Long userId;
    private String task;
    /** fast / deep */
    private String mode;
    /** RUNNING / SUCCESS / FAILED */
    private String status;
    private String answer;
    private Float score;
    private Long durationMs;
}
