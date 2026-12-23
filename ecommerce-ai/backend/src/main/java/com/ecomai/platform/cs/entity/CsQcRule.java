package com.ecomai.platform.cs.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/** AI 客服质检规则：keywords 逗号分隔做包含匹配。 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("cs_qc_rule")
public class CsQcRule extends BaseEntity {

    private String name;
    /** 规则类型，如 KEYWORD */
    private String ruleType;
    /** 关键词，逗号分隔 */
    private String keywords;
    /** 命中扣分 */
    private Double score;
    /** 是否启用：1 是 0 否 */
    private Integer enabled;
}