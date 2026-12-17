package com.meterkb.platform.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;
import lombok.EqualsAndHashCode;

/**
 * 知识库文件：上传 → 待审核 → 通过/驳回 → 入库完成。
 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("kb_file")
public class KbFile extends BaseEntity {

    /** 状态常量 */
    public static final String PENDING = "PENDING";
    public static final String APPROVED = "APPROVED";
    public static final String REJECTED = "REJECTED";
    public static final String INGESTED = "INGESTED";

    /** 原始文件名，也是向量库中的 file_name（入库去重键） */
    private String fileName;
    /** 上传目录中的 uuid 文件名 */
    private String storedName;
    private String filePath;
    private Long fileSize;
    private Long uploaderId;
    private String status;
    private Long auditorId;
    private String auditRemark;
    private java.time.LocalDateTime auditTime;
    /** 是否已写入向量库 */
    private Integer ingested;
}
