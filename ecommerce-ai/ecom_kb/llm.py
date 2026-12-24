"""LLM / Embedding / Rerank 初始化与封装（参考 meter_kb.llm）。

只保留骨架必需能力：全局 LlamaIndex Settings 配置、对话模型构造、
Embedding 连通性自检、rerank HTTP 调用。不含 token 计量 / 缓存等降本逻辑。
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request

from llama_index.core import Settings
from llama_index.embeddings.openai import OpenAIEmbedding
from llama_index.llms.openai import OpenAI

from .config import (
    API_KEY,
    BASE_URL,
    CHAT,
    EMBEDDING,
    EMBEDDING_BASE_URL,
    EMBEDDING_BATCH_SIZE,
    EMBEDDING_DIM,
    EMBEDDING_MODEL,
    EMBEDDING_TIMEOUT,
    MODEL,
    RERANK_BASE_URL,
    RERANK_MODEL,
    RERANK_TIMEOUT,
)
from .observability import make_llm_callbacks


def setup_llm() -> None:
    """配置全局对话模型（LlamaIndex Settings）。"""
    Settings.llm = OpenAI(
        model=MODEL,
        api_base=BASE_URL,
        api_key=API_KEY,
        temperature=CHAT["temperature"],
        timeout=CHAT["timeout"],
        max_tokens=CHAT["num_output"],
        additional_kwargs={"thinking": CHAT["thinking"]} if CHAT["thinking"] else {},
    )


def setup_embed() -> None:
    """配置全局向量模型（bge-m3 不接受 dimensions 参数，固定 1024 维）。"""
    Settings.embed_model = OpenAIEmbedding(
        model_name=EMBEDDING_MODEL,
        api_base=EMBEDDING_BASE_URL,
        api_key=EMBEDDING["api_key"],
        embed_batch_size=EMBEDDING_BATCH_SIZE,
        timeout=EMBEDDING_TIMEOUT,
    )


def make_chat_llm(**overrides):
    """构造一个独立的 LangChain 对话模型（Agent / 多 Agent 角色用）。"""
    from langchain_openai import ChatOpenAI

    params = dict(
        model=MODEL,
        base_url=BASE_URL,
        api_key=API_KEY,
        temperature=CHAT["temperature"],
        timeout=CHAT["timeout"],
        max_tokens=CHAT["num_output"],
    )
    params.update(overrides)
    params["callbacks"] = make_llm_callbacks(params.get("model") or MODEL)
    return ChatOpenAI(**params)


def check_embedding(embed_model) -> None:
    """触发一次向量化，验证 Embedding 服务连通。"""
    vec = embed_model.get_text_embedding("连通性测试")
    print(f"Embedding 调用成功：维度 {len(vec)}，模型 {EMBEDDING_MODEL}", flush=True)


def rerank_documents(query: str, nodes: list, top_n: int) -> list:
    """调用硅基流动 rerank 接口对召回块精排，返回重排后的 nodes。

    失败时降级为原顺序返回（不阻塞主流程）。
    """
    passages = [getattr(n.node, "text", "") or "" for n in nodes]
    if not passages:
        return nodes
    payload = json.dumps(
        {"model": RERANK_MODEL, "query": query, "documents": passages, "top_n": top_n}
    ).encode("utf-8")
    req = urllib.request.Request(
        RERANK_BASE_URL,
        data=payload,
        headers={
            "Authorization": f"Bearer {EMBEDDING['api_key']}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=RERANK_TIMEOUT) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        results = data.get("results") or []
        by_index = {int(r["index"]): float(r.get("relevance_score") or 0) for r in results}
        scored = [(by_index.get(i, 0.0), nodes[i]) for i in range(len(nodes)) if i in by_index]
        scored.sort(key=lambda x: x[0], reverse=True)
        reranked = [n for _, n in scored[:top_n]]
        return reranked or nodes
    except Exception as exc:  # noqa: BLE001 精排失败退回粗排结果
        print(f"  [Rerank] 不可用，退回原顺序：{exc}", flush=True)
        return nodes


__all__ = [
    "setup_llm",
    "setup_embed",
    "make_chat_llm",
    "check_embedding",
    "rerank_documents",
]
