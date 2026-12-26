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

from . import usage as usage_store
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


class _OpenAICompatLLM(OpenAI):
    """OpenAI 兼容 LLM：绕过 llama-index 的模型名白名单校验。

    背景：``llama_index.llms.openai.OpenAI.metadata`` 会调用
    ``openai_modelname_to_contextsize()``，对 Qwen 等非 OpenAI 型号抛
    ``ValueError: Unknown model '...'``，导致 ``complete()`` 在
    ``_use_chat_completions`` 阶段即失败。官方 ``OpenAILike``
    （llama-index-llms-openai-like）正是为此而生，但本项目 requirements
    未引入该包；此处以最小子类等价实现（仅覆盖 ``metadata`` / ``_tokenizer``，
    复用 OpenAI 的 chat/complete 客户端逻辑），不新增依赖。
    """

    @property
    def metadata(self):
        # 延迟导入：宿主机测试环境用 stub 替代 llama_index.core 时，顶层导入子模块会失败，
        # 只有真正读取 metadata（容器内真实运行）才需要该类型。
        from llama_index.core.base.llms.types import LLMMetadata

        return LLMMetadata(
            context_window=int(CHAT.get("context_window") or 128000),
            num_output=self.max_tokens or int(CHAT.get("num_output") or 4096),
            is_chat_model=True,
            is_function_calling_model=True,
            model_name=self.model,
        )

    @property
    def _tokenizer(self):
        # 未知型号无 tiktoken 编码：返回 None 使 _update_max_tokens 提前返回
        # （本配置显式设置 max_tokens，不会走到按 tokenizer 推断的分支）。
        return None


def setup_llm() -> None:
    """配置全局对话模型（LlamaIndex Settings）。

    幂等：重复调用仅覆盖 ``Settings.llm`` 为等价实例，可安全多次调用。
    """
    Settings.llm = _OpenAICompatLLM(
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
    model = params.get("model") or MODEL
    params["callbacks"] = make_llm_callbacks(model) + _usage_callbacks(model)
    return ChatOpenAI(**params)


def _usage_callbacks(model: str) -> list:
    """采集 LLM 调用的 prompt / completion tokens，写入进程内用量存储（usage.py）。

    与 observability 的指标回调独立：这里只负责「用量记账」，失败不影响主流程。
    """
    try:
        from langchain_core.callbacks import BaseCallbackHandler
    except Exception:  # noqa: BLE001 依赖缺失时不计量
        return []

    class _UsageHandler(BaseCallbackHandler):
        def on_llm_end(self, response, **kwargs) -> None:
            prompt_tokens = completion_tokens = 0
            llm_output = getattr(response, "llm_output", None) or {}
            token_usage = llm_output.get("token_usage") or {}
            prompt_tokens = int(token_usage.get("prompt_tokens") or 0)
            completion_tokens = int(token_usage.get("completion_tokens") or 0)
            if not (prompt_tokens or completion_tokens):
                # 新版 LangChain：usage_metadata 挂在 message 上
                try:
                    msg = response.generations[0][0].message
                    meta = getattr(msg, "usage_metadata", None) or {}
                    prompt_tokens = int(meta.get("input_tokens") or 0)
                    completion_tokens = int(meta.get("output_tokens") or 0)
                except Exception:  # noqa: BLE001
                    pass
            if prompt_tokens or completion_tokens:
                try:
                    usage_store.record(model, prompt_tokens, completion_tokens)
                except Exception:  # noqa: BLE001 计量失败不影响主流程
                    pass

    return [_UsageHandler()]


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
