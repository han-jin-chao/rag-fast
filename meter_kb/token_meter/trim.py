"""上下文裁剪：按 token 预算截断 RAG 检索片段，直接降低 prompt token。

用 tiktoken(cl100k_base) 估算，中文约 1.5 字符/token；
预算内按检索顺序（已 rerank）保留，超出部分丢弃并回报。
"""

from typing import Iterable

from ..config import TOKEN_METER

try:
    import tiktoken

    _enc = tiktoken.get_encoding("cl100k_base")
except Exception:  # noqa: BLE001 无 tiktoken 时退化为字符估算
    _enc = None


def count_tokens(text: str) -> int:
    if not text:
        return 0
    if _enc is not None:
        return len(_enc.encode(text))
    # 退化估算：中文按 0.7 token/字，英文按 0.25 token/词
    return int(len(text) * 0.7) + 1


def trim_text(text: str, budget: int) -> tuple[str, int]:
    """把单段文本压到预算内，返回 (保留文本, 实际 token)。"""
    if budget <= 0:
        return "", 0
    if count_tokens(text) <= budget:
        return text, count_tokens(text)
    # 二分逼近，避免逐字编码
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if count_tokens(text[:mid]) <= budget:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo], count_tokens(text[:lo])


def trim_nodes(nodes: Iterable, budget: int | None = None) -> dict:
    """按 token 预算裁剪检索节点。

    返回 {"nodes": 保留节点, "kept": n, "dropped": n, "tokens": 实际token, "budget": 预算}
    nodes 需含 .text（llama_index NodeWithScore）。
    """
    budget = int(budget if budget is not None else TOKEN_METER["context_token_budget"])
    if budget <= 0:
        # 非正预算不允许保留任何节点，避免首节点兜底 64 token 突破预算
        return {"nodes": [], "kept": 0, "dropped": 0, "tokens": 0, "budget": budget}
    kept, dropped, used = [], [], 0
    for node in nodes or []:
        text = getattr(node, "text", None)
        if text is None:
            text = getattr(getattr(node, "node", None), "text", "") or ""
        cost = count_tokens(text)
        if used + cost > budget and kept:
            dropped.append(node)
            continue
        if used + cost > budget:
            # 首条也超限：按剩余预算截断；剩余不足 1 token 时丢弃，保证 tokens 不超预算
            remain = budget - used
            if remain <= 0:
                dropped.append(node)
                continue
            text, cost = trim_text(text, remain)
            if cost <= 0:
                dropped.append(node)
                continue
            used += cost
            kept.append(node)
            continue
        used += cost
        kept.append(node)
    return {"nodes": kept, "kept": len(kept), "dropped": len(dropped),
            "tokens": used, "budget": budget}


def should_trim() -> bool:
    return bool(TOKEN_METER.get("enabled")) and bool(TOKEN_METER.get("trim_context"))
