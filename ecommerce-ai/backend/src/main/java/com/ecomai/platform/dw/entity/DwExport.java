package com.ecomai.platform.dw.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/** 数据中台报表导出记录。 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("dw_export")
public class DwExport extends BaseEntity {

    private Long reportId;
    private Long userId;
    private String fileName;
    private String filePath;
    private Integer rowCount;
    /** RUNNING / SUCCESS / FAILED */
    private String status;
}