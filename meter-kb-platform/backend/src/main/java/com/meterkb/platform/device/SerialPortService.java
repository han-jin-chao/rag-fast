package com.meterkb.platform.device;

import com.fazecast.jSerialComm.SerialPort;
import com.meterkb.platform.device.entity.DeviceChannel;
import com.meterkb.platform.device.entity.DeviceProtocol;
import com.meterkb.platform.device.mapper.DeviceProtocolMapper;
import jakarta.annotation.PreDestroy;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

import java.io.ByteArrayOutputStream;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

/**
 * 串口通道服务。
 *
 * <p>真实通道使用 jSerialComm 打开物理串口；当端口为 {@code SIMULATOR}（或物理端口不存在）时，
 * 切换到内置设备模拟器，保证无硬件环境下报文收发、方案执行依然可演示、可测试。
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class SerialPortService {

    public static final String SIMULATOR_PORT = "SIMULATOR";

    private final DeviceProtocolMapper protocolMapper;

    private final Map<Long, SerialPort> openPorts = new ConcurrentHashMap<>();

    // ==================== 端口枚举 ====================

    public List<Map<String, Object>> listPorts() {
        List<Map<String, Object>> list = new ArrayList<>();
        Map<String, Object> sim = new LinkedHashMap<>();
        sim.put("port", SIMULATOR_PORT);
        sim.put("description", "内置设备模拟器（无需硬件，用于演示与自动化测试）");
        sim.put("simulated", true);
        list.add(sim);
        for (SerialPort p : SerialPort.getCommPorts()) {
            Map<String, Object> item = new LinkedHashMap<>();
            item.put("port", p.getSystemPortName());
            item.put("description", p.getDescriptivePortName());
            item.put("simulated", false);
            list.add(item);
        }
        return list;
    }

    public boolean isSimulated(DeviceChannel channel) {
        return channel == null || channel.getPort() == null
                || channel.getPort().isBlank()
                || SIMULATOR_PORT.equalsIgnoreCase(channel.getPort().trim());
    }

    // ==================== 打开 / 关闭 ====================

    public synchronized void open(DeviceChannel channel) {
        close(channel.getId());
        if (isSimulated(channel)) {
            channel.setSimulated(1);
            channel.setStatus(1);
            return;
        }
        SerialPort port = SerialPort.getCommPort(channel.getPort().trim());
        port.setComPortParameters(
                channel.getBaudRate() == null ? 9600 : channel.getBaudRate(),
                channel.getDataBits() == null ? 8 : channel.getDataBits(),
                channel.getStopBits() == null ? 1 : channel.getStopBits(),
                parity(channel.getParity()));
        port.setComPortTimeouts(SerialPort.TIMEOUT_READ_BLOCKING,
                channel.getTimeoutMs() == null ? 1000 : channel.getTimeoutMs(), 0);
        if (!port.openPort()) {
            throw new IllegalStateException("串口 " + channel.getPort() + " 打开失败（可能被占用或不存在）");
        }
        openPorts.put(channel.getId(), port);
        channel.setSimulated(0);
        channel.setStatus(1);
    }

    public synchronized void close(Long channelId) {
        SerialPort port = openPorts.remove(channelId);
        if (port != null && port.isOpen()) {
            port.closePort();
        }
    }

    @PreDestroy
    public void closeAll() {
        openPorts.values().forEach(p -> {
            try {
                if (p.isOpen()) {
                    p.closePort();
                }
            } catch (Exception e) {
                log.warn("关闭串口失败: {}", e.getMessage());
            }
        });
        openPorts.clear();
    }

    // ==================== 收发 ====================

    /**
     * 发送十六进制报文并等待响应。
     *
     * @return 响应报文十六进制
     */
    public String send(DeviceChannel channel, String hex, int timeoutMs) {
        byte[] request = FrameCodec.parseHex(hex);
        if (isSimulated(channel)) {
            return simulate(channel, request, timeoutMs);
        }
        SerialPort port = openPorts.get(channel.getId());
        if (port == null || !port.isOpen()) {
            throw new IllegalStateException("通道未打开");
        }
        int written = port.writeBytes(request, request.length);
        if (written <= 0) {
            throw new IllegalStateException("串口写入失败");
        }
        return FrameCodec.hex(readResponse(port, timeoutMs));
    }

    private byte[] readResponse(SerialPort port, int timeoutMs) {
        ByteArrayOutputStream resp = new ByteArrayOutputStream();
        long deadline = System.currentTimeMillis() + Math.max(200, timeoutMs);
        byte[] buf = new byte[512];
        while (System.currentTimeMillis() < deadline) {
            int avail = port.bytesAvailable();
            if (avail > 0) {
                int n = port.readBytes(buf, Math.min(avail, buf.length));
                if (n > 0) {
                    resp.write(buf, 0, n);
                    continue;
                }
            }
            if (resp.size() > 0) {
                // 已收到数据，静默一小段后认为帧结束
                try {
                    Thread.sleep(15);
                } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                    break;
                }
                if (port.bytesAvailable() == 0) {
                    break;
                }
            } else {
                try {
                    Thread.sleep(15);
                } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                    break;
                }
            }
        }
        return resp.toByteArray();
    }

    // ==================== 内置设备模拟器 ====================

    /**
     * 依据协议定义与请求报文合成一条响应报文（Modbus 语义：回显从站/功能码，按请求数量返回数据）。
     */
    public String simulate(DeviceChannel channel, byte[] request, int timeoutMs) {
        DeviceProtocol protocol = protocolMapper.selectById(channel.getProtocolId());
        if (protocol == null || protocol.getSpec() == null) {
            throw new IllegalStateException("模拟通道未关联协议");
        }
        try {
            FrameCodec.Spec spec = FrameCodec.parseSpec(protocol.getSpec());
            Map<String, Object> req = toMap(FrameCodec.parse(spec, "request", FrameCodec.hex(request)));
            Map<String, Object> params = new LinkedHashMap<>();
            for (FrameCodec.Field f : spec.response) {
                if (f.name != null && req.containsKey(f.name)) {
                    params.put(f.name, req.get(f.name));
                } else if (f.defaultValue != null) {
                    params.put(f.name, f.defaultValue);
                } else if (f.lengthFrom != null && req.containsKey(f.lengthFrom)) {
                    params.put(f.name, asNumber(req.get(f.lengthFrom)));
                } else if (f.lengthFrom != null && params.containsKey(f.lengthFrom)) {
                    params.put(f.name, asNumber(params.get(f.lengthFrom)));
                } else if (isNumeric(f.type)) {
                    params.put(f.name, numeric(f.type, 25.5d * (params.size() + 1)));
                } else if ("hex".equalsIgnoreCase(f.type) || "bytes".equalsIgnoreCase(f.type)) {
                    params.put(f.name, "00");
                } else {
                    params.put(f.name, "");
                }
            }
            // 典型 Modbus：响应数量字段随请求数量
            Number reqCount = asNumber(req.get("count"));
            if (reqCount != null) {
                for (FrameCodec.Field f : spec.response) {
                    if ("byteCount".equalsIgnoreCase(f.name) || "bytes".equalsIgnoreCase(f.name)) {
                        params.put(f.name, reqCount.intValue() * 2);
                    }
                }
            }
            FrameCodec.BuildResult built = FrameCodec.build(spec, "response", params);
            // 模拟设备响应时延
            if (timeoutMs > 0) {
                try {
                    Thread.sleep(Math.min(60, Math.max(0, timeoutMs / 20)));
                } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                }
            }
            return built.hex;
        } catch (Exception e) {
            throw new IllegalStateException("模拟器组帧失败: " + e.getMessage(), e);
        }
    }

    private Map<String, Object> toMap(FrameCodec.ParseResult r) {
        Map<String, Object> map = new LinkedHashMap<>();
        for (FrameCodec.FieldView v : r.fields) {
            if (v.name != null && !v.name.startsWith("_")) {
                map.put(v.name, v.valueText);
            }
        }
        return map;
    }

    /** 解析结果中的数值字段在 valueText 里是字符串，这里转回数值供长度/数量计算使用 */
    private Number asNumber(Object value) {
        if (value instanceof Number n) {
            return n;
        }
        if (value instanceof String s && !s.isBlank()) {
            String t = s.trim();
            try {
                return Long.parseLong(t);
            } catch (Exception ignore) {
                // 不是整数，尝试浮点
            }
            try {
                return Double.parseDouble(t);
            } catch (Exception ignore) {
                // 非数值
            }
        }
        return null;
    }

    private boolean isNumeric(String type) {
        if (type == null) {
            return false;
        }
        return switch (type.toLowerCase()) {
            case "uint8", "int8", "uint16", "int16", "uint32", "int32",
                 "uint64", "int64", "float32", "float64" -> true;
            default -> false;
        };
    }

    private Object numeric(String type, double seed) {
        return switch (type.toLowerCase()) {
            case "uint8", "int8" -> (long) (seed % 100);
            case "uint16", "int16" -> (long) (seed % 1000);
            case "uint32", "int32", "uint64", "int64" -> (long) (seed * 100);
            case "float32", "float64" -> seed;
            default -> 0L;
        };
    }

    private int parity(String value) {
        if (value == null) {
            return SerialPort.NO_PARITY;
        }
        return switch (value.trim().toUpperCase()) {
            case "EVEN" -> SerialPort.EVEN_PARITY;
            case "ODD" -> SerialPort.ODD_PARITY;
            case "MARK" -> SerialPort.MARK_PARITY;
            case "SPACE" -> SerialPort.SPACE_PARITY;
            default -> SerialPort.NO_PARITY;
        };
    }
}
