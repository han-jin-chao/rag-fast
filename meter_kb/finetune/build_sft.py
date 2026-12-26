"""SFT 数据构造：确定性模板增强 + ShareGPT / DPO 格式转换。

增强数据全部由「工具 → 问题模板 + 参数槽位」生成，参数与问题严格一致
（报文里的十六进制串就是 args.frame，误差计算里的数值就是 args 里的数字），
因此可以直接用于工具选择 / 参数抽取的监督训练。
"""

from __future__ import annotations

import hashlib
import json
import random

from .schema import ToolSpec, get_tool_spec, load_tool_specs

# 每个工具生成的合成样本数（12 个工具 × 24 = 288 条，加 16 条人工样本共 304 条）
PER_TOOL = 24

TOOL_GROUPS = {
    "search_meter_kb": "知识检索",
    "list_related_files": "知识检索",
    "search_fault_cases": "故障案例",
    "compare_documents": "文件对比",
    "recommend_meter_model": "选型推荐",
    "check_protocol_frame": "协议解析",
    "parse_protocol_frame": "协议解析",
    "build_protocol_frame": "协议解析",
    "calc_meter_error": "误差计算",
    "list_skills": "技能",
    "load_skill": "技能",
    "web_search": "联网",
}

# ---------------------------------------------------------------- 检索类


def _gen_search_meter_kb(rng: random.Random, limit: int) -> list[tuple[str, dict]]:
    models = [
        "0.5S 级三相四线智能电表",
        "1.0 级单相电子式电能表",
        "三相四线费控智能电表",
        "0.2S 级高压计量电表",
        "多费率复费率电表",
        "载波通信电表",
        "rs485 接口电表",
        "预付费电表",
    ]
    topics = [
        "基本误差限",
        "启动电流",
        "潜动试验",
        "最大需量",
        "时钟精度",
        "电压回路功耗",
        "通信速率",
        "数据标识",
    ]
    templates = [
        "{m}的{t}是多少？",
        "请问{m}的{t}在检定规程里怎么规定？",
        "{m}的{t}应该查阅哪份资料？",
        "{t}不合格时{m}如何处理？",
        "{m}支持{t}吗？",
    ]
    items = [
        template.format(m=model, t=topic)
        for template in templates
        for model in models
        for topic in topics
    ]
    rng.shuffle(items)
    return [(question, {"question": question}) for question in items[:limit]]


def _gen_list_related_files(rng: random.Random, limit: int) -> list[tuple[str, dict]]:
    models = [
        "0.5S 级三相四线智能电表",
        "单相电子式电能表",
        "三相四线费控电表",
        "0.2S 级高压计量电表",
        "多费率电表",
        "载波通信电表",
        "rs485 接口电表",
        "预付费电表",
    ]
    topics = ["基本误差限", "接线方式", "通信协议", "故障处理", "选型参数", "检定流程"]
    templates = [
        "有哪些文档介绍了{m}的{t}？",
        "帮我找一下关于{m}的{t}的资料文件名。",
        "{m}的{t}相关的说明书有哪些？",
    ]
    items = [
        template.format(m=model, t=topic)
        for template in templates
        for model in models
        for topic in topics
    ]
    rng.shuffle(items)
    return [(question, {"question": question}) for question in items[:limit]]


# ---------------------------------------------------------------- 故障案例


def _gen_search_fault_cases(rng: random.Random, limit: int) -> list[tuple[str, dict]]:
    faults = [
        "Err-08",
        "Err-02",
        "Err-04",
        "Err-11",
        "黑屏",
        "花屏",
        "抄表失败",
        "通信中断",
        "时钟偏差",
        "电池欠压",
        "继电器不动作",
        "脉冲不计量",
    ]
    templates = [
        "电表出现{f}是什么原因？",
        "{f}故障怎么处理？",
        "现场电表{f}，应该检查哪些地方？",
    ]
    items = [
        (template.format(f=fault), {"keyword": fault})
        for template in templates
        for fault in faults
    ]
    rng.shuffle(items)
    return items[:limit]


# ---------------------------------------------------------------- 文件对比


def _gen_compare_documents(rng: random.Random, limit: int) -> list[tuple[str, dict]]:
    pairs = [
        ("DL/T 645", "DL/T 698"),
        ("DL/T 645-2007", "DL/T 645-1997"),
        ("GB/T 17215", "DL/T 645"),
        ("Q/GDW 1354", "Q/GDW 1365"),
        ("0.5S 级", "0.5 级"),
    ]
    topics = ["帧结构", "报文格式", "校验方式", "数据标识", "通信速率", "误差限"]
    templates = [
        "{a} 和 {b} 在{t}上有什么区别？",
        "对比 {a} 与 {b} 的{t}差异。",
        "{a} 与 {b} 关于{t}的说法是否一致？",
    ]
    items = [
        template.format(a=first, b=second, t=topic)
        for template in templates
        for first, second in pairs
        for topic in topics
    ]
    rng.shuffle(items)
    return [(question, {"topic": question}) for question in items[:limit]]


