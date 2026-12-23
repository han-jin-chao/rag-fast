package com.ecomai.platform.cs.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/** AI 客服满意度评价：同会话仅一条，重复提交覆盖。 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("cs_satisfaction")
public class CsSatisfaction extends BaseEntity {

    private Long conversationId;
    private Long userId;
    /** 评分：1-5 */
    private Integer score;
    private String tag;
    private String comment;
}