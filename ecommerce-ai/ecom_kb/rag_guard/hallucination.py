"""防编造校验（纯标准库，项目B 工业品 AI 销售）。

三层校验：
  ① 句子支撑：逐句算与上下文（召回节点正文）的字符 bigram 重叠率，低于阈值判 unsupported；
  ② 数字校验：答案里出现的数字必须在上下文里出现过（价格 / 库存 / 交期 / 规格最容易被编造）；
  ③ 引用校验：答案里的 [来源:xxx] 必须能对上召回节点的文件名（节点无名字时跳过）。

guard_answer 在任一层不通过时返回降级话术 + blocked=True，由上层决定是否转人工。

可调开关（os.environ，默认值写死）：
  RAG_GUARD_ENABLED               默认 "1"；置 "0" 时 guard_answer 直接放行（不校验）
  RAG_GUARD_SENTENCE_OVERLAP      默认 0.6；句子 bigram 重叠率下限
  RAG_GUARD_NUMBER_PENALTY        默认 0.25；数字无出处时对 citation_accuracy 的扣分系数
"""

from __future__ import annotations

import os
import re

# 引用标记：[来源:xxx] / [来源：xxx] / [source:xxx]
_CITE_RE = re.compile(r"\[(?:来源|source)\s*[:：]\s*([^\]]+)\]", re.IGNORECASE)
# 数字（含小数与千分位）
_NUM_RE = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")
# 句子切分（中英文句末标点、分号、换行）
_SENT_SPLIT_RE = re.compile(r"(?<=[。！？!?；;\n])")
# 非词字符（保留中英文与数字）
_NON_WORD_RE = re.compile(r"[\s\W_]+", re.UNICODE)

# 拒答 / 降级话术
_REFUSAL_PHRASES = (
    "知识库暂无相关依据",
    "暂无相关依据",
    "无法确认",
    "无法回答",
    "没有相关",
    "未提供",
    "资料中未",
    "资料中没有",
)


def _env_float(name: str, default: float) -> float:
    """读浮点环境变量；非法值回退默认，避免配置写错导致模块不可用。"""
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        return float(raw)
    except (TypeError, ValueError):
        return default


def _env_enabled(name: str, default: bool = True) -> bool:
    """读布尔开关环境变量："0"/"false"/"off"/"no" 视为关闭。"""
    raw = (os.environ.get(name) or "").strip().lower()
    if not raw:
        return default
    return raw not in ("0", "false", "off", "no")


ENABLED = _env_enabled("RAG_GUARD_ENABLED", True)
DEFAULT_THRESHOLDS = {
    "sentence_overlap": _env_float("RAG_GUARD_SENTENCE_OVERLAP", 0.6),
    "number_penalty": _env_float("RAG_GUARD_NUMBER_PENALTY", 0.25),
}


# --------------------------------------------------------------------------- #
# 内部工具
# --------------------------------------------------------------------------- #
def _bigrams(text: str) -> set[str]:
    """字符 bigram 集合（中文按字、英文按词边界粗粒度），用于词重叠率。"""
    cleaned = _NON_WORD_RE.sub("", text or "")
    if len(cleaned) < 2:
        return {cleaned} if cleaned else set()
    return {cleaned[i : i + 2] for i in range(len(cleaned) - 1)}


def ctx_text(ctx) -> str:
    """从各种形态的召回节点里取正文：str / dict / Document / NodeWithScore。"""
    if isinstance(ctx, str):
        return ctx
    if isinstance(ctx, dict):
        return str(ctx.get("text") or ctx.get("content") or ctx.get("page_content") or "")
    for attr in ("text", "page_content"):
        value = getattr(ctx, attr, None)
        if value:
            return str(value)
    node = getattr(ctx, "node", None)  # llama_index NodeWithScore
    if node is not None:
        getter = getattr(node, "get_content", None)
        if callable(getter):
            try:
                return str(getter())
            except Exception:  # noqa: BLE001 节点内容异常不影响校验
                pass
        value = getattr(node, "text", None)
        if value:
            return str(value)
    metadata = getattr(ctx, "metadata", None) or {}
    if isinstance(metadata, dict):
        return str(metadata.get("parent_text") or metadata.get("text") or "")
    return ""


