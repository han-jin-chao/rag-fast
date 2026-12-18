package com.meterkb.platform.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;
import lombok.EqualsAndHashCode;

/**
 * 评测批次：一次批量评测任务的聚合结果。
 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("eval_run")
public class EvalRun extends BaseEntity {

    public static final String RUNNING = "RUNNING";
    public static final String DONE = "DONE";
    public static final String FAILED = "FAILED";

    private String name;
    /** RUNNING / DONE / FAILED */
    private String status;
    /** fast / deep */
    private String mode;
    /** 检索指标截止位 k */
    private Integer k;
    private Integer caseCount;
    private Integer passCount;
    private Double passRate;
    private Double avgRecall;
    private Double avgPrecision;
    private Double avgMrr;
    private Double avgBleu;
    private Double avgRouge;
    private Double avgCitation;
    private Double avgHallucination;
    /** 完整聚合 JSON（含分组统计） */
    private String metricsJson;
    private String errorMsg;
    private Long createdBy;
    /** 关联的评测方案（临时发起时为空） */
    private Long planId;
    private String planName;
}
