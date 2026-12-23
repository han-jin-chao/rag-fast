package com.ecomai.platform.eval.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/** 评测运行：status = RUNNING / SUCCESS / FAILED。 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("eval_run")
public class EvalRun extends BaseEntity {

    private Long planId;
    private String mode;
    private String status;
    private Integer total;
    private Integer passed;
    private Float avgScore;
}
