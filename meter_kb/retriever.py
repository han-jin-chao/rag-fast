"""检索核心：构建 retriever、rerank 精排、文件覆盖保证、节点格式化。

API 端可直接复用本模块，不经过 agent 就能拿到带来源的检索结果。
"""

import time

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
from .observability import observe_retrieval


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


class _ObservedRetriever:
    """检索器埋点代理：给 retrieve() 套一层计时 + 指标上报，其余属性透传。

    只包 retrieve（全项目检索的唯一入口），不改变返回值与异常行为；
    埋点自身异常被吞掉，绝不影响检索主流程。
    """

    def __init__(self, retriever, mode: str):
        self.__dict__["_retriever"] = retriever
        self.__dict__["_mode"] = mode

    def retrieve(self, *args, **kwargs):
        started = time.perf_counter()
        try:
            nodes = self._retriever.retrieve(*args, **kwargs)
        except Exception:
            _safe_observe(self._mode, started, 0)
            raise
        _safe_observe(self._mode, started, len(nodes) if nodes else 0)
        return nodes

    def __getattr__(self, item):
        try:
            retriever = object.__getattribute__(self, "_retriever")
        except AttributeError:
            raise AttributeError(item) from None
        return getattr(retriever, item)


def _safe_observe(mode: str, started: float, chunks: int) -> None:
    """检索埋点：吞掉一切异常，保证不影响检索结果。"""
    try:
        observe_retrieval(mode, (time.perf_counter() - started) * 1000, chunks)
    except Exception:  # noqa: BLE001
        pass


def _active_version() -> str | None:
    """取当前活跃版本号；versioning 不可用或无活跃版本时返回 None。

    延迟导入 versioning，避免与索引/版本模块形成循环依赖。
    """
    try:
        from . import versioning

        return versioning.get_active_version()
    except Exception:  # noqa: BLE001
        return None


class _VersionFilterRetriever:
    """版本过滤代理：优先 Milvus 元数据过滤，不可用时回退 Python 后过滤。

    · Milvus 过滤：把 filters=MetadataFilters([MetadataFilter(key="version", ...)])
      交给 index.as_retriever，由向量库在检索时按版本过滤。
    · 后过滤：Milvus 过滤 API 不可用或检索报错时，把 similarity_top_k 放大 5 倍
      召回，再在 Python 端按 node.metadata["version"] 过滤，取前 top_k。

    过滤发生在 retrieve() 内，早于调用方的 rerank / 文件覆盖。
    """

    def __init__(self, index, cfg, version: str):
        self._index = index
        self._version = str(version)
        self._top_k = cfg.retrieve_top_k
        self._filtered = None
        self._base = None
        try:
            from llama_index.core.vector_stores import (
                MetadataFilter,
                MetadataFilters,
            )

            self._filtered = index.as_retriever(
                vector_store_query_mode="hybrid",
                similarity_top_k=self._top_k,
                filters=MetadataFilters(
                    filters=[
                        MetadataFilter(
                            key="version", value=self._version, operator="=="
                        )
                    ]
                ),
            )
        except Exception:  # noqa: BLE001
            self._filtered = None

    def _ensure_base(self):
        """惰性构建后过滤用的基础检索器（top_k 放大 5 倍）。"""
        if self._base is None:
            self._base = self._index.as_retriever(
                vector_store_query_mode="hybrid", similarity_top_k=self._top_k * 5
            )
        return self._base

    def retrieve(self, *args, **kwargs):
        if self._filtered is not None:
            try:
                return self._filtered.retrieve(*args, **kwargs)
            except Exception:  # noqa: BLE001
                # Milvus 过滤不可用（如字段缺失），降级为后过滤
                self._filtered = None
        nodes = self._ensure_base().retrieve(*args, **kwargs) or []
        version = self._version
        matched = [n for n in nodes if _node_meta(n).get("version") == version]
        return matched[: self._top_k]

    def __getattr__(self, item):
        retriever = self.__dict__.get("_filtered")
        if retriever is None:
            retriever = self.__dict__.get("_base")
        if retriever is None:
            raise AttributeError(item)
        return getattr(retriever, item)


def build_retriever(index, mode: str, version: str | None = None):
    """根据检索模式从 index 构建 LlamaIndex retriever（混合检索）。

    version 非空时只命中该版本的 chunk：优先用 Milvus 元数据过滤，
    不可用则回退 Python 后过滤（见 _VersionFilterRetriever）。
    version 为 None 时取当前活跃版本；无活跃版本则不过滤，行为与原来一致。

    返回值套一层 _ObservedRetriever 代理：只给 retrieve() 加计时 + 指标埋点，
    其余属性与行为完全透传，对调用方无感知。
    """
    cfg = RETRIEVE_MODES[mode]
    if version is None:
        version = _active_version()
    if version:
        retriever = _VersionFilterRetriever(index, cfg, version)
    else:
        retriever = index.as_retriever(
            vector_store_query_mode="hybrid", similarity_top_k=cfg.retrieve_top_k
        )
    return _ObservedRetriever(retriever, mode)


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


def _node_char_span(node, meta: dict):
    """取节点在原文档中的字符偏移区间，优先 start_char_idx/end_char_idx。

    兼容 SentenceSplitter 写入的 start_char_offset/end_char_offset（属性或 metadata）。
    取不到时返回 (None, None)。
    """

    def _pick(attr: str, meta_key: str):
        val = getattr(node, attr, None)
        if val is None:
            val = meta.get(meta_key)
        return val

    start = _pick("start_char_idx", "start_char_idx")
    if start is None:
        start = _pick("start_char_offset", "start_char_offset")
    end = _pick("end_char_idx", "end_char_idx")
    if end is None:
        end = _pick("end_char_offset", "end_char_offset")
    return start, end


def structured_sources(nodes: list[NodeWithScore], top_k: int = 5) -> list[dict]:
    """把检索命中的节点转成前端可渲染的结构化来源列表。

    每项字段：
      · file        命中文件名（metadata.file_name）
      · chunk_id    节点 id（node.id_ / node_id，回退 metadata.id）
      · score       相关性分数（精排 / RRF），无则 None
      · snippet     节点文本前 120 字摘要
      · char_start  节点在原文档起始字符偏移（无则 None）
      · char_end    节点在原文档结束字符偏移（无则 None）

    按 score 降序，最多返回 top_k 条。
    """
    items: list[dict] = []
    for n in nodes or []:
        node = getattr(n, "node", n)
        meta = _node_meta(n)
        text = getattr(node, "text", "") or ""
        score = getattr(n, "score", None)
        start, end = _node_char_span(node, meta)
        items.append(
            {
                "file": meta.get("file_name", "未知"),
                "chunk_id": getattr(node, "id_", None)
                or getattr(node, "node_id", None)
                or meta.get("id"),
                "score": float(score) if score is not None else None,
                "snippet": text[:120],
                "char_start": start,
                "char_end": end,
            }
        )
    items.sort(key=lambda s: (s["score"] is not None, s["score"] or 0.0), reverse=True)
    return items[:top_k]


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
    # 精排分写回 node.score：下游 rank_files / structured_sources 都按 score 排序，
    # 不写回的话重排结果会被粗排分数（RRF 1/61≈0.016）重新打乱，精排等于白做。
    reranked = []
    for r in results:
        idx = r.get("index")
        if idx is not None and 0 <= idx < len(nodes):
            node = nodes[idx]
            score = r.get("relevance_score")
            if isinstance(score, (int, float)):
                node.score = float(score)
            reranked.append(node)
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
