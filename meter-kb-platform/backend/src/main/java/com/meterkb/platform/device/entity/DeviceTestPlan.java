package com.meterkb.platform.device.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.meterkb.platform.entity.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/**
 * 设备测试方案：一组按序执行的发送报文步骤（可视化编排后沉淀为可复用方案）。
 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("device_test_plan")
public class DeviceTestPlan extends BaseEntity {

    private String name;
    private Long protocolId;
    private Long channelId;
    /** 步骤 JSON 数组：[{name, params, waitMs, retry, timeoutMs, assert:[...]}] */
    private String steps;
    private Integer stepCount;
    private String remark;
}
