"""意图分类体系 V2（规范化）：类别互斥、边界清晰、有兜底、可量化评测。

与 intent.py 的关系（不改 intent.py，二者独立可导入）：
  · intent.py 是「线上运行实现」：规则优先 + LLM 兜底，返回中文意图名；
  · 本模块是「分类体系契约」：把 7 类一次讲清（定义 / 触发词 / 反例 / 动作 /
    是否检索 / 优先级），并提供互斥性自检、规则打分分类、人读解释，供文档与评测引用。

面试可直接讲的四条硬约束：
  1. 共 7 类、互斥且完备：6 个领域意图 + 1 个域外兜底，知识问答为默认类。
  2. 规则打分三档权重：精确错误码 0.9 / 专业术语 0.7 / 通用动词 0.4，累加上限 1.0。
  3. 并列最高分取 priority 更小者；置信度 < 0.6 才尝试 LLM，失败保留规则结果。
  4. validate_taxonomy() 自检互斥性（触发词不重复、字段齐全、有兜底、优先级唯一）。

纯标准库实现，不引入新依赖。
"""

from __future__ import annotations

import re

# ---- 权重分档（三档） -------------------------------------------------------
W_ERRCODE = 0.9  # 精确错误码（Err-08 等）
W_TERM = 0.7     # 专业术语 / 领域动作
W_VERB = 0.4     # 通用动词 / 弱信号
MAX_SCORE = 1.0  # 单类累加上限

LLM_THRESHOLD = 0.6  # 规则置信度低于该值才尝试 LLM
DEFAULT_INTENT = "KNOWLEDGE_QA"

