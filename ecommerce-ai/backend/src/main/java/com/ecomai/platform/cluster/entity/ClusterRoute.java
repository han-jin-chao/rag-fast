package com.ecomai.platform.cluster.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/** Agent 集群路由规则。 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("cluster_route")
public class ClusterRoute extends BaseEntity {

    private String routeKey;
    /** ROUND_ROBIN / WEIGHTED_RANDOM / LEAST_USED */
    private String strategy;
    /** 是否启用回退：0 否 / 1 是 */
    private Integer enableFallback;
    private String fallbackRole;
    /** 是否启用：0 否 / 1 是 */
    private Integer enabled;
}