def ctx_name(ctx) -> str:
    """从召回节点里取文件名 / 相对路径（用于引用校验与降级话术）。"""
    if isinstance(ctx, str):
        return ""
    if isinstance(ctx, dict):
        return str(
            ctx.get("file_name") or ctx.get("rel_path") or ctx.get("name") or ""
        )
    metadata = getattr(ctx, "metadata", None)
    if isinstance(metadata, dict):
        return str(metadata.get("file_name") or metadata.get("rel_path") or "")
    node = getattr(ctx, "node", None)
    if node is not None:
        inner = getattr(node, "metadata", None)
        if isinstance(inner, dict):
            return str(inner.get("file_name") or inner.get("rel_path") or "")
    return ""


def _split_sentences(text: str) -> list[str]:
    return [p.strip() for p in _SENT_SPLIT_RE.split(text or "") if p.strip()]


def _cite_ok(cite: str, names: set[str]) -> bool:
    """引用能否对上任一节点文件名；无文件名时视为通过（不误伤）。"""
    if not names:
        return True
    value = (cite or "").strip().lower()
    if not value:
        return True
    for name in names:
        lowered = name.lower()
        if value in lowered or lowered in value:
            return True
    return False


def _num_in_context(num: str, ctx_joined: str) -> bool:
    """数字是否在上下文出现过（兼容千分位 / 小数末尾 0 / 整数写法）。"""
    if num in ctx_joined:
        return True
    plain = num.replace(",", "")
    if plain and plain in ctx_joined:
        return True
    try:
        value = float(plain)
    except (TypeError, ValueError):
        return False
    candidates = [f"{value:g}", plain]
    if value.is_integer():
        candidates.append(f"{value:.0f}")
    return any(c and c in ctx_joined for c in candidates)


def _has_refusal(answer: str) -> bool:
    return any(p in (answer or "") for p in _REFUSAL_PHRASES)


# --------------------------------------------------------------------------- #
# 对外主函数
# --------------------------------------------------------------------------- #
def verify_answer(
    answer: str,
    contexts: list,
    question: str = "",
    thresholds: dict | None = None,
) -> dict:
    """校验答案是否有召回上下文支撑。

    返回：
      {
        "supported": bool,                  # 全部通过才 True
        "unsupported_sentences": [str],     # 缺乏支撑 / 含编造数字的句子
        "citation_accuracy": float,         # 0~1，句子支撑率 × 数字与引用扣分
        "details": [{sentence, overlap, bad_numbers, reason}],
        "numbers": {"total": int, "unsupported": [str]},
        "citations": {"ok": bool, "values": [str], "bad": [str]},
      }
    """
    limits = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
    answer = answer or ""
    contexts = contexts or []
    ctx_joined = "\n".join(ctx_text(c) for c in contexts)
    names = {ctx_name(c) for c in contexts if ctx_name(c)}

    # ① 引用校验（先剥掉引用标记，引用由本步单独判定）
    citations = [c.strip() for c in _CITE_RE.findall(answer)]
    bad_citations = [c for c in citations if not _cite_ok(c, names)]
    citations_ok = not bad_citations
    prose = _CITE_RE.sub("", answer)

    # ② 句子支撑 + ③ 数字校验（数字缺失同时判定该句不受支撑）
    ctx_tokens = _bigrams(ctx_joined)
    details: list[dict] = []
    supported_count = 0
    for sentence in _split_sentences(prose):
        tokens = _bigrams(sentence)
        if not tokens:
            continue
        overlap = len(tokens & ctx_tokens) / len(tokens)
        bad_numbers = [n for n in _NUM_RE.findall(sentence) if not _num_in_context(n, ctx_joined)]
        reasons: list[str] = []
        if overlap < limits["sentence_overlap"]:
            reasons.append("与上下文重叠不足")
        if bad_numbers:
            reasons.append("数字无出处")
        if reasons:
            details.append(
                {
                    "sentence": sentence,
                    "overlap": round(overlap, 3),
                    "bad_numbers": bad_numbers,
                    "reason": "；".join(reasons),
                }
            )
        else:
            supported_count += 1

    total_sentences = supported_count + len(details)
    sentence_ratio = supported_count / total_sentences if total_sentences else 0.0

    all_numbers = _NUM_RE.findall(answer)
    bad_numbers_all = [n for n in all_numbers if not _num_in_context(n, ctx_joined)]
    bad_ratio = len(bad_numbers_all) / len(all_numbers) if all_numbers else 0.0

    # citation_accuracy：句子支撑率为主，数字无出处与错误引用按系数扣分
    accuracy = sentence_ratio
    accuracy *= 1.0 - limits["number_penalty"] * bad_ratio
    if not citations_ok:
        accuracy *= 0.9
    if not answer.strip():
        accuracy = 0.0

    supported = (
        bool(answer.strip())
        and not details
        and not bad_numbers_all
        and citations_ok
    )

    return {
        "supported": supported,
        "unsupported_sentences": [d["sentence"] for d in details],
        "citation_accuracy": round(max(0.0, min(1.0, accuracy)), 3),
        "details": details,
        "numbers": {"total": len(all_numbers), "unsupported": bad_numbers_all},
        "citations": {"ok": citations_ok, "values": citations, "bad": bad_citations},
        "thresholds": limits,
    }


