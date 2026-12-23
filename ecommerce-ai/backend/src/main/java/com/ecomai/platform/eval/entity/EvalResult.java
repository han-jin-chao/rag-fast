package com.ecomai.platform.eval.entity;

import com.baomidou.mybatisplus.annotation.FieldFill;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.time.LocalDateTime;

/** 评测结果明细。表无 deleted，故不继承 BaseEntity。 */
@Data
@TableName("eval_result")
public class EvalResult {

    @TableId(type = IdType.AUTO)
    private Long id;

    private Long runId;
    private Long caseId;
    private String question;
    private String answer;
    /** 本地规则打分 0-100 */
    private Float score;
    /** 是否通过：0 否 / 1 是 */
    private Integer passed;
    /** 人工评分 0-100，可空 */
    private Float manualScore;

    @TableField(fill = FieldFill.INSERT)
    private LocalDateTime createTime;

    @TableField(fill = FieldFill.INSERT_UPDATE)
    private LocalDateTime updateTime;
}
