"""意图识别与错配检测（规则优先，LLM 兜底接入点；纯标准库）。

项目B 业务意图（6 类，互斥且完备）：
  product_query   商品咨询：型号 / 价格 / 库存 / 交期 / 参数 / 认证
  material        素材需求：规格书 / 图片 / 宣传文案 / 资料包
  sales_log       销售日志：会话记录 / 通话记录 / 话术质检 / 复盘
  spec_sync       规格同步：商品资料同步 / 批量导入 / 落库 / 覆盖更新
  chitchat        闲聊：问候 / 致谢 / 寒暄
  out_of_domain   域外：与工业品销售无关的请求（天气 / 股票 / 写诗 / 算术）

规则为什么优先：工业品售前问题形态固定（型号、认证、规格、交期），
关键词打分毫秒级、可解释、零成本；只有规则置信度 < 0.6 才尝试 LLM，
且 LLM 未开启 / 缺依赖 / 超时一律降级回规则结论。

可调开关（os.environ，默认值写死）：
  RAG_GUARD_LLM_INTENT  默认 "0"；置 "1" 才允许规则不确定时调 LLM 兜底
"""

from __future__ import annotations

import os
import re
from enum import Enum

# 规则置信度低于该阈值时，才尝试 LLM 分类
LLM_THRESHOLD = 0.6


class Intent(str, Enum):
    """项目B 业务意图枚举（值即对外返回的字符串 key）。"""

    PRODUCT_QUERY = "product_query"
    MATERIAL = "material"
    SALES_LOG = "sales_log"
    SPEC_SYNC = "spec_sync"
    CHITCHAT = "chitchat"
    OUT_OF_DOMAIN = "out_of_domain"


INTENTS: list[str] = [item.value for item in Intent]

INTENT_NAMES: dict[str, str] = {
    Intent.PRODUCT_QUERY.value: "商品咨询",
    Intent.MATERIAL.value: "素材需求",
    Intent.SALES_LOG.value: "销售日志",
    Intent.SPEC_SYNC.value: "规格同步",
    Intent.CHITCHAT.value: "闲聊",
    Intent.OUT_OF_DOMAIN.value: "域外",
}

# 无任何规则命中时的兜底意图（工业品售前平台，默认按商品咨询处理）
DEFAULT_INTENT = Intent.PRODUCT_QUERY.value

# 不依赖知识库检索的意图（不参与错配检测）
_NO_RETRIEVAL_INTENTS = {Intent.CHITCHAT.value, Intent.OUT_OF_DOMAIN.value}

# 规则：intent -> [(正则, 权重)]；同一意图多命中累加，上限 1.0
_INTENT_RULES: list[tuple[str, list[tuple[str, float]]]] = [
    (
        Intent.PRODUCT_QUERY.value,
        [
            (
                r"型号|报价|单价|价格|多少钱|库存|现货|交期|货期|认证|资质"
                r"|准确度|电压|电流|技术参数|选型|保质期|保修",
                0.7,
            ),
            (r"(?i)(?:DTZ|DTZY|DDZY)\d{3,}", 0.8),
            (r"参数|规格|推荐|有没有货|能供货|支持什么", 0.5),
        ],
    ),
    (
        Intent.MATERIAL.value,
        [
            (r"素材|规格书|宣传文案|文案|海报|彩页|资料包|产品图|一页纸", 0.8),
            (r"(?i)datasheet|spec\s*sheet|brochure|宣传册", 0.8),
            (r"发我|来一份|给我一份|产品图片|案例集|视频", 0.5),
        ],
    ),
    (
        Intent.SALES_LOG.value,
        [
            (r"销售日志|会话记录|通话记录|聊天记录|话术|录音|复盘", 0.8),
            (r"质检|考核|跟进记录|客户回访|成交记录", 0.7),
        ],
    ),
    (
        Intent.SPEC_SYNC.value,
        [
            (r"规格同步|数据同步|同步一下|同步到|更新商品|维护商品|导入商品", 0.8),
            (r"批量导入|覆盖更新|落库|入库|商品资料|表结构|字段映射", 0.6),
        ],
    ),
    (
        Intent.CHITCHAT.value,
        [
            (r"你好|您好|谢谢|多谢|再见|晚安|你是谁|你叫什么|聊聊天|讲个笑话", 0.8),
            (r"在吗|哈哈|辛苦了", 0.5),
        ],
    ),
    (
        Intent.OUT_OF_DOMAIN.value,
        [
            (r"股票|基金|写诗|作诗|写小说|新闻|电影|翻译|菜谱|旅游", 0.8),
            (r"天气|气温|下雨|几点|日期|编程|代码|算法题|数学题", 0.6),
        ],
    ),
]

_COMPILED: list[tuple[str, list[tuple[re.Pattern, float]]]] = [
    (intent, [(re.compile(p), w) for p, w in rules]) for intent, rules in _INTENT_RULES
]

# 召回内容的类别提示（用于「问题意图 vs 召回内容」错配检测）
_DOC_CATEGORY_HINTS: list[tuple[str, tuple[str, ...]]] = [
    (Intent.PRODUCT_QUERY.value, ("产品", "商品", "型号", "价格", "库存", "认证", "product")),
    (Intent.MATERIAL.value, ("素材", "规格书", "文案", "海报", "datasheet", "material")),
    (Intent.SALES_LOG.value, ("会话", "销售日志", "话术", "通话", "复盘", "sales")),
    (Intent.SPEC_SYNC.value, ("同步", "导入", "落库", "表结构", "变更", "sync")),
]