# ---------------------------------------------------------------- 选型推荐


def _gen_recommend_meter_model(rng: random.Random, limit: int) -> list[tuple[str, dict]]:
    requirements = [
        "三相四线、0.5S 级、4G 通信、预付费",
        "单相、1.0 级、rs485 通信、红外",
        "三相三线、0.2S 级、载波通信",
        "三相四线、1.0 级、蓝牙、复费率",
        "单相、2.0 级、预付费、磁保持继电器",
        "三相四线、0.5 级、485 通信、需量记录",
    ]
    templates = [
        "需要{r}的电表，推荐哪些型号？",
        "现场要用{r}，有哪些型号可选？",
        "请推荐满足{r}的电能表型号。",
        "我们要采购{r}的电表，选哪个型号？",
    ]
    items = [
        template.format(r=requirement)
        for template in templates
        for requirement in requirements
    ]
    rng.shuffle(items)
    return [(question, {"requirements": question}) for question in items[:limit]]


# ---------------------------------------------------------------- 协议类


def _make_frame(rng: random.Random) -> str:
    """构造一帧合法的 DL/T 645 读数据报文（十六进制字符串，含空格）。"""
    address = [
        0x00,
        0x00,
        0x00,
        rng.randint(0x10, 0x99),
        rng.randint(0x00, 0xFF),
        rng.randint(0x01, 0xFF),
    ]
    control = rng.choice([0x11, 0x12, 0x13, 0x14])
    data = [rng.randint(0x00, 0xFF) for _ in range(4)]
    body = [0x68] + address + [0x68, control, len(data)] + data
    checksum = sum(body) & 0xFF
    return " ".join(f"{byte:02X}" for byte in body + [checksum, 0x16])


def _distinct_frames(rng: random.Random, count: int) -> list[str]:
    """生成 count 帧互不相同的报文。"""
    frames: list[str] = []
    seen: set[str] = set()
    while len(frames) < count:
        frame = _make_frame(rng)
        if frame in seen:
            continue
        seen.add(frame)
        frames.append(frame)
    return frames


def _gen_check_protocol_frame(rng: random.Random, limit: int) -> list[tuple[str, dict]]:
    templates = [
        "请校验这段 {p} 报文是否合法：{frame}",
        "帮我检查报文 {frame} 的帧结构与校验和（{p}）。",
        "{p} 报文 {frame} 校验通过吗？",
    ]
    result: list[tuple[str, dict]] = []
    for index, frame in enumerate(_distinct_frames(rng, limit)):
        question = templates[index % len(templates)].format(p="DL/T 645", frame=frame)
        result.append((question, {"frame": frame, "protocol": "DL/T 645"}))
    return result


def _gen_parse_protocol_frame(rng: random.Random, limit: int) -> list[tuple[str, dict]]:
    templates = [
        "请解析这段 {p} 报文：{frame}",
        "这段 {p} 报文 {frame} 各字段分别是什么？",
        "解读 {p} 报文 {frame}，给出通信地址、控制码与数据标识。",
    ]
    result: list[tuple[str, dict]] = []
    for index, frame in enumerate(_distinct_frames(rng, limit)):
        question = templates[index % len(templates)].format(p="DL/T 645", frame=frame)
        result.append((question, {"frame": frame, "protocol": "DL/T 645"}))
    return result


def _gen_build_protocol_frame(rng: random.Random, limit: int) -> list[tuple[str, dict]]:
    templates = [
        "请按 {p} 构造一帧读数据报文：通信地址 {a}，控制码 {c}，数据标识 {d}。",
        "帮我生成 {p} 读数据帧，地址 {a}，控制码 {c}，DI {d}。",
        "构造 {p} 报文，地址 {a}，控制码为 {c}，数据域 {d}。",
    ]
    controls = ["11", "12", "13", "14", "15"]
    data_hexes = ["00000100", "00000200", "00000400", "00010100", "00020100"]
    result: list[tuple[str, dict]] = []
    for index in range(limit):
        address = f"{rng.randint(1, 99999999999):012d}"
        control = controls[index % len(controls)]
        data_hex = data_hexes[index % len(data_hexes)]
        question = templates[index % len(templates)].format(
            p="DL/T 645", a=address, c=control, d=data_hex
        )
        result.append(
            (
                question,
                {
                    "address": address,
                    "control": control,
                    "data_hex": data_hex,
                    "protocol": "DL/T 645",
                },
            )
        )
    return result


