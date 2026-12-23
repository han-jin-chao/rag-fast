package com.ecomai.platform.kb.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/** 知识库文件。file_path 为后端落盘路径（UUID 文件名），file_name 为原始文件名。 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("kb_file")
public class KbFile extends BaseEntity {

    private Long userId;
    private String fileName;
    /** 扩展名，如 pdf / docx / xlsx / txt */
    private String fileType;
    private Long fileSize;
    private String filePath;
    /** PENDING / APPROVED / REJECTED / INGESTED */
    private String status;
    private String remark;
}
