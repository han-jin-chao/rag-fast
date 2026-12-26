package com.meterkb.platform.device;

import com.meterkb.platform.aop.OperationLog;
import com.meterkb.platform.common.BusinessException;
import com.meterkb.platform.common.Result;
import com.meterkb.platform.device.DeviceRequests.ChannelSave;
import com.meterkb.platform.device.DeviceRequests.FrameAnalyze;
import com.meterkb.platform.device.DeviceRequests.FrameBuild;
import com.meterkb.platform.device.DeviceRequests.FrameParse;
import com.meterkb.platform.device.DeviceRequests.PlanSave;
import com.meterkb.platform.device.DeviceRequests.ProtocolSave;
import com.meterkb.platform.device.DeviceRequests.SendFrame;
import com.meterkb.platform.device.entity.DeviceChannel;
import com.meterkb.platform.device.entity.DeviceProtocol;
import com.meterkb.platform.device.entity.DeviceTestPlan;
import com.meterkb.platform.device.entity.DeviceTestRun;
import com.meterkb.platform.device.entity.DeviceTestStepResult;
import com.meterkb.platform.device.mapper.DeviceProtocolMapper;
import com.meterkb.platform.device.DeviceRequests.RunPlan;
import com.meterkb.platform.service.AiClient;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 设备通讯模块 REST 接口。
 *
 * <p>能力链路：说明书导入 → 协议解析 → 帧组帧/解析 → 通道收发 → 报文分析建议 → 方案生成与执行。
 */
@RestController
@RequestMapping("/api/device")
@RequiredArgsConstructor
public class DeviceController {

    private final DeviceProtocolService protocolService;
    private final DeviceChannelService channelService;
    private final DeviceTestPlanService planService;
    private final DeviceProtocolMapper protocolMapper;
    private final AiClient aiClient;

    // ==================== 协议管理 ====================

    @GetMapping("/protocols")
    public Result<List<DeviceProtocol>> protocols(@RequestParam(required = false) String keyword) {
        return Result.ok(protocolService.list(keyword));
    }

    @GetMapping("/protocols/{id}")
    public Result<DeviceProtocol> protocol(@PathVariable Long id) {
        return Result.ok(protocolService.get(id));
    }

    @OperationLog("保存设备协议")
    @PostMapping("/protocols")
    public Result<DeviceProtocol> createProtocol(@RequestBody ProtocolSave body) {
        return Result.ok(protocolService.save(body, null));
    }

    @OperationLog("更新设备协议")
    @PutMapping("/protocols/{id}")
    public Result<DeviceProtocol> updateProtocol(@PathVariable Long id, @RequestBody ProtocolSave body) {
        return Result.ok(protocolService.save(body, id));
    }

    @OperationLog("删除设备协议")
    @DeleteMapping("/protocols/{id}")
    public Result<Void> deleteProtocol(@PathVariable Long id) {
        protocolService.delete(id);
        return Result.ok();
    }

    /** 导入设备说明书，AI 自动抽取帧结构定义 */
    @OperationLog("导入设备说明书并解析协议")
    @PostMapping("/protocols/parse")
    public Result<Map<String, Object>> parseProtocol(@RequestParam("file") MultipartFile file) {
        return Result.ok(protocolService.parseDocument(file));
    }

    @GetMapping("/protocols/{id}/fields")
    public Result<Map<String, Object>> protocolFields(
            @PathVariable Long id, @RequestParam(defaultValue = "request") String section) {
        return Result.ok(protocolService.fieldViews(id, section));
    }

    // ==================== 帧引擎 ====================

    @PostMapping("/frame/build")
    public Result<FrameCodec.BuildResult> buildFrame(@RequestBody FrameBuild body) {
        FrameCodec.Spec spec = resolveSpec(body.getSpec(), body.getSpecId());
        String section = body.getSection() == null ? "request" : body.getSection();
        return Result.ok(FrameCodec.build(spec, section, body.getParams()));
    }

