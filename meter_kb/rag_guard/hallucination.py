"""防编造多重校验（纯标准库）。

四层校验：
  ① 引用校验：答案里的 [来源:xxx] 必须存在于检索到的文件名集合；
  ② 句子支撑校验：每个句子与上下文的词（bigram）重叠率，低于阈值标记 unsupported；
  ③ 数字校验：答案里的数字必须在上下文出现，否则标记；
  ④ 拒答判定：上下文与问题完全无关时，答案必须包含拒答话术，否则违规。

guard_answer 在校验不通过时返回降级答案并 blocked=True。
"""

from __future__ import annotations

import re

# 引用：[来源:xxx] / [来源：xxx] / [source:xxx]
_CITE_RE = re.compile(r"\[(?:来源|source)\s*[:：]\s*([^\]]+)\]", re.IGNORECASE)
# 数字（含小数）
_NUM_RE = re.compile(r"\d+(?:\.\d+)?")
# 句子切分（中文/英文句末标点、分号、换行）
_SENT_SPLIT_RE = re.compile(r"(?<=[。！？!?；;\n])")
# 非词字符（保留中英文与数字）
_NON_WORD_RE = re.compile(r"[\s\W_]+", re.UNICODE)

# 拒答话术
_REFUSAL_PHRASES = (
    "知识库暂无相关依据",
    "暂无相关依据",
    "无法确认",
    "无法回答",
    "没有相关",
    "未提供",
    "资料中未",
    "资料中没有",
)

DEFAULT_THRESHOLDS = {
    "sentence_overlap": 0.6,  # 句子与上下文的 bigram 重叠率下限
    "question_context_overlap": 0.2,  # 问题与上下文的 bigram 重叠率下限（低于则视为无关）
}


def _bigrams(text: str) -> set[str]:
    """字符 bigram 集合（中文按字、英文按词边界粗粒度），用于词重叠率。"""
    cleaned = _NON_WORD_RE.sub("", text or "")
    if len(cleaned) < 2:
        return {cleaned} if cleaned else set()
    return {cleaned[i : i + 2] for i in range(len(cleaned) - 1)}


def _ctx_text(ctx) -> str:
    if isinstance(ctx, str):
        return ctx
    if isinstance(ctx, dict):
        return str(ctx.get("text") or ctx.get("content") or "")
    text = getattr(ctx, "text", None)
    if text:
        return str(text)
    md = getattr(ctx, "metadata", None) or {}
    return str(md.get("parent_text") or "")


def _ctx_name(ctx) -> str:
    if isinstance(ctx, str):
        return ""
    if isinstance(ctx, dict):
        return str(ctx.get("file_name") or ctx.get("rel_path") or ctx.get("name") or "")
    md = getattr(ctx, "metadata", None)
    if isinstance(md, dict):
        return str(md.get("file_name") or md.get("rel_path") or "")
    return ""


def _split_sentences(text: str) -> list[str]:
    return [p.strip() for p in _SENT_SPLIT_RE.split(text or "") if p.strip()]


def _cite_ok(cite: str, names: set[str]) -> bool:
    if not names:
        return True
    c = (cite or "").strip().lower()
    if not c:
        return True
    for n in names:
        nl = n.lower()
        if c in nl or nl in c:
            return True
    return False


def _num_in_context(num: str, ctx_text: str) -> bool:
    if num in ctx_text:
        return True
    try:
        f = float(num)
    except ValueError:
        return False
    candidates = [f"{f:g}"]
    if f.is_integer():
        candidates.append(f"{f:.0f}")
    return any(c and c in ctx_text for c in candidates)


def _has_refusal(answer: str) -> bool:
    return any(p in (answer or "") for p in _REFUSAL_PHRASES)


