"""内置评测指标：检索层（Recall/MRR/Precision/NDCG/Hit）+ 生成层（BLEU/ROUGE-L/引用/幻觉）。

优先复用 meter_kb.evaluation 的纯 Python 实现；缺依赖（如未安装 llama_index）时
自动回退到本模块内置的等价实现，保证纯标准库环境可用。

指标函数签名：fn(sample: HarnessSample, output: TargetOutput) -> float | None
  · 期望文档为空 → 检索指标返回 None（不适用）
  · 期望答案为空或回答为空 → 生成指标返回 None（不适用）
"""

from __future__ import annotations

import difflib
import math
import os
import re
from collections import Counter
from typing import Any

from .registry import registry
from .types import HarnessSample, TargetOutput

DEFAULT_K = 5

# --------------------------------------------------------------------------- #
# 指标实现：优先复用 meter_kb.evaluation，缺依赖时用内置等价实现兜底
# --------------------------------------------------------------------------- #
try:  # pragma: no cover - 依赖环境分支
    from ..evaluation import bleu_score as _bleu_score
    from ..evaluation import citation_metrics as _citation_metrics
    from ..evaluation import ndcg_at_k as _ndcg_at_k
    from ..evaluation import retrieval_metrics as _retrieval_metrics
    from ..evaluation import rouge_l as _rouge_l

    _SOURCE = "meter_kb.evaluation"
except Exception:  # noqa: BLE001 缺 llama_index / requests 等依赖时走内置兜底
    _SOURCE = "harness.metrics(内置兜底)"

    _SOURCE_TAG_RE = re.compile(r"^\[来源[:：].*?\]$")
    _SUPPORT_THRESHOLD = 0.6

    def _normalize_file(name: str) -> str:
        return os.path.basename((name or "").strip()).lower()

    def _tokens(text: str) -> list[str]:
        return list(re.sub(r"\s+", "", text or ""))

    def _split_sentences(text: str) -> list[str]:
        parts = re.split(r"(?<=[。！？!?；;\n])", text or "")
        return [p.strip() for p in parts if p.strip()]

    def _bleu_score(reference: str, hypothesis: str, max_n: int = 4) -> float:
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

    def _rouge_l(reference: str, hypothesis: str) -> float:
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
        s = re.sub(r"\s+", "", sentence)
        if not s:
            return 1.0
        sm = difflib.SequenceMatcher(None, s, context, autojunk=False)
        matched = sum(b.size for b in sm.get_matching_blocks())
        return matched / len(s)

    def _citation_metrics(answer: str, contexts: list[str]) -> dict:
        context = re.sub(r"\s+", "", "".join(contexts))
        sentences = _split_sentences(answer)
        if not sentences:
            return {"citationAccuracy": 1.0, "hallucinationRate": 0.0, "unsupported": []}
        supported = 0
        unsupported: list[str] = []
        for s in sentences:
            core = _SOURCE_TAG_RE.sub("", s).strip()
            if not core or _sentence_support(core, context) >= _SUPPORT_THRESHOLD:
                supported += 1
            else:
                unsupported.append(s)
        acc = supported / len(sentences)
        return {
            "citationAccuracy": round(acc, 4),
            "hallucinationRate": round(1 - acc, 4),
            "unsupported": unsupported,
        }

    def _retrieval_metrics(ranked: list[dict], expected_docs: list[str], k: int) -> dict:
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

    def _ndcg_at_k(ranked: list[dict], expected_docs: list[str], k: int) -> float | None:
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
# 取值辅助
# --------------------------------------------------------------------------- #
def _resolve_k(sample: HarnessSample, output: TargetOutput, default_k: int) -> int:
    """k 取值优先级：sample.metadata["k"] > output.extra["k"] > default_k。"""
    for src in (sample.metadata or {}, output.extra or {}):
        if isinstance(src, dict) and src.get("k") is not None:
            try:
                k = int(src["k"])
                if k > 0:
                    return k
            except (TypeError, ValueError):
                continue
    try:
        k = int(default_k)
    except (TypeError, ValueError):
        k = DEFAULT_K
    return k if k > 0 else DEFAULT_K


def _normalize_ranked(output: TargetOutput) -> list[dict[str, Any]]:
    """把 output.ranked_docs 规整为 [{fileName, score}]，兼容字符串与 file_name 键。"""
    ranked: list[dict[str, Any]] = []
    for item in output.ranked_docs or []:
        if isinstance(item, dict):
            fn = item.get("fileName") or item.get("file_name") or item.get("file") or ""
            try:
                score = float(item.get("score") or 0.0)
            except (TypeError, ValueError):
                score = 0.0
            ranked.append({"fileName": str(fn), "score": score})
        elif isinstance(item, str):
            ranked.append({"fileName": item, "score": 0.0})
    return ranked


# --------------------------------------------------------------------------- #
# 指标工厂
# --------------------------------------------------------------------------- #
def _make_retrieval_metric(key: str, default_k: int):
    def _metric(sample: HarnessSample, output: TargetOutput) -> float | None:
        if not sample.expected_docs:
            return None
        if _unjudgeable(sample):
            return None
        k = _resolve_k(sample, output, default_k)
        ranked = _normalize_ranked(output)
        if key == "ndcgAtK":
            return _ndcg_at_k(ranked, sample.expected_docs, k)
        value = _retrieval_metrics(ranked, sample.expected_docs, k).get(key)
        return None if value is None else float(value)

    return _metric