# ---------------------------------------------------------------- 误差计算


def _gen_calc_meter_error(rng: random.Random, limit: int) -> list[tuple[str, dict]]:
    templates = [
        "标准表折算值 {s}、被检表示值 {t}，{c} 级电表，计算相对误差并判定是否合格。",
        "{c} 级电表，标准表折算值 {s}，被检表示值 {t}，误差是多少？是否超差？",
        "标准表折算值 {s} 与被检表示值 {t}，准确度等级 {c} 级，判定是否合格。",
    ]
    classes = ["0.2S", "0.5S", "0.5", "1.0", "1.0", "2.0"]
    standards = [2.0, 2.5, 5.0, 10.0, 20.0, 50.0, 100.0, 220.0, 380.0, 1000.0]
    errors = [0.1, 0.12, 0.18, 0.25, 0.35, 0.45, 0.55, 0.7, 0.9, 1.2, 1.6, 2.2]
    combos = [
        (accuracy_class, standard, error)
        for accuracy_class in classes
        for standard in standards
        for error in errors
    ]
    rng.shuffle(combos)
    result: list[tuple[str, dict]] = []
    for index, (accuracy_class, standard, error) in enumerate(combos[:limit]):
        tested = round(standard * (1 + error / 100), 3)
        question = templates[index % len(templates)].format(
            s=f"{standard:g}", t=f"{tested:g}", c=accuracy_class
        )
        result.append(
            (
                question,
                {
                    "standard_value": standard,
                    "tested_value": tested,
                    "accuracy_class": accuracy_class,
                },
            )
        )
    return result


# ---------------------------------------------------------------- 技能类


def _gen_list_skills(rng: random.Random, limit: int) -> list[tuple[str, dict]]:
    bases = [
        "当前平台有哪些可用的企业技能？",
        "有哪些企业级 Skill 可以调用？",
        "帮我列一下当前可用的技能清单。",
        "平台技能目录里都有哪些技能？",
        "当前能用的技能有哪些？",
        "请列出所有可用的企业技能。",
        "当前环境提供哪些技能？",
        "技能列表里有什么？",
        "你能使用哪些企业技能？",
        "现在有哪些 skill 可用？",
        "帮我看看平台挂了哪些技能。",
        "平台支持哪些企业技能？",
    ]
    prefixes = ["", "请问，", "麻烦", "请"]
    items = [prefix + base for prefix in prefixes for base in bases]
    rng.shuffle(items)
    return [(question, {}) for question in items[:limit]]


def _gen_load_skill(rng: random.Random, limit: int) -> list[tuple[str, dict]]:
    skills = [
        "bid_review",
        "fault_diagnosis",
        "meter_selection",
        "calibration_analysis",
        "report_generation",
    ]
    templates = [
        "请加载 {s} 技能的操作规范。",
        "读取 {s} 技能的完整流程说明。",
        "{s} 技能的标准流程是什么？请先加载该技能。",
        "{s} 技能怎么用？请先加载。",
        "我需要 {s} 技能的操作规范，请读取。",
    ]
    items = [
        (template.format(s=skill), {"skill_id": skill})
        for template in templates
        for skill in skills
    ]
    rng.shuffle(items)
    return items[:limit]


# ---------------------------------------------------------------- 联网类


def _gen_web_search(rng: random.Random, limit: int) -> list[tuple[str, dict]]:
    topics = [
        "今天北京的天气",
        "最新新能源汽车补贴政策",
        "本周人民币汇率走势",
        "2026 年居民电价调整",
        "人工智能最新进展",
        "今天是星期几",
        "上海明天会下雨吗",
        "最新个人所得税起征点",
        "全国高速公路免费时间",
        "近期油价调整窗口",
    ]
    templates = ["{t}？", "帮我查一下{t}。", "{t}，有最新消息吗？"]
    items = [template.format(t=topic) for template in templates for topic in topics]
    rng.shuffle(items)
    return [(question, {"query": question}) for question in items[:limit]]


_GENERATORS = {
    "search_meter_kb": _gen_search_meter_kb,
    "list_related_files": _gen_list_related_files,
    "search_fault_cases": _gen_search_fault_cases,
    "compare_documents": _gen_compare_documents,
    "recommend_meter_model": _gen_recommend_meter_model,
    "check_protocol_frame": _gen_check_protocol_frame,
    "parse_protocol_frame": _gen_parse_protocol_frame,
    "build_protocol_frame": _gen_build_protocol_frame,
    "calc_meter_error": _gen_calc_meter_error,
    "list_skills": _gen_list_skills,
    "load_skill": _gen_load_skill,
    "web_search": _gen_web_search,
}