# 7 类意图契约：key / name / definition / triggers / counter_examples / action / needs_retrieval / priority
INTENT_SPECS: list[dict] = [
    {
        "key": "FAULT_DIAGNOSIS",
        "name": "故障排查",
        "definition": "定位设备出了什么故障、如何处理（故障码/报警/异常现象）。",
        "triggers": [
            "故障码", "故障", "报警", "告警", "报错", "错误码", "跳闸", "黑屏",
            "花屏", "不亮", "死机", "烧坏", "不计量", "连不上", "断连",
            "无法通信", "无法通讯", "通信失败", "通讯失败", "处理", "怎么办",
        ],
        "counter_examples": [
            "『0.5S 级误差限是多少』是误差计算，不是故障排查：问的是误差限值，未出现任何故障现象。",
            "『RS485 连不上』虽涉及通信，但描述的是设备故障现象（连不上），不是协议解析（未涉及帧/控制码）。",
        ],
        "action": "按故障码表定位原因 → 给出处理步骤",
        "needs_retrieval": True,
        "priority": 1,
    },
    {
        "key": "PROTOCOL_PARSE",
        "name": "协议解析",
        "definition": "解析或构造通信报文、规约字段与校验（帧格式/控制码/数据标识）。",
        "triggers": [
            "帧格式", "控制码", "数据标识", "DI", "DL/T 645", "DL/T 698",
            "报文", "规约", "校验和", "CRC", "MODBUS", "DLMS",
            "通信协议", "通讯协议",
        ],
        "counter_examples": [
            "『RS485 连不上怎么办』是故障排查：它在描述设备连不上的故障现象，而不是解析帧/控制码。",
            "『DL/T 645 是什么』若只问规约概念属知识问答；一旦问『帧格式/控制码/报文』才归协议解析。",
        ],
        "action": "调协议解析工具 + 逐字段解释报文",
        "needs_retrieval": True,
        "priority": 2,
    },
    {
        "key": "ERROR_CALC",
        "name": "误差计算",
        "definition": "计算或判定误差与准确度（误差限/超差/检定/倍率变比/化整）。",
        "triggers": [
            "误差", "误差限", "超差", "准确度", "精度", "检定", "校准",
            "倍率", "变比", "相对误差", "基本误差", "化整", "轻载",
        ],
        "counter_examples": [
            "『表烧了怎么办』是故障排查，不是误差计算：它在问设备故障处理，未涉及误差数值。",
            "『帮我导出上月检定记录』是技能执行：虽含『检定』，但核心诉求是导出（走技能流程）。",
        ],
        "action": "调 calc_meter_error 计算并判定是否超差",
        "needs_retrieval": True,
        "priority": 3,
    },
    {
        "key": "MODEL_SELECT",
        "name": "选型推荐",
        "definition": "按用电需求推荐型号与参数（选型/配多大/推荐型号）。",
        "triggers": [
            "选型", "型号", "参数", "Imax", "In", "适用", "推荐",
            "配多大", "选多大", "多大电流", "怎么选", "选哪", "选什么", "规格",
        ],
        "counter_examples": [
            "『DTZ1352 的 Imax 是多少』是知识问答：只是查某型号的参数值，不是按需求选型。",
            "『电表参数有哪些』是知识问答：罗列参数概念，不含选型诉求。",
        ],
        "action": "调 recommend_meter_model 给出推荐型号与依据",
        "needs_retrieval": True,
        "priority": 4,
    },
    {
        "key": "SKILL_EXEC",
        "name": "技能执行",
        "definition": "需要走企业技能流程的多步操作（导出/批量/生成报告/审核/出具）。",
        "triggers": [
            "导出", "生成报告", "报告", "批量", "审核", "招标", "校准分析",
            "出具", "帮我", "请帮", "执行", "跑一下", "运行", "脚本", "生成",
        ],
        "counter_examples": [
            "『校准是什么』是知识问答：问的是概念，不需要执行流程。",
            "『检定后超差怎么算』是误差计算：核心是计算，不是走技能流程。",
        ],
        "action": "load_skill → 引导到技能中心执行（可能需权限/审批）",
        "needs_retrieval": False,
        "priority": 5,
    },
    {
        "key": "KNOWLEDGE_QA",
        "name": "知识问答",
        "definition": "概念、原理、规范与参数查询（默认类，兜住未命中其它类的领域问题）。",
        "triggers": [
            "是什么", "为什么", "怎么", "如何", "含义", "区别", "定义",
            "原理", "概念", "多少", "是多少", "有哪些", "什么是", "介绍", "查询",
        ],
        "counter_examples": [
            "无（作为默认类，覆盖所有未命中其它类别的领域问题）。",
        ],
        "action": "检索知识库 + 生成回答",
        "needs_retrieval": True,
        "priority": 90,
    },
    {
        "key": "OUT_OF_DOMAIN",
        "name": "域外闲聊",
        "definition": "与电表/计量无关的域外请求（闲聊、通用问答）。",
        "triggers": [
            "天气", "股票", "1加1", "1+1", "你是谁", "写诗", "deepseek",
            "讲个笑话", "你好", "几点", "聊聊天", "谢谢", "再见",
        ],
        "counter_examples": [
            "无（兜底类，仅当无任何领域信号时才命中）。",
        ],
        "action": "走联网检索或直接拒答",
        "needs_retrieval": False,
        "priority": 99,
    },
]

INTENT_KEYS: list[str] = [spec["key"] for spec in INTENT_SPECS]

_SPEC_BY_KEY: dict[str, dict] = {s["key"]: s for s in INTENT_SPECS}
_PRIORITY: dict[str, int] = {s["key"]: s["priority"] for s in INTENT_SPECS}

# 通用动词 / 弱信号集合（权重 0.4）：含通用疑问词、通用动作词，以及「只描述对象、
# 不表达意图」的实体名词（型号/参数/Imax/In/规格）。实体名词单独出现不足以定类，
# 需与意图动词（选型/推荐/配多大…）叠加，才能把「查参数」与「选型」区分开。
# 其余触发词按专业术语 / 领域动作计 0.7。
_GENERIC_TRIGGERS: set[str] = {
    "处理", "怎么办", "怎么", "如何", "是什么", "为什么", "介绍", "查询",
    "帮我", "请帮", "执行", "跑一下", "运行", "脚本", "生成", "多少",
    "型号", "参数", "Imax", "In", "规格",
}

