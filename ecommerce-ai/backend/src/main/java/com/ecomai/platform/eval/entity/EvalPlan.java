package com.ecomai.platform.eval.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/** 评测方案：绑定一组用例（group_name）与检索参数。 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("eval_plan")
public class EvalPlan extends BaseEntity {

    private String name;
    private String mode;
    private Integer topK;
    private Integer enabled;
}
