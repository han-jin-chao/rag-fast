package com.meterkb.platform.device.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.meterkb.platform.entity.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/**
 * 设备测试步骤结果：每个步骤的请求/响应报文与判定。
 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("device_test_step_result")
public class DeviceTestStepResult extends BaseEntity {

    private Long runId;
    private Integer stepIndex;
    private String stepName;
    private String requestHex;
    private String responseHex;
    /** 1 通过 / 0 失败 / null 未执行 */
    private Integer passed;
    private Long latencyMs;
    private String message;
}
