package com.ecomai.platform.dw.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/** 数据中台指标定义：metric_code 唯一，source_type=TRACK 时按事件预聚合。 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("dw_metric")
public class DwMetric extends BaseEntity {

    private String metricCode;
    private String metricName;
    private String category;
    private String unit;
    /** 口径说明 */
    private String caliber;
    /** TRACK / DB / API 等来源类型 */
    private String sourceType;
    /** 来源引用，TRACK 时可为事件名 */
    private String sourceRef;
    /** 聚合方式：COUNT / SUM / AVG 等 */
    private String aggregate;
    /** 1 启用 / 0 停用 */
    private Integer enabled;
}