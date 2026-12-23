package com.ecomai.platform.assess.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

import java.time.LocalDate;

/** 销售考核周期。 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("assess_period")
public class AssessPeriod extends BaseEntity {

    private String name;
    private LocalDate startDate;
    private LocalDate endDate;
    /** OPEN / CLOSED */
    private String status;
}
