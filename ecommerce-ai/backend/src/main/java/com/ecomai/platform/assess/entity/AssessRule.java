package com.ecomai.platform.assess.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/** 销售考核规则：指标口径、计分方式、红线配置。 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("assess_rule")
public class AssessRule extends BaseEntity {

    private String name;
    private String metricCode;
    /** LINEAR / TIERED 等 */
    private String ruleType;
    /** JSON 配置，如 {"tiers":[{"min":90,"factor":1.5}]} */
    private String configJson;
    /** 是否红线规则：1 是 0 否 */
    private Integer redLine;
    /** 是否启用：1 是 0 否 */
    private Integer enabled;
}
