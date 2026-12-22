package com.meterkb.platform.device;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.meterkb.platform.common.BusinessException;
import com.meterkb.platform.device.entity.DeviceChannel;
import com.meterkb.platform.device.entity.DeviceProtocol;
import com.meterkb.platform.device.mapper.DeviceChannelMapper;
import com.meterkb.platform.device.mapper.DeviceProtocolMapper;
import com.meterkb.platform.device.DeviceRequests.ChannelSave;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 设备通道服务：端口枚举、打开/关闭、单帧收发与解析。
 */
@Service
@RequiredArgsConstructor
public class DeviceChannelService {

    private final DeviceChannelMapper mapper;
    private final DeviceProtocolMapper protocolMapper;
    private final SerialPortService serialPortService;

    public List<DeviceChannel> list(String keyword) {
        LambdaQueryWrapper<DeviceChannel> w = new LambdaQueryWrapper<DeviceChannel>()
                .orderByDesc(DeviceChannel::getUpdateTime);
        if (keyword != null && !keyword.isBlank()) {
            w.like(DeviceChannel::getName, keyword);
        }
        return mapper.selectList(w);
    }

    public DeviceChannel get(Long id) {
        DeviceChannel c = mapper.selectById(id);
        if (c == null) {
            throw new BusinessException(404, "通道不存在");
        }
        return c;
    }

    @Transactional
    public DeviceChannel save(ChannelSave req, Long id) {
        if (req.getName() == null || req.getName().isBlank()) {
            throw new BusinessException(400, "通道名称不能为空");
        }
        if (req.getProtocolId() == null) {
            throw new BusinessException(400, "请选择关联协议");
        }
        if (protocolMapper.selectById(req.getProtocolId()) == null) {
            throw new BusinessException(400, "关联协议不存在");
        }
        DeviceChannel entity = id == null ? new DeviceChannel() : get(id);
        if (id != null && Integer.valueOf(1).equals(entity.getStatus())) {
            serialPortService.close(id);
        }
        entity.setName(req.getName().trim());
        entity.setProtocolId(req.getProtocolId());
        entity.setPort(req.getPort() == null || req.getPort().isBlank()
                ? SerialPortService.SIMULATOR_PORT : req.getPort().trim());
        entity.setBaudRate(req.getBaudRate() == null ? 9600 : req.getBaudRate());
        entity.setDataBits(req.getDataBits() == null ? 8 : req.getDataBits());
        entity.setStopBits(req.getStopBits() == null ? 1 : req.getStopBits());
        entity.setParity(req.getParity() == null ? "NONE" : req.getParity());
        entity.setTimeoutMs(req.getTimeoutMs() == null ? 1000 : req.getTimeoutMs());
        entity.setSimulated(serialPortService.isSimulated(entity) ? 1 : 0);
        entity.setStatus(0);
        if (id == null) {
            mapper.insert(entity);
        } else {
            mapper.updateById(entity);
        }
        return entity;
    }

    @Transactional
    public void delete(Long id) {
        get(id);
        serialPortService.close(id);
        mapper.deleteById(id);
    }

    public List<Map<String, Object>> ports() {
        return serialPortService.listPorts();
    }

    /** 打开通道，返回通道状态 */
    public DeviceChannel open(Long id) {
        DeviceChannel channel = get(id);
        serialPortService.open(channel);
        mapper.updateById(channel);
        return channel;
    }

    public DeviceChannel close(Long id) {
        DeviceChannel channel = get(id);
        serialPortService.close(id);
        channel.setStatus(0);
        mapper.updateById(channel);
        return channel;
    }

    /** 发送一帧并解析响应，返回完整交互记录 */
    public Map<String, Object> send(Long channelId, String hex, Integer timeoutMs, String section) {
        DeviceChannel channel = get(channelId);
        if (!Integer.valueOf(1).equals(channel.getStatus())) {
            throw new BusinessException(400, "通道未打开，请先打开通道");
        }
        long start = System.currentTimeMillis();
        String responseHex;
        try {
            responseHex = serialPortService.send(channel, hex,
                    timeoutMs == null ? channel.getTimeoutMs() : timeoutMs);
        } catch (Exception e) {
            throw new BusinessException(500, "报文发送失败：" + e.getMessage());
        }
        long latency = System.currentTimeMillis() - start;
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("channelId", channelId);
        result.put("channelName", channel.getName());
        result.put("requestHex", hex);
        result.put("responseHex", responseHex);
        result.put("latencyMs", latency);
        result.put("simulated", serialPortService.isSimulated(channel));
        DeviceProtocol protocol = protocolMapper.selectById(channel.getProtocolId());
        if (protocol != null && protocol.getSpec() != null) {
            try {
                FrameCodec.Spec spec = FrameCodec.parseSpec(protocol.getSpec());
                String parseSection = section == null || section.isBlank() ? "response" : section;
                FrameCodec.ParseResult parsed = FrameCodec.parse(spec, parseSection, responseHex);
                result.put("section", parseSection);
                result.put("parsed", parsedFields(parsed));
                result.put("parseErrors", parsed.errors);
                result.put("parseWarnings", parsed.warnings);
                result.put("parseValid", parsed.valid);
            } catch (Exception e) {
                result.put("parseErrors", List.of("解析失败：" + e.getMessage()));
            }
        }
        return result;
    }

    private List<Map<String, Object>> parsedFields(FrameCodec.ParseResult parsed) {
        List<Map<String, Object>> list = new java.util.ArrayList<>();
        for (FrameCodec.FieldView v : parsed.fields) {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("name", v.name);
            m.put("label", v.label);
            m.put("offset", v.offset);
            m.put("length", v.length);
            m.put("type", v.type);
            m.put("valueHex", v.valueHex);
            m.put("valueText", v.valueText);
            m.put("checksum", v.checksum);
            m.put("checksumValid", v.checksumValid);
            m.put("unit", v.unit);
            m.put("desc", v.desc);
            list.add(m);
        }
        return list;
    }
}
