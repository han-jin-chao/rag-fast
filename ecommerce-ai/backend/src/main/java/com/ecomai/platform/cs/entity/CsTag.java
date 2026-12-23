package com.ecomai.platform.cs.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/** AI 客服会话标签：同会话同名去重。 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("cs_tag")
public class CsTag extends BaseEntity {

    private Long conversationId;
    private String tagName;
    private Long createdBy;
}