def verify_answer(
    answer: str,
    contexts,
    question: str,
    thresholds: dict | None = None,
) -> dict:
    """四层校验，返回 {faithful, score, unsupported_sentences, citations_ok, checks}。"""
    th = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
    answer = answer or ""
    ctx_text = "\n".join(_ctx_text(c) for c in (contexts or []))
    names = {_ctx_name(c) for c in (contexts or []) if _ctx_name(c)}

    # ① 引用校验
    citations = [c.strip() for c in _CITE_RE.findall(answer)]
    bad_citations = [c for c in citations if not _cite_ok(c, names)]
    citations_ok = not bad_citations

    # ② 句子支撑校验（先剥离引用标记，引用由 ① 单独校验）
    prose = _CITE_RE.sub("", answer)
    ctx_tokens = _bigrams(ctx_text)
    unsupported: list[dict] = []
    supported = 0
    for sent in _split_sentences(prose):
        toks = _bigrams(sent)
        if not toks:
            continue
        overlap = len(toks & ctx_tokens) / len(toks)
        if overlap < th["sentence_overlap"]:
            unsupported.append({"sentence": sent, "overlap": round(overlap, 3)})
        else:
            supported += 1
    total_sent = supported + len(unsupported)
    sentence_score = supported / total_sent if total_sent else 1.0

    # ③ 数字校验
    numbers = _NUM_RE.findall(answer)
    unsupported_numbers = [n for n in numbers if not _num_in_context(n, ctx_text)]
    number_score = 1 - (len(unsupported_numbers) / len(numbers)) if numbers else 1.0

    # ④ 拒答判定
    q_tokens = _bigrams(question or "")
    q_overlap = len(q_tokens & ctx_tokens) / len(q_tokens) if q_tokens else 1.0
    context_irrelevant = q_overlap < th["question_context_overlap"]
    refusal_violation = context_irrelevant and not _has_refusal(answer)
    refusal_score = 0.0 if refusal_violation else 1.0

    score = round(
        0.25 * (1.0 if citations_ok else 0.0)
        + 0.35 * sentence_score
        + 0.25 * number_score
        + 0.15 * refusal_score,
        3,
    )
    faithful = (
        citations_ok
        and not unsupported
        and not unsupported_numbers
        and not refusal_violation
    )

    return {
        "faithful": faithful,
        "score": score,
        "unsupported_sentences": [u["sentence"] for u in unsupported],
        "citations_ok": citations_ok,
        "checks": {
            "citation": {
                "ok": citations_ok,
                "citations": citations,
                "bad": bad_citations,
            },
            "sentence": {
                "supported": supported,
                "total": total_sent,
                "score": round(sentence_score, 3),
                "details": unsupported,
            },
            "number": {
                "total": len(numbers),
                "unsupported": unsupported_numbers,
                "score": round(number_score, 3),
            },
            "refusal": {
                "context_irrelevant": context_irrelevant,
                "violation": refusal_violation,
                "question_context_overlap": round(q_overlap, 3),
            },
        },
    }


def _most_relevant_name(contexts, question: str) -> str:
    """取与问题最相关的上下文文件名（用于降级答案的「请参考」提示）。"""
    q_tokens = _bigrams(question or "")
    best_name, best_overlap = "", -1.0
    for ctx in contexts or []:
        name = _ctx_name(ctx)
        if not name:
            continue
        toks = _bigrams(_ctx_text(ctx))
        overlap = len(q_tokens & toks) / len(q_tokens) if q_tokens else 0.0
        if overlap > best_overlap:
            best_name, best_overlap = name, overlap
    return best_name


def _reason(result: dict) -> str:
    checks = result["checks"]
    parts: list[str] = []
    if not checks["citation"]["ok"]:
        parts.append(f"引用了不存在的来源：{checks['citation']['bad']}")
    if result["unsupported_sentences"]:
        parts.append(f"{len(result['unsupported_sentences'])} 句缺乏上下文支撑")
    if checks["number"]["unsupported"]:
        parts.append(f"数字无出处：{checks['number']['unsupported']}")
    if checks["refusal"]["violation"]:
        parts.append("上下文与问题无关但未拒答")
    return "；".join(parts) or "校验未通过"


def guard_answer(answer: str, contexts, question: str, llm=None) -> dict:
    """校验答案；不通过则返回降级答案并 blocked=True。

    :param llm: 可选 LLM，仅用于附加交叉判断（try/except 降级），规则结果为准。
    """
    result = verify_answer(answer, contexts, question)
    if llm is not None:
        try:
            ctx_joined = "\n".join(_ctx_text(c) for c in (contexts or []))[:2000]
            prompt = (
                "判断下面的回答是否都能从给定资料中得到支持，只回答 支持 或 不支持。\n"
                f"资料：{ctx_joined}\n"
                f"回答：{answer}"
            )
            out = llm.invoke(prompt)
            result["checks"]["llm_judgement"] = str(getattr(out, "content", out) or "").strip()
        except Exception:  # noqa: BLE001 LLM 交叉判断失败不影响规则结论
            pass

    if result["faithful"]:
        return {"answer": answer, "blocked": False, "reason": "", "verified": result}

    name = _most_relevant_name(contexts, question)
    degraded = (
        f"根据现有资料无法确认，请参考：{name}"
        if name
        else "根据现有资料无法确认，知识库暂无相关依据。"
    )
    return {
        "answer": degraded,
        "blocked": True,
        "reason": _reason(result),
        "verified": result,
    }
