package com.meterkb.platform.device;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.meterkb.platform.common.BusinessException;
import com.meterkb.platform.device.entity.DeviceProtocol;
import com.meterkb.platform.device.mapper.DeviceProtocolMapper;
import com.meterkb.platform.device.DeviceRequests.ProtocolSave;
import com.meterkb.platform.service.AiClient;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.web.multipart.MultipartFile;

import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * 设备协议服务：说明书导入 → AI 解析为帧结构 spec → 校验入库。
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class DeviceProtocolService {

    private static final Set<String> TEXT_EXT = Set.of(
            "txt", "md", "markdown", "csv", "json", "log", "ini", "yaml", "yml", "xml", "hex");

    private final DeviceProtocolMapper mapper;
    private final AiClient aiClient;
    private final ObjectMapper objectMapper = new ObjectMapper();

    public List<DeviceProtocol> list(String keyword) {
        LambdaQueryWrapper<DeviceProtocol> w = new LambdaQueryWrapper<DeviceProtocol>()
                .orderByDesc(DeviceProtocol::getUpdateTime);
        if (keyword != null && !keyword.isBlank()) {
            w.like(DeviceProtocol::getName, keyword);
        }
        return mapper.selectList(w);
    }

    public DeviceProtocol get(Long id) {
        DeviceProtocol p = mapper.selectById(id);
        if (p == null) {
            throw new BusinessException(404, "协议不存在");
        }
        return p;
    }

    public String specJson(Long id) {
        return get(id).getSpec();
    }

    public DeviceProtocol save(ProtocolSave req, Long id) {
        if (req.getName() == null || req.getName().isBlank()) {
            throw new BusinessException(400, "协议名称不能为空");
        }
        if (req.getSpec() == null || req.getSpec().isBlank()) {
            throw new BusinessException(400, "协议帧定义为空");
        }
        FrameCodec.Spec spec;
        try {
            spec = FrameCodec.parseSpec(req.getSpec());
        } catch (Exception e) {
            throw new BusinessException(400, "协议帧定义不是合法 JSON：" + e.getMessage());
        }
        List<String> errors = FrameCodec.validateSpec(spec);
        if (!errors.isEmpty()) {
            throw new BusinessException(400, "协议定义校验失败：" + String.join("；", errors));
        }
        DeviceProtocol entity = id == null ? new DeviceProtocol() : get(id);
        entity.setName(req.getName().trim());
        entity.setDocName(req.getDocName());
        entity.setTransport(req.getTransport() == null ? "SERIAL" : req.getTransport());
        entity.setSpec(pretty(req.getSpec()));
        entity.setStatus(req.getStatus() == null ? "ENABLED" : req.getStatus());
        entity.setRemark(req.getRemark());
        if (id == null) {
            mapper.insert(entity);
        } else {
            mapper.updateById(entity);
        }
        return entity;
    }

    public void delete(Long id) {
        get(id);
        mapper.deleteById(id);
    }

    /**
     * 解析设备说明书：读取文本 → 调 AI 服务抽取帧结构 → 引擎校验。
     * 不直接入库，返回 spec 与诊断，交由前端确认后保存。
     */
    @SuppressWarnings("unchecked")
    public Map<String, Object> parseDocument(MultipartFile file) {
        if (file == null || file.isEmpty()) {
            throw new BusinessException(400, "请先选择设备说明书文件");
        }
        String fileName = file.getOriginalFilename() == null ? "device.txt" : file.getOriginalFilename();
        String ext = ext(fileName);
        if (!TEXT_EXT.contains(ext)) {
            throw new BusinessException(400,
                    "暂不支持 ." + ext + " 格式，请转换为 txt/md/csv/json 等纯文本说明书后导入");
        }
        String text;
        try {
            text = new String(file.getBytes(), StandardCharsets.UTF_8);
        } catch (Exception e) {
            throw new BusinessException(400, "文件读取失败：" + e.getMessage());
        }
        if (text.isBlank()) {
            throw new BusinessException(400, "说明书内容为空");
        }
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("docName", fileName);
        result.put("text", text);
        try {
            Map<String, Object> ai = aiClient.deviceParseSpec(fileName, text);
            String specJson = extractSpecJson(ai);
            FrameCodec.Spec spec = FrameCodec.parseSpec(specJson);
            List<String> errors = FrameCodec.validateSpec(spec);
            result.put("spec", pretty(specJson));
            result.put("name", spec.name == null || spec.name.isBlank() ? fileName : spec.name);
            result.put("transport", spec.transport);
            result.put("endian", spec.endian);
            result.put("errors", errors);
            result.put("warnings", ai.get("warnings") == null ? List.of() : ai.get("warnings"));
            result.put("rawAdvice", ai.get("advice"));
        } catch (Exception e) {
            log.error("设备说明书解析失败", e);
            result.put("spec", null);
            result.put("errors", List.of("AI 解析失败：" + e.getMessage()));
        }
        return result;
    }

    private String extractSpecJson(Map<String, Object> ai) {
        if (ai == null) {
            throw new IllegalStateException("AI 服务无返回");
        }
        Object spec = ai.get("spec");
        if (spec instanceof Map<?, ?> m) {
            return objectMapper.valueToTree(m).toString();
        }
        String s = spec == null ? null : String.valueOf(spec);
        if (s == null || s.isBlank()) {
            throw new IllegalStateException("AI 未返回 spec");
        }
        return s;
    }

    private String pretty(String json) {
        try {
            return objectMapper.writerWithDefaultPrettyPrinter()
                    .writeValueAsString(objectMapper.readTree(json));
        } catch (Exception e) {
            return json;
        }
    }

    private String ext(String name) {
        int i = name.lastIndexOf('.');
        return i < 0 ? "" : name.substring(i + 1).toLowerCase();
    }

    /** 供前端表单渲染的字段列表 */
    public Map<String, Object> fieldViews(Long id, String section) {
        List<FieldCodecView> request = new ArrayList<>();
        List<FieldCodecView> response = new ArrayList<>();
        FrameCodec.Spec spec;
        try {
            spec = FrameCodec.parseSpec(specJson(id));
        } catch (Exception e) {
            throw new BusinessException(500, "协议定义解析失败：" + e.getMessage());
        }
        for (FrameCodec.FieldView v : FrameCodec.fieldViews(spec, "request")) {
            request.add(new FieldCodecView(v));
        }
        for (FrameCodec.FieldView v : FrameCodec.fieldViews(spec, "response")) {
            response.add(new FieldCodecView(v));
        }
        Map<String, Object> map = new LinkedHashMap<>();
        map.put("name", spec.name);
        map.put("endian", spec.endian);
        map.put("request", request);
        map.put("response", response);
        return map;
    }

    private record FieldCodecView(String name, String label, int offset, int length, String type,
                                  String unit, String desc, boolean checksum, String defaultValue) {
        private FieldCodecView(FrameCodec.FieldView v) {
            this(v.name, v.label, v.offset, v.length, v.type, v.unit, v.desc, v.checksum, v.valueText);
        }
    }
}
