"""检索核心：构建 retriever、rerank 精排、文件覆盖保证、节点格式化。

API 端可直接复用本模块，不经过 agent 就能拿到带来源的检索结果。
"""

import requests
from llama_index.core.schema import NodeWithScore

from .config import (
    PARENT_CHILD,
    RERANK_BASE_URL,
    RERANK_MODEL,
    RERANK_TIMEOUT,
    RETRIEVE_MODES,
)
from .llm import get_siliconflow_key


def _node_meta(node) -> dict:
    """兼容 NodeWithScore / TextNode。"""
    node = getattr(node, "node", node)
    return getattr(node, "metadata", {}) or {}


def expand_to_parents(nodes: list[NodeWithScore]) -> list[dict]:
    """把命中的子块扩展为其所属母块（Small-to-Big）。

    返回 [{"file_name", "parent_id", "text"}]，按首次命中顺序去重。
    母块包含子块所在的更大上下文，喂给模型可减少「断章取义」。
    """
    seen: dict[str, dict] = {}
    order: list[str] = []
    for n in nodes:
        meta = _node_meta(n)
        pid = meta.get("parent_id")
        ptext = meta.get("parent_text")
        if not pid or not ptext:
            continue
        if pid not in seen:
            seen[pid] = {
                "file_name": meta.get("file_name", ""),
                "parent_id": pid,
                "text": ptext,
            }
            order.append(pid)
    return [seen[pid] for pid in order]


def build_retriever(index, mode: str):
    """根据检索模式从 index 构建 LlamaIndex retriever（混合检索）。"""
    cfg = RETRIEVE_MODES[mode]
    return index.as_retriever(
        vector_store_query_mode="hybrid", similarity_top_k=cfg.retrieve_top_k
    )


def format_retrieved_nodes(nodes: list[NodeWithScore]) -> str:
    """把检索命中的节点拼成带来源标记的文本，喂给 LLM。

    启用子母索引时，命中子块后改用其所属母块（更大上下文）作为上下文。
    """
    if PARENT_CHILD["enabled"]:
        parents = expand_to_parents(nodes)
        if parents:
            return "\n\n----\n\n".join(
                f"[来源:{p['file_name']} | 母块 {p['parent_id']}]\n{p['text']}"
                for p in parents
            )
    parts = []
    for n in nodes:
        file_name = n.node.metadata.get("file_name", "未知")
        parts.append(f"[来源:{file_name}]\n{n.node.text}")
    return "\n\n----\n\n".join(parts)


def _ensure_file_coverage(
    nodes: list[NodeWithScore], top_n: int
) -> list[NodeWithScore]:
    """精排后按文件覆盖选块：每个文件先保留最高分 1 块，再按相关性补满 top_n。

    解决"top_n 块全挤在少数几个文件里，漏掉大部分相关文件"的问题。
    例如粗召回 40 块来自 10 个文件，若直接取前 15 块可能只覆盖 4 个文件；
    用本函数后 10 个文件各取 1 块 + 补 5 块高相关的，覆盖全部 10 个文件。

    前提：nodes 已按相关性降序排列。
    """
    seen_files: set[str] = set()
    result: list[NodeWithScore] = []

    # 第一轮：每个文件取精排后最高分的 1 块（保证文件覆盖）
    for n in nodes:
        fn = n.node.metadata.get("file_name", "未知")
        if fn not in seen_files:
            seen_files.add(fn)
            result.append(n)

    # 第二轮：还没到 top_n，按原精排顺序从剩余块里补满
    if len(result) < top_n:
        selected = {id(n) for n in result}
        for n in nodes:
            if len(result) >= top_n:
                break
            if id(n) not in selected:
                result.append(n)
                selected.add(id(n))

    return result[:top_n]


def _call_rerank(query: str, texts: list[str]) -> list[dict]:
    """调用硅基流动精排接口，返回按相关性降序的 results（每项含 index / relevance_score）。

    未配置 Key 或调用失败时返回空列表，由调用方决定降级策略。
    """
    api_key = get_siliconflow_key()
    if not api_key:
        print("[警告] 未配置嵌入/精排 API Key，跳过精排，使用粗排结果。", flush=True)
        return []
    try:
        resp = requests.post(
            RERANK_BASE_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": RERANK_MODEL,
                "query": query,
                "documents": texts,
                "top_n": len(texts),  # 取全部精排结果，本地再按文件覆盖选
                "return_documents": False,
            },
            timeout=RERANK_TIMEOUT,
        )
        resp.raise_for_status()
        return resp.json().get("results", [])
    except Exception as exc:
        print(f"[警告] rerank 调用失败（{exc}），降级使用粗排结果。", flush=True)
        return []


def rerank_documents(
    query: str, nodes: list[NodeWithScore], top_n: int
) -> list[NodeWithScore]:
    """用硅基流动 bge-reranker-v2-m3 对召回节点精排，再按文件覆盖选前 top_n 个。

    先让 API 对全部召回块精排（不在 API 端截断），拿到完整排序后，
    本地用 _ensure_file_coverage 保证每个相关文件至少 1 块进上下文。
    失败时降级：直接返回粗排的前 top_n 个，不影响主流程。
    """
    results = _call_rerank(query, [n.node.text for n in nodes])
    if not results:
        return nodes[:top_n]

    # results 已按 relevance_score 降序，每项的 index 指向原 nodes 下标
    reranked = []
    for r in results:
        idx = r.get("index")
        if idx is not None and 0 <= idx < len(nodes):
            reranked.append(nodes[idx])
    return _ensure_file_coverage(reranked, top_n)


def rerank_relevance(query: str, nodes: list[NodeWithScore]) -> float | None:
    """返回精排后最相关节点的相关性分数（0~1），用于判断知识库内容是否真的与问题相关。

    无召回 / 无 Key / 调用失败返回 None，调用方按「无法判定」处理。
    bge-reranker-v2-m3 实测：完全无关 ≈ 0.00002~0.012，沾边 ≈ 0.12，高度相关 ≈ 0.99。
    """
    if not nodes:
        return None
    results = _call_rerank(query, [n.node.text for n in nodes])
    scores = [
        r.get("relevance_score")
        for r in results
        if isinstance(r.get("relevance_score"), (int, float))
    ]
    return max(scores) if scores else None
