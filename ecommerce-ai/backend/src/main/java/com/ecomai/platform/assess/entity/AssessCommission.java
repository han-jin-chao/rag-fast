package com.ecomai.platform.assess.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/** 销售提成：按绩效系数计算的提成记录。 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("assess_commission")
public class AssessCommission extends BaseEntity {

    private Long periodId;
    private Long userId;
    private Double baseAmount;
    private Double perfFactor;
    private Double commission;
    /** DRAFT / SETTLED */
    private String status;
}
