package com.ecomai.platform.mat.entity;

import com.baomidou.mybatisplus.annotation.FieldFill;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.time.LocalDateTime;

/** 素材-标签关联。表无 deleted/update_time，故不继承 BaseEntity（同 AgentEvent 处理）。 */
@Data
@TableName("mat_asset_tag")
public class MatAssetTag {

    @TableId(type = IdType.AUTO)
    private Long id;

    private Long assetId;
    private Long tagId;

    @TableField(fill = FieldFill.INSERT)
    private LocalDateTime createTime;
}