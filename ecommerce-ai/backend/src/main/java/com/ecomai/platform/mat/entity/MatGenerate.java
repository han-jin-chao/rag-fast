package com.ecomai.platform.mat.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/** 素材 AI 生成记录：文案/规格/话术。 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("mat_generate")
public class MatGenerate extends BaseEntity {

    private Long assetId;
    private String prompt;
    /** COPY 文案 / SPEC 规格说明 / SCRIPT 话术 */
    private String genType;
    private String model;
    private Long userId;
    /** SUCCESS / FAILED */
    private String status;
    private String resultText;
}