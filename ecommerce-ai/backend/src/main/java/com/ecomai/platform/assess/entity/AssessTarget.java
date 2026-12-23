package com.ecomai.platform.assess.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/** 销售考核目标：某周期内某用户某指标的目标值/实际值/权重。 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("assess_target")
public class AssessTarget extends BaseEntity {

    private Long periodId;
    private Long userId;
    private String metricCode;
    private String metricName;
    private Double targetValue;
    private Double actualValue;
    private Double weight;
    private String unit;
}
