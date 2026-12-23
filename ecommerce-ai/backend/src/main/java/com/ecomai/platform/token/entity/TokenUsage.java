package com.ecomai.platform.token.entity;

import com.baomidou.mybatisplus.annotation.FieldFill;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.time.LocalDateTime;

/** Token 用量流水。表无 deleted，故不继承 BaseEntity。 */
@Data
@TableName("token_usage")
public class TokenUsage {

    @TableId(type = IdType.AUTO)
    private Long id;

    private Long userId;
    private String scene;
    private String mode;
    private String model;
    private Long inputTokens;
    private Long outputTokens;
    private Long latencyMs;
    /** 是否命中缓存：0 否 / 1 是 */
    private Integer cacheHit;

    @TableField(fill = FieldFill.INSERT)
    private LocalDateTime createTime;

    @TableField(fill = FieldFill.INSERT_UPDATE)
    private LocalDateTime updateTime;
}
