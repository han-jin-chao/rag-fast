package com.ecomai.platform.mat.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/** 素材标签：全局标签字典（tag_name 唯一）。 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("mat_tag")
public class MatTag extends BaseEntity {

    private String tagName;
    /** 标签类型，如 CATEGORY / SCENE / INDUSTRY */
    private String tagType;
}