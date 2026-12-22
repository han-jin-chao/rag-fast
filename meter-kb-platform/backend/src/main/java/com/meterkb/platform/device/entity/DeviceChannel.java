package com.meterkb.platform.device.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.meterkb.platform.entity.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/**
 * 设备通道：报文收发的物理/虚拟通道（串口或内置模拟器）。
 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("device_channel")
public class DeviceChannel extends BaseEntity {

    /** 通道名称 */
    private String name;
    /** 关联协议 */
    private Long protocolId;
    /** 端口：COM3 / SIMULATOR（内置模拟器，无硬件时用于演示） */
    private String port;
    private Integer baudRate;
    private Integer dataBits;
    private Integer stopBits;
    /** 校验位：NONE / EVEN / ODD */
    private String parity;
    private Integer timeoutMs;
    /** 0 关闭 / 1 打开 */
    private Integer status;
    /** 是否内置模拟通道 */
    private Integer simulated;
}
