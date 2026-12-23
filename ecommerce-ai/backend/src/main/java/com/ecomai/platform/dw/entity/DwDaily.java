package com.ecomai.platform.dw.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

import java.time.LocalDate;

/** 数据中台每日聚合结果：同日期 + 指标 + 维度 + 维度值唯一覆盖。 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("dw_daily")
public class DwDaily extends BaseEntity {

    private LocalDate statDate;
    private String metricCode;
    /** 维度名，如 channel */
    private String dimension;
    private String dimValue;
    private Double metricValue;
}