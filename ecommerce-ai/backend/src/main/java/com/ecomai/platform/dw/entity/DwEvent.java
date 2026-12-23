package com.ecomai.platform.dw.entity;

import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableName;
import com.ecomai.platform.common.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

import java.time.LocalDateTime;

/** 数据中台埋点事件流水。dw_event 无 update_time 列，故屏蔽父类 updateTime。 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("dw_event")
public class DwEvent extends BaseEntity {

    private String eventName;
    private Long userId;
    private String sessionId;
    private String channel;
    /** 事件属性 JSON */
    private String propsJson;
    private LocalDateTime eventTime;

    @TableField(exist = false)
    private LocalDateTime updateTime;
}