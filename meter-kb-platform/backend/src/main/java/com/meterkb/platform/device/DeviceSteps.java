package com.meterkb.platform.device;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.meterkb.platform.common.BusinessException;
import com.meterkb.platform.device.DeviceRequests.StepDto;

import java.util.List;
import java.util.Map;

/**
 * 测试方案步骤 JSON 的解析与缺省兜底（方案服务与执行器共用，避免循环依赖）。
 */
public final class DeviceSteps {

    private static final ObjectMapper MAPPER = new ObjectMapper();

    private DeviceSteps() {
    }

    public static List<StepDto> parse(String stepsJson) {
        if (stepsJson == null || stepsJson.isBlank()) {
            return List.of();
        }
        try {
            List<StepDto> steps = MAPPER.readValue(
                    stepsJson, MAPPER.getTypeFactory()
                            .constructCollectionType(List.class, StepDto.class));
            for (StepDto s : steps) {
                if (s.getName() == null || s.getName().isBlank()) {
                    s.setName("步骤");
                }
                if (s.getWaitMs() == null) {
                    s.setWaitMs(200);
                }
                if (s.getRetry() == null) {
                    s.setRetry(1);
                }
                if (s.getTimeoutMs() == null) {
                    s.setTimeoutMs(1000);
                }
                if (s.getParams() == null) {
                    s.setParams(Map.of());
                }
            }
            return steps;
        } catch (Exception e) {
            throw new BusinessException(400, "方案步骤 JSON 解析失败：" + e.getMessage());
        }
    }
}
