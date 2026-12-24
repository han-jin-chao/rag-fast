"""离线评测：对评测用例批量计算检索指标与生成指标，输出聚合报告。

设计取舍（面试可讲）：
- 指标用纯 Python 实现（BLEU / ROUGE-L / 引用一致度），不引入需要下载语料的
  第三方评测库，保证容器内开箱即用、结果可复现。
- 检索指标基于「文件级」排序（与线上检索一致：同文件多块取最高分），
  Recall@k / Precision@k / MRR 均按此排序计算。
- 生成走「检索 + 固定提示词 + LLM」的直接 RAG 链路（非 Agent），
  保证评测稳定、可控、可复现，避免 Agent 工具调用的不确定性污染指标。
"""

import difflib
import math
import os
import re
import time
from collections import Counter

from .config import RETRIEVE_MODES
from .llm import make_chat_llm
from .retriever import build_retriever, format_retrieved_nodes, rerank_documents

# ---- 判定阈值（集中在此，便于按业务调整）----
RECALL_PASS = 0.5  # Recall@k 低于该值视为召回不足
HALLUCINATION_FAIL = 0.4  # 幻觉率高于该值判不通过
CITATION_PASS = 0.5  # 引用准确率低于该值判不通过
SUPPORT_THRESHOLD = 0.6  # 单句被上下文支持的最小字符匹配比例

EVAL_SYSTEM_PROMPT = (
    "你是电表领域的智能助手。只能依据【参考资料】回答问题，不得编造资料之外的内容；"
    "若资料不足以回答，请明确说明。回答用中文，结论明确，"
    "并在末尾用 [来源:文件名] 标注依据。"
)

SOURCE_TAG_RE = re.compile(r"^\[来源[:：].*?\]$")


# --------------------------------------------------------------------------- #
# 文本工具
# --------------------------------------------------------------------------- #
def split_sentences(text: str) -> list[str]:
    """按中英文句末标点断句，用于逐句做引用一致性 / 幻觉判定。"""
    parts = re.split(r"(?<=[。！？!?；;\n])", text or "")
    return [p.strip() for p in parts if p.strip()]


def _normalize_file(name: str) -> str:
    """文件名归一化：去路径、去空白、转小写，便于与期望文档比对。"""
    return os.path.basename((name or "").strip()).lower()


def _tokens(text: str) -> list[str]:
    """字符级 token：对中文足够，且避免英文分词的额外依赖。"""
    return list(re.sub(r"\s+", "", text or ""))


# --------------------------------------------------------------------------- #
# 生成层指标
# --------------------------------------------------------------------------- #
def bleu_score(reference: str, hypothesis: str, max_n: int = 4) -> float:
    """简化 BLEU：n-gram 裁剪精度的几何平均 × 短句惩罚。"""
    ref, hyp = _tokens(reference), _tokens(hypothesis)
    if not ref or not hyp:
        return 0.0

    log_sum, used = 0.0, 0
    for n in range(1, max_n + 1):
        if len(hyp) < n:
            break
        ref_ngrams = Counter(tuple(ref[i : i + n]) for i in range(len(ref) - n + 1))
        hyp_ngrams = Counter(tuple(hyp[i : i + n]) for i in range(len(hyp) - n + 1))
        clipped = sum(min(c, ref_ngrams[g]) for g, c in hyp_ngrams.items())
        precision = clipped / sum(hyp_ngrams.values())
        if precision <= 0:
            continue
        log_sum += math.log(precision)
        used += 1
    if used == 0:
        return 0.0

    geo = math.exp(log_sum / used)
    bp = 1.0 if len(hyp) > len(ref) else math.exp(1 - len(ref) / len(hyp))
    return round(geo * bp, 4)


def rouge_l(reference: str, hypothesis: str) -> float:
    """ROUGE-L：基于最长公共子序列的 F1。"""
    ref, hyp = _tokens(reference), _tokens(hypothesis)
    if not ref or not hyp:
        return 0.0

    prev = [0] * (len(hyp) + 1)
    for r in ref:
        cur = [0]
        for j, h in enumerate(hyp, start=1):
            cur.append(prev[j - 1] + 1 if r == h else max(prev[j], cur[j - 1]))
        prev = cur

    lcs = prev[-1]
    p, r = lcs / len(hyp), lcs / len(ref)
    return 0.0 if p + r == 0 else round(2 * p * r / (p + r), 4)


def _sentence_support(sentence: str, context: str) -> float:
    """句子被上下文支持的程度：字符级最长匹配块总长度 / 句子长度。"""
    s = re.sub(r"\s+", "", sentence)
    if not s:
        return 1.0
    sm = difflib.SequenceMatcher(None, s, context, autojunk=False)
    matched = sum(b.size for b in sm.get_matching_blocks())
    return matched / len(s)


