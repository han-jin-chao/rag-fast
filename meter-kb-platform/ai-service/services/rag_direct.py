"""纯 RAG 直答：检索片段直接喂 LLM，不经过 Agent，token 更省、更稳定。

降本三件套：
  ① 语义缓存：相同/高度相似问题直接复用答案，命中不消耗 LLM token
  ② 上下文裁剪：检索片段按 token 预算截断，避免长上下文推高 prompt
  ③ 用量记账：make_chat_llm 已注入埋点，本函数只负责缓存命中记账与事件回报
"""

import os

from meter_kb.config import RAG_SYSTEM_PROMPT, TOKEN_METER
from meter_kb.llm import make_chat_llm
from meter_kb.retriever import format_retrieved_nodes
from meter_kb.token_meter import (
    AnswerCache,
    current,
    record_cache_hit,
    should_trim,
    trim_nodes,
)

_cache: AnswerCache | None = None


def _get_cache() -> AnswerCache | None:
    global _cache
    if not TOKEN_METER.get("enabled") or not TOKEN_METER.get("cache_enabled"):
        return None
    if _cache is None:
        from meter_kb.llm import make_embed_model

        embed = make_embed_model()
        db = os.path.join(os.path.dirname(TOKEN_METER["db_path"]), "answer_cache.db")
        _cache = AnswerCache(db, embed.get_text_embedding)
    return _cache


def rag_events(question: str, nodes, answer_parts: list[str]):
    """流式产出回答增量事件，并把回答片段收集进 answer_parts 供归档。"""
    cache = _get_cache()
    hit = cache.get(question) if cache is not None else None
    if hit is not None:
        answer, similarity = hit
        record_cache_hit(scene="rag")
        answer_parts.append(answer)
        yield {"type": "cache_hit", "similarity": round(float(similarity), 4)}
        yield {"type": "delta", "content": answer}
        return

    llm = make_chat_llm()
    if should_trim():
        trimmed = trim_nodes(nodes)
        nodes = trimmed["nodes"]
    context = format_retrieved_nodes(nodes)
    user_prompt = f"知识库检索片段：\n{context}\n\n用户问题：{question}"

    collected: list[str] = []
    for chunk in llm.stream([("system", RAG_SYSTEM_PROMPT), ("user", user_prompt)]):
        text = getattr(chunk, "content", "") or ""
        if text:
            collected.append(text)
            answer_parts.append(text)
            yield {"type": "delta", "content": text}

    answer = "".join(collected)
    if answer and cache is not None:
        cache.put(question, answer)
