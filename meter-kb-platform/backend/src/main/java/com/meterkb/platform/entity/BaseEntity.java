package com.meterkb.platform.entity;

import com.baomidou.mybatisplus.annotation.FieldFill;
import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableLogic;
import lombok.Data;

import java.time.LocalDateTime;

/**
 * 实体公共字段：主键、逻辑删除标记、创建/更新时间（由 MyBatis-Plus 自动填充）。
 */
@Data
public abstract class BaseEntity {

    /** SQL Server IDENTITY 自增主键 */
    @TableId(type = IdType.AUTO)
    private Long id;

    /** 0 正常 / 1 已删除，查询时 MP 自动追加 deleted = 0 */
    @TableLogic
    private Integer deleted;

    @TableField(fill = FieldFill.INSERT)
    private LocalDateTime createTime;

    @TableField(fill = FieldFill.INSERT_UPDATE)
    private LocalDateTime updateTime;
}
