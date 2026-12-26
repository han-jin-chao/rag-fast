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
            // Modbus RTU 异常响应：非法请求返回异常帧（功能码最高位置 1），不再按正常帧应答。
            // 仅对 Modbus 协议生效，避免 DL/T645 等其它规约被误判成 Modbus 异常帧。
            String exception = isModbusProtocol(protocol) ? modbusException(req) : null;
            if (exception != null) {
                return exception;
            }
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

    /** 判断协议是否为 Modbus（按名称或帧结构定义中的 modbus 关键字） */
    private boolean isModbusProtocol(DeviceProtocol protocol) {
        if (protocol == null) {
            return false;
        }
        String name = protocol.getName() == null ? "" : protocol.getName().toLowerCase();
        String spec = protocol.getSpec() == null ? "" : protocol.getSpec().toLowerCase();
        return name.contains("modbus") || spec.contains("modbus");
    }

    /**
     * 依据 Modbus 规范判定请求是否非法，非法时构造异常响应帧并返回其十六进制；合法返回 null。
     *
     * <p>异常帧格式：{@code slave | (func | 0x80) | exceptionCode} + CRC16-MODBUS。
     * 异常码：0x01 非法功能码、0x02 非法数据地址、0x03 非法数据值。
     */
    private String modbusException(Map<String, Object> req) {
        int slave = intValue(first(req, "slave", "slaveId", "unitId"), 1);
        int func = intValue(first(req, "func", "function", "functionCode"), 3);
        int startAddr = intValue(first(req, "startAddr", "startAddress", "address", "regAddr"), 0);
        int count = intValue(first(req, "count", "quantity", "registerCount"), 1);
        int code = 0;
        boolean knownFunc = func == 1 || func == 2 || func == 3 || func == 4
                || func == 5 || func == 6 || func == 15 || func == 16;
        if (!knownFunc) {
            code = 0x01;
        } else if (func == 3 || func == 4) {
            if (count < 1 || count > 125) {
                code = 0x03;
            } else if (startAddr + count >= 65536) {
                // 起始地址 + 寄存器数量触及 16 位地址空间上界，真实设备通常直接拒绝
                code = 0x02;
            }
        } else if (func == 1 || func == 2) {
            if (count < 1 || count > 2000) {
                code = 0x03;
            }
        } else if (func == 5 || func == 6) {
            if (startAddr < 0 || startAddr > 65535) {
                code = 0x02;
            }
        }
        if (code == 0) {
            return null;
        }
        byte[] pdu = new byte[]{(byte) slave, (byte) (func | 0x80), (byte) code};
        int crc = FrameCodec.crc16Modbus(pdu);
        byte[] frame = new byte[]{pdu[0], pdu[1], pdu[2],
                (byte) (crc & 0xFF), (byte) ((crc >> 8) & 0xFF)};
        return FrameCodec.hex(frame);
    }

    /** 取第一个存在的键值（用于兼容不同命名的请求字段） */
    private Object first(Map<String, Object> map, String... keys) {
        for (String k : keys) {
            if (map.containsKey(k) && map.get(k) != null) {
                return map.get(k);
            }
        }
        return null;
    }

    /** 将值转 int，无法解析时返回兜底值 */
    private int intValue(Object value, int fallback) {
        Number n = asNumber(value);
        return n == null ? fallback : n.intValue();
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
