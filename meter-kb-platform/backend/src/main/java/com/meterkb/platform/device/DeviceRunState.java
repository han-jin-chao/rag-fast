package com.meterkb.platform.device;

import org.springframework.stereotype.Component;

import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

/**
 * 运行中的测试批次状态：记录「请求停止」标记，供执行器轮询。
 */
@Component
public class DeviceRunState {

    private final Map<Long, Boolean> stopFlags = new ConcurrentHashMap<>();

    public void requestStop(Long runId) {
        stopFlags.put(runId, true);
    }

    public void clear(Long runId) {
        stopFlags.remove(runId);
    }

    public boolean isStopRequested(Long runId) {
        return Boolean.TRUE.equals(stopFlags.get(runId));
    }
}
