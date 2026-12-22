"""设备通讯接口：说明书 → 协议帧结构、报文分析建议、测试方案生成。

POST /device/parse-spec     {name, text}                 → {name, spec, advice, warnings}
POST /device/analyze-frame  {spec, section, hex, ...}    → {advice, diagnostics, suggestions}
POST /device/generate-plan  {spec, name}                 → {name, steps, advice}

LLM 不可用时自动降级为内置的 Modbus RTU 模板 / 本地诊断，保证功能可用。
"""

import json
import re

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from identity import Principal, current_principal
from meter_kb.llm import make_lite_llm

router = APIRouter()

FALLBACK_SPEC = {
    "name": "Modbus RTU 读保持寄存器",
    "transport": "SERIAL",
    "endian": "big",
    "description": "AI 解析降级模板：标准 Modbus RTU 读保持寄存器（功能码 0x03）",
    "request": [
        {"name": "slave", "label": "从站地址", "offset": 0, "length": 1,
         "type": "uint8", "defaultValue": 1, "desc": "从站地址 1-247"},
        {"name": "func", "label": "功能码", "offset": 1, "length": 1,
         "type": "uint8", "defaultValue": 3, "desc": "0x03 读保持寄存器"},
        {"name": "startAddr", "label": "起始地址", "offset": 2, "length": 2,
         "type": "uint16", "defaultValue": 0, "desc": "寄存器起始地址"},
        {"name": "count", "label": "寄存器数量", "offset": 4, "length": 2,
         "type": "uint16", "defaultValue": 2, "desc": "读取寄存器个数"},
        {"name": "crc", "label": "CRC16 校验", "offset": 6, "length": 2,
         "type": "crc16_modbus", "desc": "CRC16/MODBUS，低字节在前"},
    ],
    "response": [
        {"name": "slave", "label": "从站地址", "offset": 0, "length": 1, "type": "uint8"},
        {"name": "func", "label": "功能码", "offset": 1, "length": 1, "type": "uint8"},
        {"name": "byteCount", "label": "字节数", "offset": 2, "length": 1,
         "type": "uint8", "desc": "数据字节数 = 寄存器数量 × 2"},
        {"name": "data", "label": "寄存器数据", "offset": 3, "length": 8,
         "type": "hex", "lengthFrom": "byteCount", "desc": "按字节数动态长度"},
        {"name": "crc", "label": "CRC16 校验", "offset": 11, "length": 2, "type": "crc16_modbus"},
    ],
}


class ParseSpecRequest(BaseModel):
    name: str = ""
    text: str = ""


class AnalyzeFrameRequest(BaseModel):
    spec: str = ""
    section: str = "response"
    hex: str = ""
    question: str = ""
    parse: str = ""


class GeneratePlanRequest(BaseModel):
    spec: str = ""
    name: str = ""


def _ask_llm(prompt: str) -> str:
    llm = make_lite_llm(temperature=0.0, streaming=False)
    content = llm.invoke(prompt).content
    if isinstance(content, (dict, list)):
        return json.dumps(content, ensure_ascii=False)
    return "" if content is None else str(content)


def _extract_json(text: str):
    """从模型输出中抽出第一个 JSON 对象/数组。"""
    if not text:
        return None
    fenced = re.findall(r"```(?:json)?\s*(.+?)```", text, re.S)
    for block in fenced:
        try:
            return json.loads(block.strip())
        except Exception:
            pass
    stripped = text.strip()
    try:
        return json.loads(stripped)
    except Exception:
        pass
    start = stripped.find("{")
    if start < 0:
        start = stripped.find("[")
    if start >= 0:
        for end in range(len(stripped), start, -1):
            try:
                return json.loads(stripped[start:end])
            except Exception:
                continue
    return None


# ==================== 说明书 → 协议帧结构 ====================

