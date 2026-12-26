"""意图识别与纠错（规则优先，LLM 兜底；纯标准库）。

为什么规则优先：电表领域问题形态固定（故障码、规约号、误差、选型），
正则命中快、准、零成本；只有规则无法判定时才调用 LLM，且失败自动降级。
"""

from __future__ import annotations

import re

# 七类意图
INTENTS = [
    "知识问答",
    "故障排查",
    "协议解析",
    "误差计算",
    "选型推荐",
    "技能执行",
    "域外闲聊",
]

DEFAULT_INTENT = "知识问答"

# 规则置信度低于该阈值时，才尝试 LLM 分类。
# 运行时以 config.INTENT["llm_threshold"] 为准（支持页面热改），这里只是兜底默认值。
LLM_THRESHOLD = 0.6

# top-1 与 top-2 规则分差不超过该值时标记 ambiguous（供上层决定是否澄清反问）。
# 运行时以 config.INTENT["ambiguous_margin"] 为准。
AMBIGUOUS_MARGIN = 0.1

# 规则：intent -> [(正则, 权重)]；同一意图多命中累加（上限 1.0）
_INTENT_RULES: list[tuple[str, list[tuple[str, float]]]] = [
    (
        "故障排查",
        [
            (r"(?i)err-?\d+", 0.9),
            (r"故障码|故障|报警|告警|报错|错误码", 0.7),
            (r"跳闸|黑屏|花屏|不亮|无法通信|无法通讯|通讯故障|显示异常|死机|烧坏"
            r"|连不上|通信失败|通讯失败|断连", 0.6),
            # 「屏幕黑了 / 屏不亮」这类口语说法不含「黑屏」二字，单列一条
            (r"屏幕.{0,3}(黑|暗|不亮|花|闪)|屏.{0,2}(黑|不亮)", 0.6),
        ],
    ),
    (
        "协议解析",
        [
            (r"帧格式|控制码|数据标识|DI\b", 0.8),
            (r"DL\s*/?\s*T\s*645|DL\s*/?\s*T\s*698|报文|规约", 0.7),
            (r"MODBUS|DLMS|通信协议|通讯协议", 0.6),
        ],
    ),
    (
        "误差计算",
        [
            (r"误差|超差|准确度|精度", 0.7),
            (r"检定|校准|倍率|变比|互感器", 0.6),
            (r"相对误差|基本误差|化整|轻载", 0.6),
            # 「0.5S 和 1.0 级区别」这类问准确度等级差异的说法
            (r"准确度等级|精度等级|[sS]\s*级|级.{0,2}(区别|不同|差异|哪个)", 0.6),
        ],
    ),
    (
        "选型推荐",
        [
            (r"选型|型号|规格", 0.7),
            (r"参数|配置|推荐|怎么选|选哪|选什么", 0.6),
        ],
    ),
    (
        "技能执行",
        [
            (r"帮我|请帮|执行|生成|导出|跑一下|运行|写一个|脚本", 0.7),
            (r"查询|统计|汇总|报表|计算一下", 0.5),
        ],
    ),
    (
        "知识问答",
        [
            # 接线 / 安装类问题：既不是故障也不是协议，走检索问答
            (r"接线|接线图|接线方式|怎么接|如何接|接线端子", 0.6),
            (r"是什么|有哪些|介绍一下|讲解一下|怎么回事", 0.5),
        ],
    ),
    (
        "域外闲聊",
        [
            (
                r"你好|您好|你是谁|你叫什么|讲个笑话|天气|几点|1\s*加\s*1|1\s*\+\s*1"
                r"|等于几|聊聊天|谢谢|再见|晚安",
                0.8,
            ),
        ],
    ),
]

_COMPILED: list[tuple[str, list[tuple[re.Pattern, float]]]] = [
    (intent, [(re.compile(p), w) for p, w in rules]) for intent, rules in _INTENT_RULES
]

# 各意图的 query 改写扩展词（提升召回）
_INTENT_EXPANSIONS = {
    "故障排查": "故障码 报警 处理",
    "协议解析": "DL/T 645 帧格式 数据标识",
    "误差计算": "误差 准确度等级 检定规程",
    "选型推荐": "选型 技术参数 型号",
    "技能执行": "操作步骤 执行",
}

# 召回文档的类别提示（用于检测「问题意图 vs 召回内容」错配）
_DOC_CATEGORY_HINTS: list[tuple[str, tuple[str, ...]]] = [
    ("故障排查", ("故障", "报警", "告警", "错误码", "err")),
    ("协议解析", ("规约", "协议", "645", "698", "报文")),
    ("误差计算", ("误差", "检定", "校准")),
    ("选型推荐", ("选型", "参数", "型号")),
    ("知识问答", ("接线", "安装", "布线")),
]


def _rule_scores(question: str) -> tuple[dict[str, float], dict[str, list[str]]]:
    """规则打分：返回 (各意图得分, 各意图命中片段)。"""
    scores: dict[str, float] = {}
    signals: dict[str, list[str]] = {}
    for intent, rules in _COMPILED:
        total = 0.0
        hits: list[str] = []
        for rx, weight in rules:
            m = rx.search(question)
            if m:
                total += weight
                hits.append(m.group(0))
        if hits:
            scores[intent] = min(1.0, total)
            signals[intent] = hits
    return scores, signals


def _rule_classify(question: str) -> tuple[str, float, list[str]]:
    """纯规则分类，返回 (intent, confidence, signals)。"""
    scores, signals = _rule_scores(question)
    if not scores:
        return DEFAULT_INTENT, 0.0, []
    best = max(scores, key=lambda k: scores[k])
    return best, scores[best], signals[best]


