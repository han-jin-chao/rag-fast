package com.meterkb.platform.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;
import lombok.EqualsAndHashCode;

/**
 * 评测结果：某批次中单条用例的检索 / 生成指标 + 人工评分。
 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("eval_result")
public class EvalResult extends BaseEntity {

    private Long runId;
    private Long caseId;
    private String groupName;
    private String question;
    private String expectedAnswer;
    private String expectedDocs;
    /** 实际召回文档（逗号分隔，按相关性排序） */
    private String rankedDocs;
    private String answer;
    private Double recallAtK;
    private Double precisionAtK;
    private Double mrr;
    private Double hitAtK;
    private Double citationAccuracy;
    private Double hallucinationRate;
    /** 未被检索上下文支撑的句子（疑似幻觉），换行分隔 */
    private String unsupported;
    private Double bleu;
    private Double rougeL;
    /** 自动规则是否通过：1 通过 / 0 不通过 */
    private Integer passed;
    private String failReason;
    private String errorMsg;
    private Long latencyMs;

    // ---- 人工评测 ----
    /** 人工评分 1-5 */
    private Integer manualScore;
    /** 人工标注错误类型：幻觉/召回错误/上下文丢失/答案正确... */
    private String manualErrorType;
    private String manualComment;
}
