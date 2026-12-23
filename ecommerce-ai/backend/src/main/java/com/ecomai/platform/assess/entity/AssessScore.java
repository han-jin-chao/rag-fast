package com.ecomai.platform.assess.entity;

import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/** 销售考核评分：某周期内某用户某维度得分，finalScore 为用户加权总分。 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("assess_score")
public class AssessScore extends BaseEntity {

    private Long periodId;
    private Long userId;
    private String dimension;
    private Double score;
    private Double weight;
    private Double finalScore;
    private Integer rankNo;
    private Long gradedBy;
    private String remark;

    /** 非表字段：是否触发红线，仅用于返回标记。 */
    @TableField(exist = false)
    private Boolean redLine;
}
