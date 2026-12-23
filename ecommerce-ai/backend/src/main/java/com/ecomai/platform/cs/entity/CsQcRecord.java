package com.ecomai.platform.cs.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/** AI 客服质检命中记录。status：PENDING / CONFIRMED / IGNORED。 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("cs_qc_record")
public class CsQcRecord extends BaseEntity {

    private Long conversationId;
    private Long messageId;
    private Long ruleId;
    private String ruleName;
    /** 命中内容，最多截 120 字 */
    private String hitContent;
    /** 命中扣分 */
    private Double deductScore;
    /** PENDING / CONFIRMED / IGNORED */
    private String status;
    private Long reviewedBy;
}