    @PostMapping("/frame/parse")
    public Result<FrameCodec.ParseResult> parseFrame(@RequestBody FrameParse body) {
        FrameCodec.Spec spec = resolveSpec(body.getSpec(), body.getSpecId());
        String section = body.getSection() == null ? "response" : body.getSection();
        return Result.ok(FrameCodec.parse(spec, section, body.getHex()));
    }

    /** 报文分析：解析结果 + AI 诊断建议 */
    @PostMapping("/frame/analyze")
    public Result<Map<String, Object>> analyzeFrame(@RequestBody FrameAnalyze body) {
        FrameCodec.Spec spec = resolveSpec(body.getSpec(), body.getSpecId());
        String section = body.getSection() == null ? "response" : body.getSection();
        FrameCodec.ParseResult parsed = FrameCodec.parse(spec, section, body.getHex());
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("section", section);
        result.put("specName", spec.name);
        result.put("fields", parsed.fields);
        result.put("errors", parsed.errors);
        result.put("warnings", parsed.warnings);
        result.put("valid", parsed.valid);
        try {
            Map<String, Object> ai = aiClient.deviceAnalyzeFrame(
                    body.getSpec() == null ? protocolService.specJson(body.getSpecId()) : body.getSpec(),
                    section, body.getHex(), body.getQuestion(), parseSummary(parsed));
            Object summary = ai.get("summary");
            result.put("summary", summary);
            result.put("advice", ai.get("advice") == null ? summary : ai.get("advice"));
            result.put("diagnostics", mergeDiagnostics(parsed, ai.get("diagnostics")));
            result.put("suggestions", ai.get("suggestions"));
        } catch (Exception e) {
            result.put("summary", null);
            result.put("advice", null);
            result.put("diagnostics", localDiagnostics(parsed, "AI 分析暂不可用：" + e.getMessage()));
            result.put("suggestions", List.of());
        }
        return Result.ok(result);
    }

    // ==================== 通道管理 ====================

    @GetMapping("/channels")
    public Result<List<DeviceChannel>> channels(@RequestParam(required = false) String keyword) {
        return Result.ok(channelService.list(keyword));
    }

    @GetMapping("/channels/{id}")
    public Result<DeviceChannel> channel(@PathVariable Long id) {
        return Result.ok(channelService.get(id));
    }

    @OperationLog("新增设备通道")
    @PostMapping("/channels")
    public Result<DeviceChannel> createChannel(@RequestBody ChannelSave body) {
        return Result.ok(channelService.save(body, null));
    }

    @OperationLog("更新设备通道")
    @PutMapping("/channels/{id}")
    public Result<DeviceChannel> updateChannel(@PathVariable Long id, @RequestBody ChannelSave body) {
        return Result.ok(channelService.save(body, id));
    }

    @OperationLog("删除设备通道")
    @DeleteMapping("/channels/{id}")
    public Result<Void> deleteChannel(@PathVariable Long id) {
        channelService.delete(id);
        return Result.ok();
    }

    @GetMapping("/channels/ports")
    public Result<List<Map<String, Object>>> ports() {
        return Result.ok(channelService.ports());
    }

    @OperationLog("打开设备通道")
    @PostMapping("/channels/{id}/open")
    public Result<DeviceChannel> openChannel(@PathVariable Long id) {
        return Result.ok(channelService.open(id));
    }

    @OperationLog("关闭设备通道")
    @PostMapping("/channels/{id}/close")
    public Result<DeviceChannel> closeChannel(@PathVariable Long id) {
        return Result.ok(channelService.close(id));
    }

    /** 单帧发送并解析 */
    @OperationLog("发送设备报文")
    @PostMapping("/channels/send")
    public Result<Map<String, Object>> sendFrame(@RequestBody SendFrame body) {
        if (body.getChannelId() == null) {
            throw new BusinessException(400, "请选择通道");
        }
        return Result.ok(channelService.send(body.getChannelId(), body.getHex(),
                body.getTimeoutMs(), body.getSection()));
    }

