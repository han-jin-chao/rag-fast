package com.ecomai.platform.cluster.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

import java.time.LocalDateTime;

/** Agent 集群节点。 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("cluster_node")
public class ClusterNode extends BaseEntity {

    private String nodeCode;
    private String nodeName;
    private String agentRole;
    private String endpoint;
    private String version;
    private Integer weight;
    /** UP / DOWN / DRAINING */
    private String status;
    private LocalDateTime lastHeartbeat;
    private String toolNames;
    private String tags;
}