# 精确错误码（0.9）
_ERRCODE_RE = re.compile(r"(?i)err-?\d+")

# 每类的「最易混」对照类（用于 explain 的边界说明）
_CONFUSABLE: dict[str, str] = {
    "FAULT_DIAGNOSIS": "PROTOCOL_PARSE",
    "PROTOCOL_PARSE": "FAULT_DIAGNOSIS",
    "ERROR_CALC": "FAULT_DIAGNOSIS",
    "MODEL_SELECT": "KNOWLEDGE_QA",
    "SKILL_EXEC": "ERROR_CALC",
    "KNOWLEDGE_QA": "MODEL_SELECT",
    "OUT_OF_DOMAIN": "KNOWLEDGE_QA",
}


def spec(key: str) -> dict | None:
    """按 key 取类别定义；不存在返回 None。"""
    return _SPEC_BY_KEY.get(key)


def _normalize(question: str) -> str:
    """归一化：去掉所有空白，使『DL/T 645』『1 + 1』等写法稳定命中。"""
    return re.sub(r"\s+", "", question or "")


def _trigger_pattern(kw: str) -> re.Pattern:
    """把触发词编译成正则：短 ASCII 词加字母边界，避免 DI/In 误命中单词内部。"""
    body_src = kw.replace(" ", "")
    body = re.escape(body_src)
    if re.fullmatch(r"[A-Za-z0-9+]+", body_src):
        return re.compile(rf"(?<![A-Za-z0-9]){body}(?![A-Za-z0-9])", re.IGNORECASE)
    return re.compile(body, re.IGNORECASE)


_TRIGGER_PATTERNS: dict[str, re.Pattern] = {
    kw: _trigger_pattern(kw) for s in INTENT_SPECS for kw in s["triggers"]
}


def _kw_weight(kw: str) -> float:
    """触发词权重：通用动词 0.4，其余（专业术语/领域动作）0.7。"""
    return W_VERB if kw in _GENERIC_TRIGGERS else W_TERM


def _score_intent(s: dict, qnorm: str) -> tuple[float, list[str], list[str]]:
    """单类打分，返回 (score, signals, matched_rules)。"""
    total = 0.0
    signals: list[str] = []
    rules: list[str] = []
    for kw in s["triggers"]:
        if _TRIGGER_PATTERNS[kw].search(qnorm):
            w = _kw_weight(kw)
            total += w
            signals.append(kw)
            rules.append(f"{kw}({w})")
    if s["key"] == "FAULT_DIAGNOSIS":
        m = _ERRCODE_RE.search(qnorm)
        if m:
            total += W_ERRCODE
            signals.append(m.group(0))
            rules.append(f"{m.group(0)}({W_ERRCODE})")
    return min(MAX_SCORE, total), signals, rules


def _score_domain(qnorm: str) -> dict[str, tuple[float, list[str], list[str]]]:
    """所有领域意图（不含域外兜底）的打分结果，仅保留有命中的类。"""
    out: dict[str, tuple[float, list[str], list[str]]] = {}
    for s in INTENT_SPECS:
        if s["key"] == "OUT_OF_DOMAIN":
            continue
        score, signals, rules = _score_intent(s, qnorm)
        if score > 0:
            out[s["key"]] = (score, signals, rules)
    return out


def _score_out(qnorm: str) -> tuple[float, list[str], list[str]]:
    """域外兜底类打分。"""
    return _score_intent(_SPEC_BY_KEY["OUT_OF_DOMAIN"], qnorm)


def _result(key: str, confidence: float, signals: list[str],
            matched_rules: list[str], source: str) -> dict:
    s = _SPEC_BY_KEY[key]
    return {
        "key": key,
        "name": s["name"],
        "confidence": round(confidence, 3),
        "signals": signals,
        "matched_rules": matched_rules,
        "source": source,
    }