def _intent_config() -> tuple[float, float]:
    """读运行时的意图阈值配置（config.INTENT），读不到用模块默认值。"""
    try:
        from ..config import INTENT

        return (
            float(INTENT.get("llm_threshold", LLM_THRESHOLD)),
            float(INTENT.get("ambiguous_margin", AMBIGUOUS_MARGIN)),
        )
    except Exception:  # noqa: BLE001 配置不可用时退回默认
        return LLM_THRESHOLD, AMBIGUOUS_MARGIN


def _is_ambiguous(scores: dict[str, float], margin: float) -> bool:
    """top-1 与 top-2 分差 ≤ margin 时视为「两类都说得通」，标记歧义。"""
    if len(scores) < 2:
        return False
    top = sorted(scores.values(), reverse=True)
    return (top[0] - top[1]) <= margin


def _llm_classify(question: str) -> tuple[str, float, list[str]] | None:
    """LLM 兜底分类；任何异常（无依赖 / 网络 / 解析失败）返回 None 以降级。"""
    if not question:
        return None
    try:
        from ..llm import make_chat_llm
    except Exception:  # noqa: BLE001 依赖缺失 / 初始化失败 → 降级
        return None

    prompt = (
        "你是电表企业知识库的意图识别助手。请把用户问题归入下面意图之一，"
        f"只输出意图名称（不要解释）：{'、'.join(INTENTS)}。\n"
        f"问题：{question}\n意图："
    )
    try:
        llm = make_chat_llm(temperature=0.0, streaming=False)
        out = llm.invoke(prompt)
        text = str(getattr(out, "content", out) or "")
    except Exception:  # noqa: BLE001 网络 / 超时 / 熔断 → 降级
        return None

    for intent in INTENTS:
        if intent in text:
            return intent, 0.7, [f"llm:{intent}"]
    return None


def classify_intent(question: str) -> dict:
    """意图分类。

    返回 {intent, confidence, signals, source, ambiguous}：
      · 规则命中且 confidence≥阈值 → source="rule"；
      · 规则不确定（<阈值）→ 尝试 LLM，成功 source="llm"，失败保留规则结果；
      · ambiguous=True 表示 top-1 与 top-2 分差很小（两类都说得通），
        供上层决定是否先澄清反问——本函数只标记，不改变返回的意图。
    """
    question = (question or "").strip()
    threshold, margin = _intent_config()
    scores, _ = _rule_scores(question)
    intent, confidence, signals = _rule_classify(question)
    source = "rule"
    ambiguous = _is_ambiguous(scores, margin)
    if confidence < threshold:
        llm_result = _llm_classify(question)
        if llm_result is not None:
            intent, confidence, signals = llm_result
            source = "llm"
            ambiguous = False  # LLM 已给出单一结论，不再标记歧义
    return {
        "intent": intent,
        "confidence": round(confidence, 3),
        "signals": signals,
        "source": source,
        "ambiguous": ambiguous,
    }


def _ctx_name(ctx) -> str:
    if isinstance(ctx, str):
        return ""
    if isinstance(ctx, dict):
        return str(ctx.get("file_name") or ctx.get("rel_path") or ctx.get("name") or "")
    md = getattr(ctx, "metadata", None)
    if isinstance(md, dict):
        return str(md.get("file_name") or md.get("rel_path") or "")
    return ""


def _ctx_text(ctx) -> str:
    if isinstance(ctx, str):
        return ctx
    if isinstance(ctx, dict):
        return str(ctx.get("text") or ctx.get("content") or "")
    text = getattr(ctx, "text", None)
    if text:
        return str(text)
    md = getattr(ctx, "metadata", None) or {}
    return str(md.get("parent_text") or "")


def _intent_from_docs(retrieved) -> str | None:
    """从召回内容推断其所属类别（用于错配检测）。"""
    names = " ".join(n for n in (_ctx_name(r) for r in retrieved) if n)
    joined = names or " ".join(_ctx_text(r)[:200] for r in retrieved)
    if not joined:
        return None
    for intent, hints in _DOC_CATEGORY_HINTS:
        if any(h in joined for h in hints):
            return intent
    return None


def detect_intent_mismatch(question: str, intent: str, retrieved) -> dict:
    """检测「问题意图」与「召回内容」错配。

    典型信号：问题明显是故障码，但召回文档全是接线/安装类。
    返回 {mismatch, reason, suggested_intent}；suggested_intent 为召回内容对应的意图。
    """
    result = {"mismatch": False, "reason": "", "suggested_intent": intent}
    if not retrieved:
        return result
    doc_intents = [d for d in (_intent_from_docs([r]) for r in retrieved) if d]
    if not doc_intents:
        return result
    # 问题意图为具体意图，但召回文档无一属于该意图 → 判定错配
    if intent != DEFAULT_INTENT and intent not in doc_intents:
        counts: dict[str, int] = {}
        for d in doc_intents:
            counts[d] = counts.get(d, 0) + 1
        suggested = max(counts, key=lambda k: counts[k])
        result["mismatch"] = True
        result["reason"] = (
            f"问题意图为「{intent}」，但召回文档属于「{'/'.join(sorted(counts))}」类，"
            "检索结果与问题不匹配"
        )
        result["suggested_intent"] = suggested
    return result


def rewrite_query(question: str, intent: str) -> str:
    """按意图改写 query，追加领域扩展词以提升召回。"""
    q = (question or "").strip()
    expansion = _INTENT_EXPANSIONS.get(intent)
    if not expansion:
        return q
    return f"{q} {expansion}"
