"""内置评测指标（项目B harness）：检索 / 生成 / 资源三类，导入即注册。

指标函数统一签名 ``fn(pred, gold, **kw) -> float``：
  · ``pred``：被测目标输出（dict），常见键 ``docs`` / ``contexts`` / ``answer`` /
    ``latency_ms`` / ``tokens``；
  · ``gold``：期望值，dict（``expected_docs`` / ``expected_answer``）或直接是期望文档列表。

口径说明：
  · 期望文档为空时检索类指标返回 0.0（无期望即无可命中，避免污染聚合）；
  · 回答为空或无检索上下文时引用类指标返回 0.0（无依据即视为不达标）。
"""

from __future__ import annotations

import math
import re
from typing import Any

from .registry import register_metric

DEFAULT_K = 5
SUPPORT_THRESHOLD = 0.6

_TOKEN_RE = re.compile(r"[a-z0-9]+|[\u4e00-\u9fff]")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[。！？!?；;\n])")


# --------------------------------------------------------------------------- #
# 取值辅助
# --------------------------------------------------------------------------- #
def _docs(pred: Any) -> list[str]:
    """从 pred 中取出按相关性降序的文档名列表。"""
    raw: Any = pred
    if isinstance(pred, dict):
        raw = (
            pred.get("docs")
            or pred.get("ranked_docs")
            or pred.get("documents")
            or pred.get("retrieved_docs")
            or []
        )
    out: list[str] = []
    for item in raw or []:
        if isinstance(item, dict):
            name = (
                item.get("file_name")
                or item.get("fileName")
                or item.get("doc_id")
                or item.get("id")
                or ""
            )
        else:
            name = item
        text = str(name).strip()
        if text:
            out.append(text)
    return out


def _gold_docs(gold: Any) -> list[str]:
    """从 gold 中取出期望文档名列表。"""
    raw: Any = gold
    if isinstance(gold, dict):
        raw = gold.get("expected_docs") or gold.get("expectedDocs") or []
    return [str(x).strip() for x in (raw or []) if str(x).strip()]


def _contexts(pred: Any) -> list[str]:
    if not isinstance(pred, dict):
        return []
    return [str(c) for c in (pred.get("contexts") or []) if str(c).strip()]


def _answer(pred: Any) -> str:
    if not isinstance(pred, dict):
        return ""
    return str(pred.get("answer") or "").strip()


def _tokens(text: str) -> list[str]:
    return _TOKEN_RE.findall((text or "").lower())


def _char_ngrams(text: str, n: int = 2) -> set[str]:
    """去空白后的字符 n-gram 集合（中文按字窗口）。"""
    compact = re.sub(r"\s+", "", text or "")
    if len(compact) < n:
        return {compact} if compact else set()
    return {compact[i : i + n] for i in range(len(compact) - n + 1)}


def _sentence_support(sentence: str, context: str) -> float:
    """句子被上下文支撑的比例：字符 2-gram 覆盖率。"""
    want = _char_ngrams(sentence)
    if not want:
        return 1.0
    got = _char_ngrams(context)
    if not got:
        return 0.0
    return len(want & got) / len(want)


# --------------------------------------------------------------------------- #
# 检索类指标
# --------------------------------------------------------------------------- #
@register_metric("recall_at_k", description="Recall@k：top-k 命中期望文档数 / 期望文档总数")
def recall_at_k(pred: Any, gold: Any, k: int = DEFAULT_K, **_: Any) -> float:
    expected = set(_gold_docs(gold))
    if not expected:
        return 0.0
    top = _docs(pred)[: max(int(k), 0)]
    hits = len(set(top) & expected)
    return round(hits / len(expected), 4)


@register_metric("precision_at_k", description="Precision@k：top-k 中命中期望文档的比例")
def precision_at_k(pred: Any, gold: Any, k: int = DEFAULT_K, **_: Any) -> float:
    expected = set(_gold_docs(gold))
    if not expected:
        return 0.0
    size = int(k)
    if size <= 0:
        return 0.0
    top = _docs(pred)[:size]
    hits = len(set(top) & expected)
    return round(hits / size, 4)


@register_metric("mrr", description="MRR：首个命中期望文档名次的倒数")
def mrr(pred: Any, gold: Any, k: int = DEFAULT_K, **_: Any) -> float:
    expected = set(_gold_docs(gold))
    if not expected:
        return 0.0
    for rank, name in enumerate(_docs(pred)[: max(int(k), 0)], start=1):
        if name in expected:
            return round(1.0 / rank, 4)
    return 0.0


@register_metric("ndcg_at_k", description="NDCG@k：二元相关性下的排序质量（DCG/IDCG）")
def ndcg_at_k(pred: Any, gold: Any, k: int = DEFAULT_K, **_: Any) -> float:
    expected = set(_gold_docs(gold))
    size = int(k)
    if not expected or size <= 0:
        return 0.0
    gains = [1.0 if name in expected else 0.0 for name in _docs(pred)[:size]]
    dcg = sum(gain / math.log2(i + 2) for i, gain in enumerate(gains))
    ideal_hits = min(len(expected), size)
    idcg = sum(1.0 / math.log2(i + 2) for i in range(ideal_hits))
    if idcg <= 0:
        return 0.0
    return round(dcg / idcg, 4)


# --------------------------------------------------------------------------- #
# 生成类指标
# --------------------------------------------------------------------------- #
@register_metric(
    "citation_accuracy", description="引用准确率：回答中被检索上下文支撑的句子占比"
)
def citation_accuracy(
    pred: Any, gold: Any = None, threshold: float = SUPPORT_THRESHOLD, **_: Any
) -> float:
    answer = _answer(pred)
    if not answer:
        return 0.0
    contexts = _contexts(pred)
    if not contexts:
        return 0.0
    context = re.sub(r"\s+", "", "\n".join(contexts))
    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(answer) if s.strip()]
    if not sentences:
        return 0.0
    supported = sum(
        1 for s in sentences if _sentence_support(s, context) >= threshold
    )
    return round(supported / len(sentences), 4)


@register_metric(
    "hallucination_rate", description="幻觉率：1 - 引用准确率（无上下文支撑的句子占比）"
)
def hallucination_rate(
    pred: Any, gold: Any = None, threshold: float = SUPPORT_THRESHOLD, **kw: Any
) -> float:
    return round(1.0 - citation_accuracy(pred, gold, threshold=threshold, **kw), 4)


# --------------------------------------------------------------------------- #
# 资源类指标
# --------------------------------------------------------------------------- #
@register_metric("latency_ms", description="单次调用耗时（毫秒），取自目标输出")
def latency_ms(pred: Any, gold: Any = None, **_: Any) -> float:
    if not isinstance(pred, dict):
        return 0.0
    try:
        return float(pred.get("latency_ms") or 0.0)
    except (TypeError, ValueError):
        return 0.0


@register_metric("token_count", description="单次调用 token 数，取自目标输出")
def token_count(pred: Any, gold: Any = None, **_: Any) -> float:
    if not isinstance(pred, dict):
        return 0.0
    try:
        return float(pred.get("tokens") or 0.0)
    except (TypeError, ValueError):
        return 0.0