def _llm_classify(question: str) -> dict | None:
    """LLM 兜底分类；任何异常（无依赖 / 网络 / 解析失败）返回 None 以降级。"""
    if not question:
        return None
    try:
        from ..llm import make_chat_llm
    except Exception:  # noqa: BLE001 依赖缺失 / 初始化失败 → 降级
        return None

    prompt = taxonomy_text() + f"\n问题：{question}\n意图 key（只输出一个）："
    try:
        llm = make_chat_llm(temperature=0.0, streaming=False)
        out = llm.invoke(prompt)
        text = str(getattr(out, "content", out) or "")
    except Exception:  # noqa: BLE001 网络 / 超时 / 熔断 → 降级
        return None

    for key in INTENT_KEYS:
        if key in text:
            return _result(key, 0.7, [f"llm:{key}"], [f"llm:{key}"], "llm")
    return None


def classify(question: str) -> dict:
    """意图分类，返回 {key, name, confidence, signals, matched_rules, source}。

    决策顺序：
      1. 领域意图打分（三档权重累加，上限 1.0），并列最高分取 priority 更小者；
      2. 无任何领域命中：命中域外词 → OUT_OF_DOMAIN，否则 → KNOWLEDGE_QA（0.3）；
      3. 有领域命中但很弱（<0.6）且域外信号更强 → OUT_OF_DOMAIN；
      4. 领域命中 <0.6 → 尝试 LLM，成功用 LLM 结果，失败保留规则结果。
    """
    question = (question or "").strip()
    qnorm = _normalize(question)
    scores = _score_domain(qnorm)
    out_score, out_signals, out_rules = _score_out(qnorm)

    # 2) 无任何领域命中
    if not scores:
        if out_score > 0:
            return _result("OUT_OF_DOMAIN", out_score, out_signals, out_rules, "rule")
        return _result(DEFAULT_INTENT, 0.3, [], [], "rule")

    # 1) 领域最高分（并列取 priority 更小者）
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1][0], _PRIORITY[kv[0]]))
    best_key, (best_score, best_signals, best_rules) = ranked[0]

    # 3) 弱领域信号被更强的域外信号压过
    if out_score > best_score and best_score < LLM_THRESHOLD:
        return _result("OUT_OF_DOMAIN", out_score, out_signals, out_rules, "rule")

    # 4) 规则不确定 → LLM 兜底
    if best_score < LLM_THRESHOLD:
        llm = _llm_classify(question)
        if llm is not None:
            return llm

    return _result(best_key, best_score, best_signals, best_rules, "rule")


def explain(question: str) -> str:
    """人读的分类解释：判为哪类、命中什么、置信度、动作、以及为何不属于最易混类。"""
    qnorm = _normalize(question)
    scores = _score_domain(qnorm)
    out_score, out_signals, _ = _score_out(qnorm)
    res = classify(question)
    key = res["key"]
    s = _SPEC_BY_KEY[key]

    parts: list[str] = []
    if res["source"] == "llm":
        parts.append(f"判为{s['name']}（{key}）：规则不确定，由 LLM 判定，置信度 {res['confidence']}")
    elif key in scores:
        _, _, rules = scores[key]
        parts.append(
            f"判为{s['name']}（{key}）：命中 {'、'.join(rules)}，置信度 {res['confidence']}"
        )
    elif key == "OUT_OF_DOMAIN":
        hit = "、".join(out_signals) or "（域外词）"
        parts.append(
            f"判为{s['name']}（{key}）：命中域外词 {hit}，置信度 {res['confidence']}"
        )
    else:
        parts.append(
            f"判为{s['name']}（{key}）：无触发词命中，按默认类处理，置信度 {res['confidence']}"
        )

    parts.append(f"动作：{s['action']}；是否检索：{'是' if s['needs_retrieval'] else '否'}")

    comp = _CONFUSABLE.get(key)
    if comp and comp != key:
        cname = _SPEC_BY_KEY[comp]["name"]
        if comp in scores:
            csc, csigs, _ = scores[comp]
            parts.append(
                f"不判为{cname}：虽有信号（{'、'.join(csigs)}）得 {round(csc, 2)}，低于本类"
            )
        else:
            trig = "、".join(_SPEC_BY_KEY[comp]["triggers"][:3])
            parts.append(f"不属于{cname}：未出现其触发词（{trig}）")

    return "；".join(parts) + "。"