    // ==================== 测试方案 ====================

    @GetMapping("/plans")
    public Result<List<DeviceTestPlan>> plans(@RequestParam(required = false) String keyword) {
        return Result.ok(planService.list(keyword));
    }

    @GetMapping("/plans/{id}")
    public Result<DeviceTestPlan> plan(@PathVariable Long id) {
        return Result.ok(planService.get(id));
    }

    @OperationLog("保存设备测试方案")
    @PostMapping("/plans")
    public Result<DeviceTestPlan> createPlan(@RequestBody PlanSave body) {
        return Result.ok(planService.save(body, null));
    }

    @OperationLog("更新设备测试方案")
    @PutMapping("/plans/{id}")
    public Result<DeviceTestPlan> updatePlan(@PathVariable Long id, @RequestBody PlanSave body) {
        return Result.ok(planService.save(body, id));
    }

    @OperationLog("删除设备测试方案")
    @DeleteMapping("/plans/{id}")
    public Result<Void> deletePlan(@PathVariable Long id) {
        planService.delete(id);
        return Result.ok();
    }

    /** AI 依据协议生成发送报文测试方案（步骤 JSON） */
    @OperationLog("AI 生成设备测试方案")
    @PostMapping("/plans/suggest")
    public Result<Map<String, Object>> suggestPlan(@RequestBody(required = false) Map<String, Object> body) {
        Object specId = body == null ? null : body.get("specId");
        Object protocolId = body == null ? null : body.get("protocolId");
        Long id = specId != null ? Long.valueOf(String.valueOf(specId))
                : protocolId != null ? Long.valueOf(String.valueOf(protocolId)) : null;
        if (id == null) {
            throw new BusinessException(400, "请指定协议");
        }
        DeviceProtocol protocol = protocolService.get(id);
        try {
            Map<String, Object> ai = aiClient.deviceGeneratePlan(protocol.getSpec(), protocol.getName());
            Object stepsRaw = ai.get("steps");
            // AI 服务可能直接返回步骤 JSON 字符串，也可能是步骤对象列表
            String stepsJson = stepsRaw instanceof String s ? s
                    : new com.fasterxml.jackson.databind.ObjectMapper().writeValueAsString(stepsRaw);
            List<DeviceRequests.StepDto> steps = planService.parseSteps(stepsJson);
            Map<String, Object> result = new LinkedHashMap<>();
            result.put("name", ai.get("name"));
            result.put("steps", steps);
            result.put("advice", ai.get("advice"));
            return Result.ok(result);
        } catch (Exception e) {
            throw new BusinessException(500, "AI 生成方案失败：" + e.getMessage());
        }
    }

    @OperationLog("执行设备测试方案")
    @PostMapping("/plans/{id}/run")
    public Result<DeviceTestRun> runPlan(@PathVariable Long id, @RequestBody(required = false) RunPlan body) {
        RunPlan req = body == null ? new RunPlan() : body;
        return Result.ok(planService.run(id, req.getChannelId(), req.getRepeat(), req.getRepeatIntervalMs()));
    }

    @GetMapping("/plans/{id}/runs")
    public Result<List<DeviceTestRun>> planRuns(
            @PathVariable Long id, @RequestParam(defaultValue = "20") int limit) {
        return Result.ok(planService.runs(id, limit));
    }

    // ==================== 运行记录 ====================

    @GetMapping("/runs")
    public Result<List<DeviceTestRun>> runs(
            @RequestParam(required = false) Long planId, @RequestParam(defaultValue = "20") int limit) {
        return Result.ok(planService.runs(planId, limit));
    }

    @GetMapping("/runs/{id}")
    public Result<DeviceTestRun> run(@PathVariable Long id) {
        return Result.ok(planService.getRun(id));
    }

    @GetMapping("/runs/{id}/steps")
    public Result<List<DeviceTestStepResult>> runSteps(@PathVariable Long id) {
        return Result.ok(planService.stepResults(id));
    }

