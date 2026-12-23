package com.ecomai.platform.cluster.entity;

import com.baomidou.mybatisplus.annotation.FieldFill;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.time.LocalDateTime;

/** Agent 集群调用日志。表无 deleted/update_time，故不继承 BaseEntity。 */
@Data
@TableName("cluster_call_log")
public class ClusterCallLog {

    @TableId(type = IdType.AUTO)
    private Long id;

    private String routeKey;
    private String task;
    private String nodeCode;
    private String agentRole;
    private String strategy;
    /** 是否成功：0 否 / 1 是 */
    private Integer success;
    private Long latencyMs;
    private String errorMsg;

    @TableField(fill = FieldFill.INSERT)
    private LocalDateTime createTime;
}