def validate_taxonomy() -> dict:
    """互斥性 / 完备性自检，返回 {ok, issues}。

    检查项：
      ① 任意两类的 triggers 是否含完全相同字符串（破坏互斥）；
      ② 每类是否具备 definition / triggers / action（及全部 8 个字段）；
      ③ 是否有域外兜底类与默认类；
      ④ priority 是否唯一。
    """
    issues: list[str] = []
    required = (
        "key", "name", "definition", "triggers", "counter_examples",
        "action", "needs_retrieval", "priority",
    )

    # ② 字段齐全
    for s in INTENT_SPECS:
        key = s.get("key", "?")
        for f in required:
            if f not in s:
                issues.append(f"类别 {key} 缺少字段 {f}")
        if not s.get("definition"):
            issues.append(f"类别 {key} 缺少一句话定义 definition")
        if not s.get("triggers"):
            issues.append(f"类别 {key} 缺少触发词 triggers")
        if not s.get("action"):
            issues.append(f"类别 {key} 缺少动作 action")

    # ① 触发词跨类重复
    seen: dict[str, str] = {}
    for s in INTENT_SPECS:
        for t in s.get("triggers", []):
            owner = seen.get(t)
            if owner is not None and owner != s["key"]:
                issues.append(f"触发词 '{t}' 同时属于 {owner} 与 {s['key']}，破坏互斥性")
            else:
                seen[t] = s["key"]

    # ③ 兜底类与默认类
    keys = {s["key"] for s in INTENT_SPECS}
    if "OUT_OF_DOMAIN" not in keys:
        issues.append("缺少域外兜底类 OUT_OF_DOMAIN")
    if DEFAULT_INTENT not in keys:
        issues.append(f"缺少默认类 {DEFAULT_INTENT}")

    # ④ 优先级唯一
    priorities = [s["priority"] for s in INTENT_SPECS]
    if len(priorities) != len(set(priorities)):
        issues.append("priority 存在重复，无法稳定裁决并列")

    return {"ok": not issues, "issues": issues}


def taxonomy_table() -> str:
    """Markdown 分类表（类别 / 一句话定义 / 触发词 / 动作 / 是否检索）。"""
    lines = [
        "| 类别 | 一句话定义 | 触发词 | 动作 | 是否检索 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for s in sorted(INTENT_SPECS, key=lambda x: x["priority"]):
        trig = "、".join(s["triggers"][:6])
        if len(s["triggers"]) > 6:
            trig += "…"
        need = "是" if s["needs_retrieval"] else "否"
        lines.append(
            f"| {s['name']}（{s['key']}） | {s['definition']} | {trig} | {s['action']} | {need} |"
        )
    return "\n".join(lines)


def taxonomy_text() -> str:
    """给 LLM 的提示词片段：列出 7 类 + 定义，强调互斥与兜底顺序。"""
    lines = [
        "你是电表企业知识库的意图识别助手。请把用户问题归入下面 7 类之一，"
        "类别互斥，只输出一个 key（不要解释）：",
    ]
    for s in sorted(INTENT_SPECS, key=lambda x: x["priority"]):
        lines.append(f"- {s['key']}（{s['name']}）：{s['definition']}")
    lines.append(
        "判定顺序：优先匹配具体领域意图；仅当无任何领域信号时才判 OUT_OF_DOMAIN；"
        "其余未命中的领域问题默认归 KNOWLEDGE_QA。"
    )
    return "\n".join(lines)