def citation_metrics(answer: str, contexts: list[str]) -> dict:
    """逐句判定回答是否有检索上下文支撑，得出引用准确率与幻觉率。

    返回 {citationAccuracy, hallucinationRate, unsupported}。
    """
    context = re.sub(r"\s+", "", "".join(contexts))
    sentences = split_sentences(answer)
    if not sentences:
        return {"citationAccuracy": 1.0, "hallucinationRate": 0.0, "unsupported": []}

    supported = 0
    unsupported: list[str] = []
    for s in sentences:
        core = SOURCE_TAG_RE.sub("", s).strip()
        if not core:  # 纯来源标注行，视为合规
            supported += 1
        elif _sentence_support(core, context) >= SUPPORT_THRESHOLD:
            supported += 1
        else:
            unsupported.append(s)

    acc = supported / len(sentences)
    return {
        "citationAccuracy": round(acc, 4),
        "hallucinationRate": round(1 - acc, 4),
        "unsupported": unsupported,
    }


# --------------------------------------------------------------------------- #
# 检索层指标
# --------------------------------------------------------------------------- #
def rank_files(nodes) -> list[dict]:
    """把召回节点按文件聚合成文件级排序（同文件取最高分），与线上检索一致。"""
    best: dict[str, float] = {}
    for n in nodes:
        fn = n.node.metadata.get("file_name", "未知")
        sc = float(n.score or 0.0)
        if fn not in best or sc > best[fn]:
            best[fn] = sc
    ordered = sorted(best.items(), key=lambda kv: kv[1], reverse=True)
    return [{"fileName": fn, "score": round(sc, 4)} for fn, sc in ordered]


def retrieval_metrics(ranked: list[dict], expected_docs: list[str], k: int) -> dict:
    """Recall@k / Precision@k / MRR / Hit@k，基于文件级排序与期望文档集合。"""
    exp = {_normalize_file(x) for x in expected_docs if x and x.strip()}
    if not exp:
        return {"recallAtK": None, "precisionAtK": None, "mrr": None, "hitAtK": None}

    top = [_normalize_file(r["fileName"]) for r in ranked[:k]]
    hits = sum(1 for f in top if f in exp)

    mrr = 0.0
    for i, f in enumerate(top, start=1):
        if f in exp:
            mrr = 1.0 / i
            break

    return {
        "recallAtK": round(hits / len(exp), 4),
        "precisionAtK": round(hits / k, 4) if k else 0.0,
        "mrr": round(mrr, 4),
        "hitAtK": 1.0 if hits else 0.0,
    }


def ndcg_at_k(ranked: list[dict], expected_docs: list[str], k: int) -> float | None:
    """NDCG@k：相关=1（二元），按位置折损 DCG / IDCG，衡量排序质量。

    DCG@k = Σ_{i=1..k} rel_i / log2(i+1)，i 为 1 起始名次；
    IDCG 为理想排序（相关文档全部排在前面）的 DCG；无相关文档时返回 None。
    ranked 为 [{fileName, score}] 文件级排序，expected_docs 为期望文件名列表。
    """
    exp = {_normalize_file(x) for x in expected_docs if x and x.strip()}
    if not exp or k <= 0:
        return None

    gains = [1.0 if _normalize_file(r["fileName"]) in exp else 0.0 for r in ranked[:k]]
    dcg = sum(g / math.log2(i + 2) for i, g in enumerate(gains))
    if dcg <= 0:
        return 0.0

    ideal = [1.0] * min(len(exp), k)
    idcg = sum(g / math.log2(i + 2) for i, g in enumerate(ideal))
    return round(dcg / idcg, 4) if idcg > 0 else None


# --------------------------------------------------------------------------- #
# 单条评测
# --------------------------------------------------------------------------- #
def generate_answer(llm, question: str, nodes) -> str:
    """用检索上下文 + 固定提示词直接生成答案（评测专用，走稳定 RAG 链路）。"""
    context = format_retrieved_nodes(nodes)
    msg = llm.invoke(
        [
            ("system", EVAL_SYSTEM_PROMPT),
            ("user", f"【参考资料】\n{context}\n\n【问题】\n{question}"),
        ]
    )
    return getattr(msg, "content", "") or ""


