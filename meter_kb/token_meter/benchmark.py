"""Token 降本基准：同一批问题在「优化前 / 上下文裁剪 / 语义缓存」三种策略下的真实用量对比。

用法：
    python -X utf8 -m meter_kb.token_meter.benchmark

上下文语料取自 data/docs 下的真实知识库文档（模拟检索命中的片段），
LLM 调用为真实调用，token 数为真实返回值（prompt 侧用 tiktoken 复核）。
输出可直接抄进《Token 计量与降本增效方案》的实测记录表。
"""

import json
import os
import time

from meter_kb.config import RAG_SYSTEM_PROMPT, TOKEN_METER
from meter_kb.llm import make_embed_model
from meter_kb.token_meter import (
    AnswerCache,
    configure,
    count_tokens,
    drain,
    get_store,
    record_cache_hit,
    trim_text,
)

# 固定基准问题集：覆盖说明书 / 检定 / 故障 / 报文 / 选型
QUESTIONS = [
    "单相智能电表的基本电流和最大电流怎么选？",
    "电表显示 Err-04 是什么原因，怎么处理？",
    "1 级电能表在 5% 基本电流下的误差限是多少？",
    "645 规约读总电能量帧怎么组？",
    "集中器抄表失败如何排查？",
    "关口表与普通居民表在准确度等级上有什么区别？",
]

# 长上下文阈值：超过该 token 数才演示出裁剪收益
LONG_CONTEXT_TOKENS = 9000


def _load_corpus() -> str:
    """从真实知识库文档拼出长上下文（模拟一次「深召回」拿回的片段）。"""
    from meter_kb.readers.attachment import extract_text

    parts: list[str] = []
    root = os.path.join(os.path.dirname(TOKEN_METER["db_path"]), "docs")
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in sorted(filenames):
            path = os.path.join(dirpath, name)
            try:
                with open(path, "rb") as f:
                    text = extract_text(name, f.read())
            except Exception:
                continue
            if text:
                parts.append(f"【资料：{name}】\n{text}")
            if sum(count_tokens(p) for p in parts) > LONG_CONTEXT_TOKENS * 2:
                return "\n\n".join(parts)
    return "\n\n".join(parts)


def _ask(prompt: str) -> tuple[str, int]:
    """真实调一次 LLM，返回 (答案, completion_tokens)。"""
    from meter_kb.llm import make_chat_llm

    llm = make_chat_llm()
    parts: list[str] = []
    for chunk in llm.stream([("system", RAG_SYSTEM_PROMPT), ("user", prompt)]):
        text = getattr(chunk, "content", "") or ""
        if text:
            parts.append(text)
    answer = "".join(parts)
    return answer, count_tokens(answer)


def _round(label: str, questions: list[str], context: str, cache: AnswerCache | None,
           use_cache: bool, budget: int | None) -> dict:
    # 缓存开关始终打开（与生产一致）：use_cache 只表示「本轮是否允许读缓存」，
    # 未命中的轮次照常写缓存，供后续轮次命中复用。
    TOKEN_METER["cache_enabled"] = True
    store = get_store()
    rows = []
    for i, q in enumerate(questions, 1):
        hit = cache.get(q) if (cache is not None and use_cache) else None
        if hit is not None:
            p_tok, c_tok, cached = 0, 0, True
            record_cache_hit(scene="benchmark")
            print(f"  [{label}] {i:>2}. 缓存命中  输入 {p_tok:>6} / 输出 {c_tok:>5} / 合计 {p_tok + c_tok:>6}  {q}")
        else:
            prompt = f"知识库检索片段：\n{context}\n\n用户问题：{q}"
            if budget:
                prompt = trim_text(prompt, budget)[0]
            answer, c_tok = _ask(prompt)
            p_tok = count_tokens(RAG_SYSTEM_PROMPT) + count_tokens(prompt)
            if cache is not None:
                cache.put(q, answer)
            cached = False
            print(f"  [{label}] {i:>2}. 真实调用  输入 {p_tok:>6} / 输出 {c_tok:>5} / 合计 {p_tok + c_tok:>6}  {q}")
        rows.append({"q": q, "prompt": p_tok, "completion": c_tok,
                     "total": p_tok + c_tok, "cacheHit": cached})
    drain()
    return {
        "label": label,
        "cache": use_cache,
        "budget": budget,
        "calls": len(rows),
        "cacheHits": sum(1 for r in rows if r["cacheHit"]),
        "promptTokens": sum(r["prompt"] for r in rows),
        "completionTokens": sum(r["completion"] for r in rows),
        "totalTokens": sum(r["total"] for r in rows),
        "rows": rows,
    }


def main() -> None:
    configure()
    context = _load_corpus()
    print(f"基准语料：{len(context)} 字符 / {count_tokens(context)} token")
    cache = AnswerCache(
        os.path.join(os.path.dirname(TOKEN_METER["db_path"]), "answer_cache.db"),
        make_embed_model().get_text_embedding,
    )

    print("=" * 82)
    print("轮次 A：优化前（不裁剪 + 不缓存），全部真实调用")
    a = _round("A 优化前", QUESTIONS, context, cache, use_cache=False, budget=None)
    print("-" * 82)
    print(f"轮次 B：开启上下文裁剪（预算 {TOKEN_METER['context_token_budget']} token），全部真实调用")
    b = _round("B 裁剪后", QUESTIONS, context, cache, use_cache=False,
               budget=int(TOKEN_METER["context_token_budget"]))
    print("-" * 82)
    print("轮次 C：开启语义缓存，同一批问题再次提问（应全部命中）")
    c = _round("C 缓存命中", QUESTIONS, context, cache, use_cache=True,
               budget=int(TOKEN_METER["context_token_budget"]))
    print("=" * 82)

    def pct(new: int, old: int) -> str:
        return "—" if old == 0 else f"{(1 - new / old) * 100:.1f}%"

    print(f"A 优化前：  合计 {a['totalTokens']:>7} token（输入 {a['promptTokens']} / 输出 {a['completionTokens']}），缓存命中 {a['cacheHits']}")
    print(f"B 裁剪后：  合计 {b['totalTokens']:>7} token（输入 {b['promptTokens']} / 输出 {b['completionTokens']}），较 A 下降 {pct(b['totalTokens'], a['totalTokens'])}")
    print(f"C 缓存命中：合计 {c['totalTokens']:>7} token，命中 {c['cacheHits']}/{c['calls']} 次，较 A 下降 {pct(c['totalTokens'], a['totalTokens'])}")

    out = os.path.join(os.path.dirname(TOKEN_METER["db_path"]), "token_benchmark.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"questions": QUESTIONS, "rounds": [a, b, c]}, f, ensure_ascii=False, indent=2)
    print(f"明细已写入 {out}")


if __name__ == "__main__":
    main()
