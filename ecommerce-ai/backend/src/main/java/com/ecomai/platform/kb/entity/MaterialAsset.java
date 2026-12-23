package com.ecomai.platform.kb.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/** 材料资产：沉淀入库后的资料条目（标题、分类、正文、来源文件）。 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("material_asset")
public class MaterialAsset extends BaseEntity {

    private String title;
    private String category;
    private String content;
    private String sourceFile;
    /** ACTIVE / DISABLED */
    private String status;
}
