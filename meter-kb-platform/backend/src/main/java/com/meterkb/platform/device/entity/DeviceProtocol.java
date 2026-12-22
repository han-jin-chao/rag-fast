package com.meterkb.platform.device.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import com.meterkb.platform.entity.BaseEntity;
import lombok.Data;
import lombok.EqualsAndHashCode;

/**
 * 设备协议：由设备说明书解析出的帧结构定义（请求帧 / 响应帧字段、字节序、校验方式）。
 */
@Data
@EqualsAndHashCode(callSuper = true)
@TableName("device_protocol")
public class DeviceProtocol extends BaseEntity {

    /** 协议名称，例如「Modbus RTU 读保持寄存器」 */
    private String name;
    /** 来源设备说明书文件名 */
    private String docName;
    /** 传输方式：SERIAL / TCP */
    private String transport;
    /** 帧结构定义 JSON（FrameCodec.Spec） */
    private String spec;
    /** 状态：DRAFT 草稿 / ENABLED 启用 */
    private String status;
    private String remark;
}