def _most_relevant_name(contexts, question: str) -> str:
    """取与问题最相关的节点文件名（用于降级话术里的「请参考」）。"""
    q_tokens = _bigrams(question or "")
    best_name, best_overlap = "", -1.0
    for ctx in contexts or []:
        name = ctx_name(ctx)
        if not name:
            continue
        tokens = _bigrams(ctx_text(ctx))
        overlap = len(q_tokens & tokens) / len(q_tokens) if q_tokens else 0.0
        if overlap > best_overlap:
            best_name, best_overlap = name, overlap
    return best_name


def _reason(result: dict) -> str:
    parts: list[str] = []
    if not result["citations"]["ok"]:
        parts.append(f"引用了不存在的来源：{result['citations']['bad']}")
    if result["unsupported_sentences"]:
        parts.append(f"{len(result['unsupported_sentences'])} 句缺乏上下文支撑")
    if result["numbers"]["unsupported"]:
        parts.append(f"数字无出处：{result['numbers']['unsupported']}")
    return "；".join(parts) or "校验未通过"


def guard_answer(answer: str, nodes: list, question: str = "") -> dict:
    """校验答案；不通过时返回降级话术 + blocked=True。

    返回 {"blocked": bool, "reason": str, "answer": str, "verified": dict, "degraded": bool}
      · blocked=False：原答案透传（answer 为原答案）；
      · blocked=True ：answer 为降级话术（含拒答提示），reason 说明具体原因。
    RAG_GUARD_ENABLED=0 时直接放行（blocked=False），用于线上紧急关闭。
    """
    if not ENABLED:
        return {
            "blocked": False,
            "reason": "",
            "answer": answer,
            "verified": {"supported": True, "skipped": "RAG_GUARD_ENABLED=0"},
            "degraded": False,
        }

    verified = verify_answer(answer, nodes, question)
    if verified["supported"]:
        return {
            "blocked": False,
            "reason": "",
            "answer": answer,
            "verified": verified,
            "degraded": False,
        }

    name = _most_relevant_name(nodes, question)
    if name:
        degraded = (
            f"根据现有资料无法确认，请参考：{name}。"
            "如需精确报价 / 交期，请联系销售顾问人工确认。"
        )
    else:
        degraded = (
            "知识库暂无相关依据，无法确认该问题。已记录本次提问，将转交销售顾问人工跟进。"
        )
    if not _has_refusal(degraded):
        degraded = f"知识库暂无相关依据。{degraded}"
    return {
        "blocked": True,
        "reason": _reason(verified),
        "answer": degraded,
        "verified": verified,
        "degraded": True,
    }


__all__ = [
    "DEFAULT_THRESHOLDS",
    "ENABLED",
    "guard_answer",
    "verify_answer",
    "ctx_name",
    "ctx_text",
]