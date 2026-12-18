package com.meterkb.platform.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;
import lombok.EqualsAndHashCode;

/**
 * 评测方案：把评测参数（模式 / 召回位 / 通过阈值 / 指标权重 / 用例范围）
 * 沉淀为可复用方案，避免每次发起都从零配置。
 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("eval_plan")
public class EvalPlan extends BaseEntity {

    private String name;
    /** fast / deep / auto */
    private String mode;
    /** 检索指标截止位 k */
    private Integer k;
    /** 限定分组，空为全部分组 */
    private String groupName;
    /** 通过率阈值（0-1） */
    private Double passThreshold;
    /** 指标权重 JSON */
    private String weightsJson;
    /** 方案绑定的用例 id 列表 JSON */
    private String caseIdsJson;
    private Long createdBy;
}
