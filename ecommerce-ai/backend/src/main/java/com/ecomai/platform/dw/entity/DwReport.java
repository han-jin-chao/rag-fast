package com.ecomai.platform.dw.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/** 数据中台报表定义。 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("dw_report")
public class DwReport extends BaseEntity {

    private String name;
    private String reportType;
    /** 指标编码，逗号分隔 */
    private String metricCodes;
    /** 图表类型：LINE / BAR 等 */
    private String chartType;
    private String configJson;
}