def augment(samples: list[dict], seed: int = 42, per_tool: int = PER_TOOL) -> list[dict]:
    """确定性模板增强：原样本 + 每个工具 per_tool 条合成样本。

    同一 seed 下输出完全一致（随机数只用于打乱候选组合的顺序）。
    """
    rng = random.Random(seed)
    originals: list[dict] = []
    for sample in samples:
        item = dict(sample)
        item.setdefault("synthetic", False)
        originals.append(item)

    synthetic: list[dict] = []
    for tool in sorted(_GENERATORS):
        for index, (question, args) in enumerate(_GENERATORS[tool](rng, per_tool)):
            synthetic.append(
                {
                    "source": "synthetic",
                    "id": f"syn_{tool}_{index:02d}",
                    "group": TOOL_GROUPS.get(tool, "其他"),
                    "question": question,
                    "tools": [tool],
                    "args": args,
                    "difficulty": "synthetic",
                    "synthetic": True,
                }
            )
    return originals + synthetic


# ---------------------------------------------------------------- 格式转换


def build_system_prompt(specs: list[ToolSpec] | None = None) -> str:
    """构造 system 提示：工具清单 + 只输出一个工具调用 JSON 的规则。"""
    specs = specs or load_tool_specs()
    lines = ["你是电表知识库 Agent 的工具调用器。可用工具："]
    for spec in specs:
        params = "、".join(spec.params) if spec.params else "无"
        lines.append(f"- {spec.name}：{spec.description} 参数：{params}")
    lines.append(
        '只输出一个工具调用 JSON，格式：{"name": "工具名", "arguments": {参数}}；'
        "不要输出解释，不要一次调用多个工具。"
    )
    return "\n".join(lines)


def to_sharegpt(sample: dict, specs: list[ToolSpec] | None = None) -> dict:
    """转成 ShareGPT 三轮对话：system / human / gpt（gpt 内容是工具调用 JSON）。"""
    tool = (sample.get("tools") or [""])[0]
    call = {"name": tool, "arguments": sample.get("args") or {}}
    return {
        "conversations": [
            {"from": "system", "value": build_system_prompt(specs)},
            {"from": "human", "value": sample.get("question", "")},
            {"from": "gpt", "value": json.dumps(call, ensure_ascii=False)},
        ]
    }


def _stable_index(text: str, size: int) -> int:
    """稳定哈希取模（跨进程可复现，不依赖内置 hash 的随机种子）。"""
    digest = hashlib.sha1(text.encode("utf-8")).hexdigest()
    return int(digest[:8], 16) % size


def _wrong_tool(sample: dict, specs: list[ToolSpec]) -> str:
    """按稳定哈希挑一个与正确答案不同的工具。"""
    names = [spec.name for spec in specs]
    current = (sample.get("tools") or [""])[0]
    index = _stable_index(current + (sample.get("id") or ""), len(names))
    for offset in range(len(names)):
        candidate = names[(index + offset) % len(names)]
        if candidate != current:
            return candidate
    return current


def to_dpo(sample: dict, specs: list[ToolSpec] | None = None) -> dict:
    """构造「正确 vs 错误」偏好对，错误样本覆盖三种真实错误模式。

    error_type: wrong_tool（选错工具）/ missing_required（缺必填参数）/
                wrong_type（参数类型错）
    """
    specs = specs or load_tool_specs()
    tool = (sample.get("tools") or [""])[0]
    args = dict(sample.get("args") or {})
    spec = get_tool_spec(tool)
    chosen = json.dumps({"name": tool, "arguments": args}, ensure_ascii=False)

    error_types = ["wrong_tool", "missing_required", "wrong_type"]
    error_type = error_types[_stable_index(sample.get("id") or tool, len(error_types))]

    rejected_name = tool
    rejected_args = dict(args)
    if error_type == "wrong_tool":
        rejected_name = _wrong_tool(sample, specs)
    elif error_type == "missing_required" and spec and spec.required_params:
        rejected_args.pop(spec.required_params[0], None)
    elif error_type == "wrong_type" and rejected_args:
        key = sorted(rejected_args)[0]
        value = rejected_args[key]
        rejected_args[key] = "not-a-number" if isinstance(value, (int, float)) else 123
    else:
        error_type = "wrong_tool"
        rejected_name = _wrong_tool(sample, specs)

    return {
        "prompt": sample.get("question", ""),
        "chosen": chosen,
        "rejected": json.dumps(
            {"name": rejected_name, "arguments": rejected_args}, ensure_ascii=False
        ),
        "error_type": error_type,
    }
