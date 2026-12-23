package com.ecomai.platform.catalog.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/** 商品/材料/销售记录同步日志：每次调用 AI 目录服务后落库，便于排查同步结果。 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("product_sync_log")
public class ProductSyncLog extends BaseEntity {

    private String model;
    /** PRODUCT / MATERIAL / SALES */
    private String action;
    private String detail;
    /** AI / MANUAL */
    private String source;
}
