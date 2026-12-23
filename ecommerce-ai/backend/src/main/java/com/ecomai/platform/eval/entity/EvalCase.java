package com.ecomai.platform.eval.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/** 评测用例。score 采用 0-100 的本地规则打分。 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("eval_case")
public class EvalCase extends BaseEntity {

    private String groupName;
    private String question;
    /** 期望要点（关键词），可为空 */
    private String expected;
    private String expectDocs;
    /** 来源：manual / plan / chat */
    private String source;
    /** 是否启用：0 否 / 1 是 */
    private Integer enabled;
}