def _env_enabled(name: str, default: bool = False) -> bool:
    """读布尔开关环境变量："1"/"true"/"on"/"yes" 视为开启。"""
    raw = (os.environ.get(name) or "").strip().lower()
    if not raw:
        return default
    return raw in ("1", "true", "on", "yes")


def _rule_classify(question: str) -> tuple[str, float, list[str]]:
    """纯规则分类，返回 (intent, confidence, signals)。"""
    scores: dict[str, float] = {}
    signals: dict[str, list[str]] = {}
    for intent, rules in _COMPILED:
        total = 0.0
        hits: list[str] = []
        for regex, weight in rules:
            match = regex.search(question)
            if match:
                total += weight
                hits.append(match.group(0))
        if hits:
            scores[intent] = min(1.0, total)
            signals[intent] = hits
    if not scores:
        return DEFAULT_INTENT, 0.3, []
    # 并列最高分时按 INTENTS 声明顺序裁决，保证结果稳定可复现
    best = max(INTENTS, key=lambda key: (scores.get(key, 0.0), -INTENTS.index(key)))
    return best, scores[best], signals[best]


def _llm_classify(question: str) -> tuple[str, float, list[str]] | None:
    """LLM 兜底分类接入点：默认关闭，任何异常一律返回 None 以降级。"""
    if not question or not _env_enabled("RAG_GUARD_LLM_INTENT", False):
        return None
    try:
        from ..llm import make_chat_llm
    except Exception:  # noqa: BLE001 依赖缺失 / 初始化失败 → 降级
        return None

    prompt = (
        "你是工业品 AI 销售平台的意图识别助手。请把用户问题归入下面意图之一，"
        f"只输出意图 key（不要解释）：{'、'.join(INTENTS)}。\n"
        f"问题：{question}\n意图："
    )
    try:
        llm = make_chat_llm(temperature=0.0, streaming=False)
        out = llm.invoke(prompt)
        text = str(getattr(out, "content", out) or "")
    except Exception:  # noqa: BLE001 网络 / 超时 / 熔断 → 降级
        return None

    for key in INTENTS:
        if key in text:
            return key, 0.7, [f"llm:{key}"]
    return None


def classify_intent(question: str) -> dict:
    """意图分类。

    返回 {intent, name, confidence, signals, source}：
      · 规则命中且 confidence >= 0.6 → source="rule"；
      · 规则不确定（< 0.6）→ 尝试 LLM 兜底（默认关闭），成功 source="llm"，
        失败 / 未开启则保留规则结果。
    """
    question = (question or "").strip()
    intent, confidence, signals = _rule_classify(question)
    source = "rule"
    if confidence < LLM_THRESHOLD:
        llm_result = _llm_classify(question)
        if llm_result is not None:
            intent, confidence, signals = llm_result
            source = "llm"
    return {
        "intent": intent,
        "name": INTENT_NAMES.get(intent, intent),
        "confidence": round(confidence, 3),
        "signals": signals,
        "source": source,
    }


def _node_text(node) -> str:
    """取召回节点正文（兼容 str / dict / Document / NodeWithScore）。"""
    from .hallucination import ctx_name, ctx_text

    return f"{ctx_name(node)} {ctx_text(node)[:300]}".strip()


def _node_intent(node) -> str | None:
    """用同一套规则从召回内容反推其所属意图。"""
    text = _node_text(node)
    if not text:
        return None
    intent, confidence, _ = _rule_classify(text)
    if confidence < LLM_THRESHOLD:
        # 规则无强信号时退回「类别提示词」粗判
        lowered = text.lower()
        for key, hints in _DOC_CATEGORY_HINTS:
            if any(hint.lower() in lowered for hint in hints):
                return key
        return None
    return intent


def detect_intent_mismatch(question: str, intent: dict, nodes: list) -> dict:
    """检测「问题意图」与「召回内容」错配。

    典型信号：用户问商品价格，召回内容却全是销售会话日志。
    返回 {mismatch, reason, suggested_intent, doc_intents}：
      · 无召回 / 闲聊与域外意图不参与判定；
      · 召回内容命中问题意图 → 不错配；
      · 否则判错配，suggested_intent 取召回内容里占比最高的意图。
    """
    intent_key = intent.get("intent") if isinstance(intent, dict) else str(intent or "")
    intent_key = intent_key or DEFAULT_INTENT
    result = {
        "mismatch": False,
        "reason": "",
        "suggested_intent": intent_key,
        "doc_intents": [],
    }
    if not nodes or intent_key in _NO_RETRIEVAL_INTENTS:
        return result

    counts: dict[str, int] = {}
    for node in nodes:
        doc_intent = _node_intent(node)
        if doc_intent:
            counts[doc_intent] = counts.get(doc_intent, 0) + 1
    if not counts:
        return result

    result["doc_intents"] = sorted(counts, key=lambda key: (-counts[key], key))
    if intent_key in counts:
        return result

    suggested = result["doc_intents"][0]
    result["mismatch"] = True
    result["suggested_intent"] = suggested
    result["reason"] = (
        f"问题意图为「{INTENT_NAMES.get(intent_key, intent_key)}」，"
        f"但召回内容属于「{'/'.join(INTENT_NAMES.get(k, k) for k in result['doc_intents'])}」类，"
        "检索结果与问题不匹配，建议改写 query 或切换检索模式"
    )
    return result


__all__ = [
    "Intent",
    "INTENTS",
    "INTENT_NAMES",
    "DEFAULT_INTENT",
    "LLM_THRESHOLD",
    "classify_intent",
    "detect_intent_mismatch",
]