    @OperationLog("停止设备测试")
    @PostMapping("/runs/{id}/stop")
    public Result<Void> stopRun(@PathVariable Long id) {
        planService.stop(id);
        return Result.ok();
    }

    /** 断点续跑：从已完成步骤之后继续，不重跑已完成的步骤 */
    @OperationLog("续跑设备测试")
    @PostMapping("/runs/{id}/resume")
    public Result<DeviceTestRun> resumeRun(@PathVariable Long id) {
        return Result.ok(planService.resume(id));
    }

    // ==================== 总览 ====================

    @GetMapping("/overview")
    public Result<Map<String, Object>> overview() {
        Map<String, Object> map = new LinkedHashMap<>();
        map.put("protocols", protocolMapper.selectCount(null));
        map.put("channels", channelService.list(null).size());
        map.putAll(planService.overview());
        return Result.ok(map);
    }

    // ==================== 内部工具 ====================

    /** 本地解析结果摘要：作为 AI 分析的权威依据，避免模型自行计算校验值出错 */
    private String parseSummary(FrameCodec.ParseResult parsed) {
        List<Map<String, Object>> rows = new java.util.ArrayList<>();
        for (FrameCodec.FieldView f : parsed.fields) {
            Map<String, Object> row = new LinkedHashMap<>();
            row.put("name", f.name);
            row.put("label", f.label);
            row.put("valueHex", f.valueHex);
            row.put("valueText", f.valueText);
            if (Boolean.TRUE.equals(f.checksum)) {
                row.put("checksum", true);
                row.put("checksumValid", f.checksumValid);
            }
            rows.add(row);
        }
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("valid", parsed.valid);
        out.put("fields", rows);
        if (parsed.errors != null && !parsed.errors.isEmpty()) {
            out.put("errors", parsed.errors);
        }
        if (parsed.warnings != null && !parsed.warnings.isEmpty()) {
            out.put("warnings", parsed.warnings);
        }
        try {
            return new com.fasterxml.jackson.databind.ObjectMapper().writeValueAsString(out);
        } catch (Exception e) {
            return "";
        }
    }

    private List<Map<String, Object>> localDiagnostics(FrameCodec.ParseResult parsed, String extra) {
        List<Map<String, Object>> list = new java.util.ArrayList<>();
        if (parsed.errors != null) {
            for (String e : parsed.errors) {
                list.add(diagnostic("error", e, ""));
            }
        }
        if (parsed.warnings != null) {
            for (String w : parsed.warnings) {
                list.add(diagnostic("warn", w, ""));
            }
        }
        if (extra != null && !extra.isBlank()) {
            list.add(diagnostic("warn", extra, ""));
        }
        return list;
    }

    @SuppressWarnings("unchecked")
    private List<Map<String, Object>> mergeDiagnostics(FrameCodec.ParseResult parsed, Object aiRaw) {
        List<Map<String, Object>> list = localDiagnostics(parsed, null);
        if (aiRaw instanceof List<?> aiList) {
            for (Object item : aiList) {
                if (item instanceof Map<?, ?> m) {
                    list.add(diagnostic(str(m.get("level"), "info"),
                            str(m.get("message"), ""),
                            str(m.get("field"), "")));
                }
            }
        }
        return list;
    }

    private String str(Object value, String fallback) {
        return value == null ? fallback : String.valueOf(value);
    }

    private Map<String, Object> diagnostic(String level, String message, String field) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("level", level);
        m.put("message", message);
        m.put("field", field);
        return m;
    }

    private FrameCodec.Spec resolveSpec(String specJson, Long specId) {
        String json = specJson;
        if ((json == null || json.isBlank()) && specId != null) {
            json = protocolService.specJson(specId);
        }
        if (json == null || json.isBlank()) {
            throw new BusinessException(400, "缺少协议帧定义（spec 或 specId）");
        }
        try {
            return FrameCodec.parseSpec(json);
        } catch (Exception e) {
            throw new BusinessException(400, "协议帧定义解析失败：" + e.getMessage());
        }
    }
}
