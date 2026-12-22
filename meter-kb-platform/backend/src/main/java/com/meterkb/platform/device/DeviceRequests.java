package com.meterkb.platform.device;

import lombok.Data;

import java.util.List;
import java.util.Map;

/**
 * 设备通讯模块的请求体。
 */
public final class DeviceRequests {

    private DeviceRequests() {
    }

    @Data
    public static class ProtocolSave {
        private String name;
        private String docName;
        private String transport;
        private String spec;
        private String status;
        private String remark;
    }

    @Data
    public static class ChannelSave {
        private String name;
        private Long protocolId;
        private String port;
        private Integer baudRate;
        private Integer dataBits;
        private Integer stopBits;
        private String parity;
        private Integer timeoutMs;
    }

    @Data
    public static class PlanSave {
        private String name;
        private Long protocolId;
        private Long channelId;
        /** 步骤 JSON 数组 */
        private String steps;
        private String remark;
    }

    @Data
    public static class SpecRef {
        /** 协议 spec JSON；也接受 specId 从库中取 */
        private String spec;
        private Long specId;
    }

    @Data
    public static class FrameBuild {
        private String spec;
        private Long specId;
        /** request / response */
        private String section;
        private Map<String, Object> params;
    }

    @Data
    public static class FrameParse {
        private String spec;
        private Long specId;
        private String section;
        private String hex;
    }

    @Data
    public static class FrameAnalyze {
        private String spec;
        private Long specId;
        private String section;
        private String hex;
        private String question;
    }

    @Data
    public static class SendFrame {
        private Long channelId;
        private String spec;
        private Long specId;
        private String hex;
        private Integer timeoutMs;
        /** 响应报文按哪一段协议定义解析：request / response，默认 response */
        private String section;
    }

    @Data
    public static class RunPlan {
        private Long planId;
        private Long channelId;
        private Long protocolId;
        private Integer repeat;
        private Integer repeatIntervalMs;
    }

    @Data
    public static class StepDto {
        private String name;
        private Map<String, Object> params;
        private Integer waitMs;
        private Integer retry;
        private Integer timeoutMs;
        private List<AssertDto> assertions;
    }

    @Data
    public static class AssertDto {
        private String field;
        /** eq / neq / gt / lt / contains / nonempty / exists */
        private String op;
        private String value;
    }
}
