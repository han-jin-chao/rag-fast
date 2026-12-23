"""检索器构建（参考 meter_kb.retriever，精简为骨架必需）。

build_retriever(index, mode) → 向量相似检索器；检索流程：粗召回 → 可选 rerank 精排。
"""

from __future__ import annotations

from .config import RETRIEVE_MODES
from .llm import rerank_documents


def build_retriever(index, mode: str = "fast"):
    """按检索模式构建 LlamaIndex 检索器（相似度 top_k 粗召回）。"""
    cfg = RETRIEVE_MODES[mode]
    return index.as_retriever(similarity_top_k=cfg.retrieve_top_k)


def retrieve(index, query: str, mode: str = "fast") -> list:
    """一次完整检索：粗召回 + 按模式决定是否精排，返回 nodes 列表。"""
    cfg = RETRIEVE_MODES[mode]
    nodes = build_retriever(index, mode).retrieve(query)
    if cfg.use_rerank:
        return rerank_documents(query, nodes, cfg.rerank_top_k)
    return nodes[: cfg.rerank_top_k or cfg.retrieve_top_k]


__all__ = ["build_retriever", "retrieve"]