def _make_bleu(default_k: int):
    def _metric(sample: HarnessSample, output: TargetOutput) -> float | None:
        if not (sample.expected_answer or "").strip():
            return None
        if not (output.answer or "").strip():
            return None
        return float(_bleu_score(sample.expected_answer, output.answer))

    return _metric


def _make_rouge(default_k: int):
    def _metric(sample: HarnessSample, output: TargetOutput) -> float | None:
        if not (sample.expected_answer or "").strip():
            return None
        if not (output.answer or "").strip():
            return None
        return float(_rouge_l(sample.expected_answer, output.answer))

    return _metric


def _make_citation(key: str, default_k: int):
    def _metric(sample: HarnessSample, output: TargetOutput) -> float | None:
        if not (output.answer or "").strip():
            return None
        contexts = [c for c in (output.contexts or []) if (c or "").strip()]
        if not contexts:
            # 无检索上下文时该指标不适用（guard / loop / agent 等目标），
            # 返回 None 而不是让每个句子都判为「无支撑」从而产出 0.0 / 1.0 假值。
            return None
        cm = _citation_metrics(output.answer, contexts)
        value = cm.get(key)
        return None if value is None else float(value)

    return _metric


def _char_ngrams(text: str, n: int = 2) -> set[str]:
    """字符 n-gram 集合：中文按字窗口，去掉空白后计算。"""
    s = re.sub(r"\s+", "", text or "")
    return {s[i : i + n] for i in range(max(0, len(s) - n + 1))}


def _unjudgeable(sample: HarnessSample) -> bool:
    """标注审计判定为「答案无法由现有语料支撑」的样本不参与主指标。

    `labelAudit.flag=answer_not_covered` 由 scripts/fix_eval_labels.py 写入，
    这类样本单独统计，避免污染 Recall/Hit 分母。
    """
    audit = (sample.metadata or {}).get("labelAudit")
    return isinstance(audit, dict) and audit.get("flag") == "answer_not_covered"


def _make_answer_coverage(default_k: int):
    """答案内容支撑度：top-k 上下文**整体**对期望答案字符 2-gram 的覆盖率。

    用拼接而非单块 max：长答案 / 表格类答案常跨 2~3 块，单块口径会系统性低估
    （实测全体 0.8514 → 拼接 0.9152）。与 RAGAS context recall 语义一致。
    """

    def _metric(sample: HarnessSample, output: TargetOutput) -> float | None:
        if _unjudgeable(sample):
            return None
        answer = (sample.expected_answer or "").strip()
        if not answer:
            return None
        contexts = [c for c in (output.contexts or []) if c]
        if not contexts:
            return 0.0
        want = _char_ngrams(answer)
        if not want:
            return None
        got = _char_ngrams("\n".join(contexts))
        return round(len(want & got) / len(want), 4)

    return _metric


# 内置指标定义：(name, builder(k) -> 指标函数, description)
_BUILTIN_METRICS: list[tuple[str, Any, str]] = [
    ("recallAtK", lambda k: _make_retrieval_metric("recallAtK", k), "Recall@k：期望文档在 top-k 中的命中比例（文件级）"),
    ("mrr", lambda k: _make_retrieval_metric("mrr", k), "MRR：首个命中期望文档名次的倒数"),
    ("precisionAtK", lambda k: _make_retrieval_metric("precisionAtK", k), "Precision@k：top-k 中命中期望文档的比例"),
    ("ndcgAtK", lambda k: _make_retrieval_metric("ndcgAtK", k), "NDCG@k：二元相关性下的排序质量"),
    ("hitAtK", lambda k: _make_retrieval_metric("hitAtK", k), "Hit@k：top-k 是否至少命中一个期望文档"),
    ("answerCoverage", lambda k: _make_answer_coverage(k), "答案覆盖度：top-k 块中与期望答案 2-gram 重合度最高的单块比例（0~1）"),
    ("bleu", lambda k: _make_bleu(k), "BLEU：期望答案与生成答案的字符级 n-gram 精度"),
    ("rougeL", lambda k: _make_rouge(k), "ROUGE-L：期望答案与生成答案的 LCS F1"),
    ("citationAccuracy", lambda k: _make_citation("citationAccuracy", k), "引用准确率：回答中句子被检索上下文支撑的比例"),
    ("hallucinationRate", lambda k: _make_citation("hallucinationRate", k), "幻觉率：1 - 引用准确率（回答中无上下文支撑的句子占比）"),
]


def register_builtin_metrics(k: int = DEFAULT_K) -> list[str]:
    """注册内置指标（k 为默认 top-k；单条样本可用 metadata/extra 里的 k 覆盖）。"""
    names: list[str] = []
    for name, builder, desc in _BUILTIN_METRICS:
        registry.register_metric(name, builder(k), desc)
        names.append(name)
    return names


def metric_source() -> str:
    """返回当前使用的指标实现来源，便于诊断（evaluation 复用 / 内置兜底）。"""
    return _SOURCE


# 模块导入时自动注册内置指标（默认 k=5）
register_builtin_metrics()
