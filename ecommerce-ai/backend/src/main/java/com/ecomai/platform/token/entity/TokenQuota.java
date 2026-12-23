package com.ecomai.platform.token.entity;

import com.baomidou.mybatisplus.annotation.FieldFill;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.time.LocalDateTime;

/** 用户 Token 配额。表无 deleted，故不继承 BaseEntity。 */
@Data
@TableName("token_quota")
public class TokenQuota {

    @TableId(type = IdType.AUTO)
    private Long id;

    private Long userId;
    private Long quota;
    private Long used;

    @TableField(fill = FieldFill.INSERT)
    private LocalDateTime createTime;

    @TableField(fill = FieldFill.INSERT_UPDATE)
    private LocalDateTime updateTime;
}