PARSE_SPEC_PROMPT = """你是工业通信协议专家。请阅读下面的设备说明书节选，抽取出「请求帧」和「响应帧」的字节级结构，输出严格 JSON（不要输出多余文字、不要markdown代码块）。

JSON 结构（示例，字段名保持不变）：
{{
  "name": "协议名称",
  "transport": "SERIAL",
  "endian": "big 或 little",
  "description": "一句话说明",
  "request":  [{{"name":"slave","label":"从站地址","offset":0,"length":1,"type":"uint8","defaultValue":1,"unit":"","desc":"","lengthFrom":"","toEnd":false}}],
  "response": [{{"name":"data","label":"数据","offset":3,"length":0,"type":"hex","defaultValue":null,"unit":"","desc":"","lengthFrom":"byteCount","toEnd":false}}]
}}

字段类型仅允许：uint8 int8 uint16 int16 uint32 int32 uint64 int64 float32 float64 hex bytes string ascii crc16_modbus crc16_ccitt crc32 sum8 sum16。
规则：
1. offset 为字节偏移，从 0 开始，必须连续且与实际帧一致；
2. 长度不固定的字段用 lengthFrom（取另一字段的值作为长度）或 toEnd=true；
3. 校验字段 type 用 crc16_modbus / crc16_ccitt / crc32 / sum8 / sum16，放在最后一帧尾部；
4. 数值字段给合理的 defaultValue；
5. 如果说明书只描述了一种帧，另一个 section 给空数组。

说明书内容：
{name}
{text}
"""


@router.post("/device/parse-spec")
def parse_spec(req: ParseSpecRequest, principal: Principal = Depends(current_principal)):
    warnings = []
    advice = ""
    spec = None
    if (req.text or "").strip():
        try:
            raw = _ask_llm(PARSE_SPEC_PROMPT.format(
                name=req.name or "设备说明书", text=req.text[:12000]))
            parsed = _extract_json(raw)
            if isinstance(parsed, dict) and ("request" in parsed or "response" in parsed):
                spec = parsed
                advice = "已由 AI 从说明书中抽取帧结构，请在前端确认字段偏移与校验方式后保存。"
            else:
                warnings.append("AI 返回内容无法解析为帧结构，已回退到 Modbus RTU 模板")
        except Exception as e:  # noqa: BLE001 离线/限流时降级，不影响主流程
            warnings.append(f"AI 解析不可用（{e}），已回退到 Modbus RTU 模板")
    else:
        warnings.append("未提供说明书文本，已回退到 Modbus RTU 模板")

    if spec is None:
        spec = FALLBACK_SPEC
    name = (spec or {}).get("name") or req.name or "未命名协议"
    return {"name": name, "spec": json.dumps(spec, ensure_ascii=False),
            "advice": advice, "warnings": warnings}


# ==================== 报文分析建议 ====================

ANALYZE_PROMPT = """你是工业通信报文分析专家。根据协议帧定义解析下面的十六进制报文，指出字段含义、是否存在异常，并给出排查建议。

协议定义（JSON）：
{spec}

报文（十六进制，{section}）：{hex}

已按协议定义解析出的字段结果（以此为准，不要自行重新计算校验值，直接引用其中的校验结论）：
{parse}

用户问题：{question}

请输出严格 JSON（不要markdown代码块）：
{{
  "summary": "一句话结论（正常/异常及原因）",
  "diagnostics": [
    {{"level": "error|warn|info", "message": "具体发现", "field": "相关字段名或空"}}
  ],
  "suggestions": ["可执行的排查/处理建议"]
}}
"""


@router.post("/device/analyze-frame")
def analyze_frame(req: AnalyzeFrameRequest, principal: Principal = Depends(current_principal)):
    diagnostics = []
    suggestions = []
    summary = ""
    try:
        raw = _ask_llm(ANALYZE_PROMPT.format(
            spec=req.spec or "{}", section=req.section, hex=req.hex,
            question=req.question or "分析该报文是否正常并给出建议",
            parse=req.parse or "无"))
        parsed = _extract_json(raw)
        if isinstance(parsed, dict):
            summary = str(parsed.get("summary") or "")
            for item in parsed.get("diagnostics") or []:
                if isinstance(item, dict):
                    diagnostics.append({
                        "level": item.get("level") or "info",
                        "message": item.get("message") or "",
                        "field": item.get("field") or "",
                    })
            suggestions = [str(s) for s in parsed.get("suggestions") or []]
    except Exception as e:  # noqa: BLE001
        diagnostics.append({"level": "warn", "message": f"AI 分析不可用：{e}", "field": ""})

    if not summary:
        summary = _local_summary(req.hex)
    if not suggestions:
        suggestions = [
            "核对从站地址、功能码是否与设备实际配置一致",
            "确认校验位与字节序设置与协议一致",
            "若为偶发丢帧，适当增大超时时间或增加重试次数",
        ]
    return {"summary": summary, "diagnostics": diagnostics, "suggestions": suggestions}


