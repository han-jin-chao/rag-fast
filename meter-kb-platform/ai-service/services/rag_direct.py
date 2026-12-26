"""纯 RAG 直答：检索片段直接喂 LLM，不经过 Agent，token 更省、更稳定。

降本三件套：
  ① 语义缓存：相同/高度相似问题直接复用答案，命中不消耗 LLM token
  ② 上下文裁剪：检索片段按 token 预算截断，避免长上下文推高 prompt
  ③ 用量记账：make_chat_llm 已注入埋点，本函数只负责缓存命中记账与事件回报
"""

import os
import time

from meter_kb.config import RAG_SYSTEM_PROMPT, TOKEN_METER
from meter_kb.llm import make_chat_llm
from meter_kb.observability import observe_ttft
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


def _compress_retrieval_context(context: str) -> str:
    """对检索上下文做 L0~L3 分级压缩（接入 context_compressor 主链路）。

    只在超过预算时动手，短上下文原样返回；任何异常都降级为原文，
    避免「压缩失败导致答不出来」。
    """
    if not context:
        return context
    try:
        from meter_kb.config import CONTEXT_COMPRESS

        if not CONTEXT_COMPRESS.get("enabled"):
            return context
        budget = int(CONTEXT_COMPRESS.get("retrieval_budget") or 18000)
        if len(context) <= budget:
            return context

        from meter_kb.context_compressor import compress_context

        result = compress_context({"retrieval": context}, total_budget=budget * 2)
        text = (result.get("texts") or {}).get("retrieval") or ""
        if not text:
            return context
        stats = (result.get("stats") or {}).get("retrieval") or {}
        level = stats.get("level") or "L0_RAW"
        return (
            f"{text}\n[上下文压缩] {level}："
            f"{stats.get('original_chars', len(context))} → {len(text)} 字符"
        )
    except Exception:  # noqa: BLE001 压缩失败不影响回答
        return context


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
    context = _compress_retrieval_context(context)
    user_prompt = f"知识库检索片段：\n{context}\n\n用户问题：{question}"

    collected: list[str] = []
    started = time.time()
    ttft_recorded = False
    for chunk in llm.stream([("system", RAG_SYSTEM_PROMPT), ("user", user_prompt)]):
        text = getattr(chunk, "content", "") or ""
        if text:
            if not ttft_recorded:
                # 首 token 延迟（TTFT）：模型/网络是否拖慢的招牌指标
                observe_ttft(
                    (time.time() - started) * 1000,
                    model=getattr(llm, "model_name", "") or "",
                )
                ttft_recorded = True
            collected.append(text)
            answer_parts.append(text)
            yield {"type": "delta", "content": text}

    answer = "".join(collected)
    if answer:
        # 生成后引用校验：无支撑时给出显式警示（流式已输出原文，这里追加警示而非撤回）
        try:
            from meter_kb.rag_guard.hallucination import guard_answer

            guarded = guard_answer(answer, nodes, question)
            if guarded.get("blocked"):
                reason = str(guarded.get("reason") or "回答存在无检索依据的内容")
                yield {"type": "guard", "blocked": True, "reason": reason}
                yield {
                    "type": "delta",
                    "content": "\n\n> ⚠️ 引用校验未通过："
                    + reason
                    + "。请以知识库原文为准。",
                }
        except Exception:  # noqa: BLE001 校验失败不影响已生成的回答
            pass
    if answer and cache is not None:
        cache.put(question, answer)
