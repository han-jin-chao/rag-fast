package com.meterkb.platform.device.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.meterkb.platform.entity.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

import java.time.LocalDateTime;

/**
 * 设备测试执行批次：一次方案运行的汇总结果。
 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("device_test_run")
public class DeviceTestRun extends BaseEntity {

    private Long planId;
    private String planName;
    /** RUNNING / DONE / FAILED / STOPPED */
    private String status;
    private Integer total;
    private Integer passed;
    private Integer failed;
    private String errorMsg;
    private LocalDateTime startedAt;
    private LocalDateTime endedAt;
}