def _local_summary(hex_text: str) -> str:
    cleaned = re.sub(r"\s+", "", hex_text or "")
    if not cleaned:
        return "空报文"
    if len(cleaned) % 2 != 0:
        return "报文长度不是整字节，存在格式错误"
    return f"报文长度 {len(cleaned) // 2} 字节，未执行协议级校验（缺少可用协议定义）"


# ==================== 测试方案生成 ====================

PLAN_PROMPT = """你是设备测试工程师。基于下面的协议帧定义，生成一份「发送报文测试方案」，用于验证设备通讯是否正常。

协议帧定义（JSON）：
{spec}

要求：
1. 方案名体现协议用途；
2. 步骤覆盖：基础读帧、边界值（起始地址/数量为 0 或最大值）、异常帧（数量超限）验证设备容错；
3. 每步给出 name、params（覆盖协议默认值中的可变字段）、waitMs、retry、timeoutMs、assertions；
4. assertions 的 field 必须是响应帧字段名，op 支持 eq neq gt lt gte lte contains nonempty exists crc_valid。

输出严格 JSON（不要markdown代码块）：
{{"name": "方案名", "advice": "方案说明", "steps": [{{"name","params","waitMs","retry","timeoutMs","assertions":[{{"field","op","value"}}]}}]}}
"""


@router.post("/device/generate-plan")
def generate_plan(req: GeneratePlanRequest, principal: Principal = Depends(current_principal)):
    try:
        raw = _ask_llm(PLAN_PROMPT.format(spec=req.spec or "{}"))
        parsed = _extract_json(raw)
        if isinstance(parsed, dict) and isinstance(parsed.get("steps"), list) and parsed["steps"]:
            steps = parsed["steps"]
            return {
                "name": parsed.get("name") or req.name or "设备通讯测试方案",
                "advice": parsed.get("advice") or "AI 已生成测试步骤，请确认后保存",
                "steps": json.dumps(steps, ensure_ascii=False),
            }
    except Exception:  # noqa: BLE001
        pass
    steps = _fallback_plan(req.spec or "")
    return {
        "name": req.name or "设备通讯基础测试方案",
        "advice": "AI 不可用，已生成基础测试步骤（含正常帧与异常帧），请确认后保存",
        "steps": json.dumps(steps, ensure_ascii=False),
    }


def _fallback_plan(spec_text: str):
    """无 LLM 时的兜底方案：正常读帧 + 边界值 + 异常帧。"""
    try:
        spec = json.loads(spec_text) if spec_text.strip() else FALLBACK_SPEC
    except Exception:
        spec = FALLBACK_SPEC
    req_fields = {f.get("name"): f for f in (spec.get("request") or [])
                  if isinstance(f, dict) and f.get("name")}
    resp_fields = [f.get("name") for f in (spec.get("response") or [])
                   if isinstance(f, dict) and f.get("name")]
    slave = req_fields.get("slave", {}).get("defaultValue", 1)
    count_field = req_fields.get("count", {})
    count_default = count_field.get("defaultValue", 2)

    def params(**over):
        base = {"slave": slave}
        if count_field:
            base["count"] = count_default
        base.update(over)
        return base

    assert_items = [{"field": "func", "op": "eq", "value": 3}]
    if "byteCount" in resp_fields:
        assert_items.append({"field": "byteCount", "op": "eq", "value": count_default * 2})
    assert_items.append({"field": "crc", "op": "crc_valid", "value": ""})

    return [
        {"name": "正常读帧", "params": params(), "waitMs": 200, "retry": 1,
         "timeoutMs": 1000, "assertions": assert_items},
        {"name": "边界-单寄存器", "params": params(count=1), "waitMs": 200, "retry": 1,
         "timeoutMs": 1000, "assertions": [
             {"field": "func", "op": "eq", "value": 3},
             {"field": "byteCount", "op": "eq", "value": 2},
         ]},
        {"name": "异常-数量超限", "params": params(count=125), "waitMs": 300, "retry": 0,
         "timeoutMs": 1500, "assertions": [
             {"field": "func", "op": "eq", "value": 0x83},
         ]},
    ]