def evaluate_case(index, case: dict, mode: str, k: int, llm) -> dict:
    """评测单条用例，返回带全部指标的字典（camelCase 与前端契约一致）。"""
    question = (case.get("question") or "").strip()
    group = case.get("group") or "通用"
    expected_answer = case.get("expected_answer") or ""
    expected_docs = case.get("expected_docs") or []

    base = {
        "id": case.get("id"),
        "group": group,
        "question": question,
        "expectedAnswer": expected_answer,
        "expectedDocs": expected_docs,
        "rankedDocs": [],
        "rawCount": 0,
        "answer": "",
        "recallAtK": None,
        "precisionAtK": None,
        "mrr": None,
        "hitAtK": None,
        "citationAccuracy": None,
        "hallucinationRate": None,
        "unsupported": [],
        "bleu": None,
        "rougeL": None,
        "passed": False,
        "failReason": None,
        "errorMsg": None,
        "latencyMs": 0,
    }
    if not question:
        base["failReason"] = "问题为空"
        return base

    cfg = RETRIEVE_MODES.get(mode) or RETRIEVE_MODES["deep"]
    t0 = time.perf_counter()
    try:
        retriever = build_retriever(index, mode)
        nodes = retriever.retrieve(question)
        base["rawCount"] = len(nodes)

        if cfg.use_rerank and nodes:
            nodes = rerank_documents(question, nodes, cfg.rerank_top_k)
        ctx_nodes = nodes[: cfg.rerank_top_k if cfg.use_rerank else cfg.retrieve_top_k]

        ranked = rank_files(nodes)
        base["rankedDocs"] = [r["fileName"] for r in ranked]
        base.update(retrieval_metrics(ranked, expected_docs, k))

        answer = generate_answer(llm, question, ctx_nodes)
        base["answer"] = answer
        cm = citation_metrics(answer, [n.node.text for n in ctx_nodes])
        base.update(cm)

        if expected_answer.strip():
            base["bleu"] = bleu_score(expected_answer, answer)
            base["rougeL"] = rouge_l(expected_answer, answer)

        reasons = []
        if base["recallAtK"] is not None and base["recallAtK"] < RECALL_PASS:
            reasons.append("召回不足")
        if (
            base["hallucinationRate"] is not None
            and base["hallucinationRate"] > HALLUCINATION_FAIL
        ):
            reasons.append("存在幻觉")
        if (
            base["citationAccuracy"] is not None
            and base["citationAccuracy"] < CITATION_PASS
        ):
            reasons.append("引用不准确")

        base["failReason"] = "、".join(reasons) if reasons else None
        base["passed"] = not reasons
    except Exception as exc:  # noqa: BLE001 单条失败不影响整批
        base["errorMsg"] = str(exc)
        base["failReason"] = "评测异常"
        base["passed"] = False
    finally:
        base["latencyMs"] = int((time.perf_counter() - t0) * 1000)
    return base


# --------------------------------------------------------------------------- #
# 聚合
# --------------------------------------------------------------------------- #
def _avg(values: list) -> float | None:
    vals = [v for v in values if v is not None]
    return round(sum(vals) / len(vals), 4) if vals else None


def aggregate(results: list[dict]) -> dict:
    """整批聚合：总量、通过率、各指标均值、分组统计。"""
    total = len(results)
    passed = sum(1 for r in results if r.get("passed"))
    groups = sorted({r.get("group") or "通用" for r in results})

    by_group = {}
    for g in groups:
        sub = [r for r in results if (r.get("group") or "通用") == g]
        gp = sum(1 for r in sub if r.get("passed"))
        by_group[g] = {
            "total": len(sub),
            "passed": gp,
            "passRate": round(gp / len(sub), 4) if sub else None,
            "avgRecall": _avg([r.get("recallAtK") for r in sub]),
            "avgHallucination": _avg([r.get("hallucinationRate") for r in sub]),
        }

    return {
        "total": total,
        "passed": passed,
        "passRate": round(passed / total, 4) if total else None,
        "avgRecall": _avg([r.get("recallAtK") for r in results]),
        "avgPrecision": _avg([r.get("precisionAtK") for r in results]),
        "avgMrr": _avg([r.get("mrr") for r in results]),
        "avgBleu": _avg([r.get("bleu") for r in results]),
        "avgRouge": _avg([r.get("rougeL") for r in results]),
        "avgCitation": _avg([r.get("citationAccuracy") for r in results]),
        "avgHallucination": _avg([r.get("hallucinationRate") for r in results]),
        "byGroup": by_group,
    }


def run_evaluation(index, cases: list[dict], mode: str = "deep", k: int = 5) -> dict:
    """批量评测入口：逐条跑检索 + 生成，返回 {cases, metrics}。"""
    llm = make_chat_llm(streaming=False)
    started = time.perf_counter()
    results = [evaluate_case(index, c, mode, k, llm) for c in cases]
    metrics = aggregate(results)
    metrics["mode"] = mode
    metrics["k"] = k
    metrics["totalLatencyMs"] = int((time.perf_counter() - started) * 1000)
    return {"cases": results, "metrics": metrics}
