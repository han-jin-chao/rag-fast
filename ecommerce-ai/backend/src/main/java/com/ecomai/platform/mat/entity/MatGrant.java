package com.ecomai.platform.mat.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

import java.time.LocalDateTime;

/** 素材授权：把素材授予用户/部门/全员，可设过期时间。 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("mat_grant")
public class MatGrant extends BaseEntity {

    private Long assetId;
    /** USER / DEPT / ALL */
    private String granteeType;
    private Long granteeId;
    /** 权限，默认 VIEW */
    private String permission;
    private LocalDateTime expireTime;
}