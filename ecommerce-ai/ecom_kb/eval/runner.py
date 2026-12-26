"""评测执行器：检索指标 + LLM-as-judge 生成指标 + 聚合。

设计要点：
  · 检索指标（Recall@k / Hit@k / MRR / Precision@k）优先基于 ecom_kb.retriever.build_retriever；
  · 生成指标用 ecom_kb.llm 的对话模型做 LLM-as-judge（正确性 / 忠实度 / 相关性 0~1）；
  · BLEU / ROUGE-L 为纯 Python 离线指标，始终计算，作为 judge 缺失时的兜底；
  · 依赖（llama_index / 外部 LLM / Embedding）全部延迟导入；当外部服务不可用
    （如额度耗尽 402、网络中断）时自动降级：
        - 检索 → 本地 BM25（纯 Python，读 data/docs，无需向量服务）
        - 生成 → 抽取式兜底答案（取与问题词重叠最高的检索块）
        - 评判 → 跳过 LLM judge，passRate 改用 ROUGE-L 阈值口径
    全程不抛异常。
  · 用例级并发（ThreadPoolExecutor），体现高并发评测。
"""

from __future__ import annotations

import math
import logging
import re
import threading
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from ..config import (
    DOCS_DIR,
    EVAL_OFFLINE_PASS_THRESHOLD,
    EVAL_PASS_THRESHOLD,
    EVAL_USE_JUDGE,
    EVAL_WORKERS,
    RETRIEVE_MODES,
    SUPPORTED_EXTS,
)
from .dataset import EvalCase, EvalDataset

# --------------------------------------------------------------------------- #
# 提示词
# --------------------------------------------------------------------------- #
RAG_PROMPT = (
    "你是工业品电商平台的智能客服。请严格依据下方【知识库片段】回答问题，"
    "不得补充片段中没有的内容；若片段不足以回答，直接说明「知识库暂无相关依据」。\n"
    "回答用中文，结论明确，并在末尾用 [来源:文件名] 标注引用。\n\n"
    "【知识库片段】\n{context}\n\n"
    "【问题】{question}\n\n"
    "【回答】"
)

JUDGE_PROMPT = (
    "你是严谨的评测专家。给定【问题】【参考答案】【知识库片段】【模型回答】，"
    "请分别打分（0~1，保留两位小数）：\n"
    "1. correctness 正确性：模型回答的事实是否与参考答案/知识库片段一致，数值、型号、政策是否准确；\n"
    "2. faithfulness 忠实度：模型回答是否只依据知识库片段、没有编造片段外的内容；\n"
    "3. relevance 相关性：模型回答是否切题、完整回应了问题。\n"
    "只输出一个 JSON 对象，不要多余文字，格式：\n"
    '{{\"correctness\": 0.0, \"faithfulness\": 0.0, \"relevance\": 0.0, \"reason\": \"简述\"}}\n\n'
    "【问题】{question}\n"
    "【参考答案】{expected}\n"
    "【知识库片段】{context}\n"
    "【模型回答】{answer}\n"
)


# --------------------------------------------------------------------------- #
# 分词 & 离线指标（纯 Python，无第三方依赖）
# --------------------------------------------------------------------------- #
def _tokens(text: str) -> list[str]:
    """中文按字符切分，英文/数字按词切分（统一小写）。"""
    text = (text or "").lower()
    tokens: list[str] = []
    for chunk in re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]", text):
        if re.fullmatch(r"[a-z0-9]+", chunk):
            tokens.append(chunk)
        else:
            tokens.extend(list(chunk))
    return tokens


def _ngrams(tokens: list[str], n: int) -> list[tuple]:
    return [tuple(tokens[i:i + n]) for i in range(len(tokens) - n + 1)]


def bleu_score(candidate: str, reference: str, max_n: int = 4) -> float:
    """字符/词级 BLEU-4（带 brevity penalty 与加性平滑）。"""
    cand = _tokens(candidate)
    ref = _tokens(reference)
    if not cand or not ref:
        return 0.0
    precisions = []
    for n in range(1, max_n + 1):
        c_ng = _ngrams(cand, n)
        if not c_ng:
            precisions.append(0.0)
            continue
        r_count = Counter(_ngrams(ref, n))
        c_count = Counter(c_ng)
        overlap = sum(min(c_count[g], r_count[g]) for g in c_count)
        precisions.append(overlap / len(c_ng))
    precisions = [p if p > 0 else 1e-7 for p in precisions]
    bp = 1.0 if len(cand) >= len(ref) else math.exp(1 - len(ref) / len(cand))
    geo = math.exp(sum(math.log(p) for p in precisions) / max_n)
    return round(bp * geo, 4)


def _lcs_len(a: list, b: list) -> int:
    if not a or not b:
        return 0
    prev = [0] * (len(b) + 1)
    for i in range(1, len(a) + 1):
        cur = [0] * (len(b) + 1)
        ai = a[i - 1]
        for j in range(1, len(b) + 1):
            if ai == b[j - 1]:
                cur[j] = prev[j - 1] + 1
            else:
                cur[j] = prev[j] if prev[j] >= cur[j - 1] else cur[j - 1]
        prev = cur
    return prev[len(b)]


def rouge_l(candidate: str, reference: str) -> dict:
    """ROUGE-L（字符/词级 LCS 的 P/R/F1）。"""
    cand = _tokens(candidate)
    ref = _tokens(reference)
    if not cand or not ref:
        return {"rougeL_p": 0.0, "rougeL_r": 0.0, "rougeL_f1": 0.0}
    lcs = _lcs_len(cand, ref)
    p = lcs / len(cand)
    r = lcs / len(ref)
    f1 = (2 * p * r / (p + r)) if (p + r) > 0 else 0.0
    return {"rougeL_p": round(p, 4), "rougeL_r": round(r, 4), "rougeL_f1": round(f1, 4)}


# --------------------------------------------------------------------------- #
# 检索指标
# --------------------------------------------------------------------------- #
def _node_file(node) -> str:
    md = getattr(node, "metadata", None) or {}
    return md.get("file_name") or md.get("source") or ""


def retrieval_metrics(retrieved_files: list[str], expected_docs: list[str], k: int) -> dict:
    """Recall@k / Hit@k / MRR / Precision@k。"""
    expected = {d for d in (expected_docs or []) if d}
    topk = retrieved_files[:k]
    if not expected:
        return {"recall@k": 0.0, "hit@k": 0.0, "mrr": 0.0, "precision@k": 0.0}
    rel = [f for f in topk if f in expected]
    recall = len(set(rel)) / len(expected)
    hit = 1.0 if rel else 0.0
    mrr = 0.0
    for i, f in enumerate(topk):
        if f in expected:
            mrr = 1.0 / (i + 1)
            break
    precision = len(rel) / k if k > 0 else 0.0
    return {
        "recall@k": round(recall, 4),
        "hit@k": round(hit, 4),
        "mrr": round(mrr, 4),
        "precision@k": round(precision, 4),
    }


# --------------------------------------------------------------------------- #
# 本地 BM25 兜底检索（外部向量服务不可用时）
# --------------------------------------------------------------------------- #
def _bm25_tokens(text: str) -> list[str]:
    """BM25 分词：字符 unary + bigram + 英文词，提升中文匹配。"""
    toks = _tokens(text)
    bigrams = [toks[i] + toks[i + 1] for i in range(len(toks) - 1)]
    return toks + bigrams


def _split_chunks(text: str, size: int = 500) -> list[str]:
    """按空行分段后合并成 ~size 字的块。"""
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    buf = ""
    for p in paras:
        if len(buf) + len(p) + 1 > size and buf:
            chunks.append(buf)
            buf = p
        else:
            buf = f"{buf}\n{p}".strip()
    if buf:
        chunks.append(buf)
    return chunks or ([text.strip()] if text.strip() else [])


class _LocalBM25:
    """纯 Python BM25 检索器（离线兜底，无需任何外部服务）。"""

    def __init__(self, docs: list[tuple[str, str]]):
        self.docs = docs
        self.tokens = [_bm25_tokens(t) for _, t in docs]
        self.tf = [Counter(t) for t in self.tokens]
        self.dl = [len(t) for t in self.tokens]
        self.avgdl = (sum(self.dl) / len(self.dl)) if self.dl else 0.0
        self.N = len(docs)
        self.df: Counter = Counter()
        for toks in self.tokens:
            for w in set(toks):
                self.df[w] += 1

    def retrieve(self, query: str, k: int) -> list[tuple[str, str, float]]:
        q = _bm25_tokens(query)
        if not q or self.N == 0:
            return []
        scored: list[tuple[float, int]] = []
        for i in range(self.N):
            score = 0.0
            for w in q:
                f = self.tf[i].get(w, 0)
                if not f:
                    continue
                idf = math.log(1 + (self.N - self.df[w] + 0.5) / (self.df[w] + 0.5))
                denom = f + 1.5 * (1 - 0.75 + 0.75 * (self.dl[i] / self.avgdl if self.avgdl else 1))
                score += idf * (f * 2.2) / denom
            if score > 0:
                scored.append((score, i))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [(self.docs[i][0], self.docs[i][1], s) for s, i in scored[:k]]


_BM25_CACHE: dict = {}


def _get_bm25() -> "_LocalBM25 | None":
    """惰性构建并缓存本地 BM25（读 data/docs 下的文本类文档）。"""
    if "bm25" in _BM25_CACHE:
        return _BM25_CACHE["bm25"]
    docs_dir = Path(DOCS_DIR)
    if not docs_dir.is_absolute():
        docs_dir = Path(__file__).resolve().parent.parent.parent / docs_dir
    docs: list[tuple[str, str]] = []
    if docs_dir.exists():
        for fp in sorted(docs_dir.rglob("*")):
            if fp.suffix.lower() not in SUPPORTED_EXTS:
                continue
            try:
                text = fp.read_text(encoding="utf-8")
            except Exception:  # noqa: BLE001 二进制/编码异常跳过
                continue
            for chunk in _split_chunks(text):
                docs.append((fp.name, chunk))
    bm25 = _LocalBM25(docs) if docs else None
    _BM25_CACHE["bm25"] = bm25
    return bm25


# --------------------------------------------------------------------------- #
# 检索（build_retriever 优先，失败降级本地 BM25）
# --------------------------------------------------------------------------- #
def _retrieve(index, query: str, mode: str, k: int) -> tuple[list[str], str, str]:
    """返回 (文件列表, 上下文文本, 后端标识)。"""
    # 主路径：ecom_kb.retriever.build_retriever（向量召回 + deep rerank）
    try:
        from ..retriever import build_retriever

        nodes = build_retriever(index, mode).retrieve(query) or []
        if nodes:
            if mode == "deep":
                try:
                    from ..llm import rerank_documents

                    cfg = RETRIEVE_MODES.get(mode)
                    top_n = max(k, cfg.rerank_top_k if cfg else k)
                    nodes = rerank_documents(query, nodes, top_n) or nodes
                except Exception:  # noqa: BLE001 rerank 失败退回粗排
                    pass
            files = [_node_file(n) for n in nodes]
            context = "\n".join(
                f"[{_node_file(n)}]\n{(getattr(n.node, 'text', '') or '')}" for n in nodes[:k]
            )
            return files, context, "build_retriever"
    except Exception:  # noqa: BLE001 向量服务不可用 → 降级
        pass

    # 兜底：本地 BM25
    bm25 = _get_bm25()
    if bm25 is None:
        return [], "", "unavailable"
    hits = bm25.retrieve(query, k)
    files = [h[0] for h in hits]
    context = "\n".join(f"[{h[0]}]\n{h[1]}" for h in hits)
    return files, context, "local_bm25"


# --------------------------------------------------------------------------- #
# LLM 调用（延迟导入 + 探测 + 容错）
# --------------------------------------------------------------------------- #
_LLM_LOCK = threading.Lock()
_LLM_READY = False
_LLM_INIT_ERROR: str | None = None
_LLM_LAST_ERROR: str | None = None
_WARNED = False

_logger = logging.getLogger("ecom_kb.eval.runner")


def _warn_llm_unavailable(reason: str) -> None:
    """LLM 不可用时打印一次 warning（含异常类型与摘要），避免完全静默。"""
    global _WARNED
    if _WARNED:
        return
    _WARNED = True
    msg = f"LLM-as-judge 不可用，降级为离线口径：{reason}"
    _logger.warning(msg)
    print(f"[Eval][WARN] {msg}", flush=True)


def _ensure_llm() -> bool:
    """确保全局 LLM 已配置（幂等，仅初始化一次）。返回是否可用。

    注意：不要用 ``getattr(Settings, "llm", None)`` 做探测——llama-index-core
    0.12.30 下该 getter 在 LLM 未显式设置时会尝试用 OPENAI_API_KEY 构造默认
    OpenAI 并抛异常（"No API key found for OpenAI"），旧实现把它吞掉导致
    ``_ensure_llm()`` 恒 False。改为：直接调用幂等的 ``setup_llm()``，再用
    ``Settings.llm`` 读取并捕获异常；用 ``_LLM_READY`` + 锁保证只初始化一次。
    """
    global _LLM_READY, _LLM_INIT_ERROR
    if _LLM_READY:
        return True
    with _LLM_LOCK:
        if _LLM_READY:
            return True
        try:
            from llama_index.core import Settings

            from ..llm import setup_llm

            setup_llm()
            _ = Settings.llm  # 触发读取：失败则由下方 except 捕获
            _LLM_READY = True
            _LLM_INIT_ERROR = None
            return True
        except Exception as exc:  # noqa: BLE001 缺依赖 / 配置失败
            _LLM_INIT_ERROR = f"{type(exc).__name__}: {exc}"
            return False


def _llm_complete(prompt: str) -> str:
    from llama_index.core import Settings

    resp = Settings.llm.complete(prompt)
    return str(resp)


def _probe_llm() -> bool:
    """探测外部 LLM 是否真正可用（发一个极短请求）；失败打印一次 warning。"""
    global _LLM_LAST_ERROR
    if not _ensure_llm():
        _LLM_LAST_ERROR = _LLM_INIT_ERROR or "LLM 初始化失败"
        _warn_llm_unavailable(_LLM_LAST_ERROR)
        return False
    try:
        _llm_complete("回复：OK")
        _LLM_LAST_ERROR = None
        return True
    except Exception as exc:  # noqa: BLE001 402/超时/网络异常均视为不可用
        _LLM_LAST_ERROR = f"{type(exc).__name__}: {exc}"
        _warn_llm_unavailable(_LLM_LAST_ERROR)
        return False


_JSON_RE = re.compile(r"\{[^{}]*\}")


def _parse_judge(text: str) -> dict:
    """从模型输出中抽取 JSON 打分（容忍代码块 / 多余文字）。"""
    import json

    text = (text or "").strip()
    candidates = [text] if text.startswith("{") else []
    candidates.extend(_JSON_RE.findall(text))
    for cand in candidates:
        try:
            obj = json.loads(cand)
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(obj, dict):
            continue
        out: dict = {}
        for key in ("correctness", "faithfulness", "relevance"):
            val = obj.get(key)
            if isinstance(val, (int, float)):
                out[key] = round(max(0.0, min(1.0, float(val))), 4)
            elif isinstance(val, str):
                try:
                    out[key] = round(max(0.0, min(1.0, float(val))), 4)
                except ValueError:
                    pass
        if out:
            out["reason"] = str(obj.get("reason", ""))[:200]
            return out
    return {}


def _judge(question: str, expected: str, answer: str, context: str) -> dict:
    prompt = JUDGE_PROMPT.format(
        question=question, expected=expected, context=context[:4000], answer=answer
    )
    return _parse_judge(_llm_complete(prompt))


def _extractive_answer(question: str, context: str, limit: int = 300) -> str:
    """抽取式兜底答案：在最相关的检索块内挑与问题词重叠最高的句子。"""
    if not context:
        return ""
    chunks = re.findall(r"\[([^\]]+)\]\n(.*?)(?=\n\[|$)", context, re.S)
    if not chunks:
        return context.strip()[:limit]
    text = chunks[0][1]  # 最相关的第一个块
    q = set(_tokens(question))
    best, best_score = "", -1
    for sent in re.split(r"(?<=[。！？；])", text):
        score = len(q & set(_tokens(sent)))
        if score > best_score:
            best_score, best = score, sent
    return (best or text).strip()[:limit]


# --------------------------------------------------------------------------- #
# 执行器
# --------------------------------------------------------------------------- #
class EvalRunner:
    """对单个数据集执行检索 + 生成 + 评判，并聚合指标。"""

    def __init__(
        self,
        dataset: EvalDataset,
        index,
        mode: str = "deep",
        k: int = 5,
        workers: int | None = None,
        use_judge: bool | None = None,
        pass_threshold: float = EVAL_PASS_THRESHOLD,
        offline_pass_threshold: float = EVAL_OFFLINE_PASS_THRESHOLD,
    ):
        self.dataset = dataset
        self.index = index
        self.mode = mode
        self.k = k
        self.workers = workers or EVAL_WORKERS
        self.use_judge = EVAL_USE_JUDGE if use_judge is None else use_judge
        self.pass_threshold = pass_threshold
        self.offline_pass_threshold = offline_pass_threshold
        self.llm_available = False
        self.judge_failures = 0
        self.judge_degraded_reason: str | None = None

    # ---- 单用例 ----
    def _run_case(self, case: EvalCase) -> dict:
        t0 = time.time()
        files: list[str] = []
        context = ""
        backend = "unavailable"
        answer = ""
        error = None
        try:
            files, context, backend = _retrieve(self.index, case.question, self.mode, self.k)
        except Exception as exc:  # noqa: BLE001 检索失败仍产出离线指标
            error = f"retrieve: {exc}"

        if self.llm_available and context:
            try:
                answer = _llm_complete(
                    RAG_PROMPT.format(context=context[:4000], question=case.question)
                )
            except Exception as exc:  # noqa: BLE001
                error = (error + "; " if error else "") + f"generate: {exc}"
        if not answer:
            answer = _extractive_answer(case.question, context)

        ret = retrieval_metrics(files, case.expectedDocs, self.k)
        offline = {"bleu": bleu_score(answer, case.expectedAnswer), **rouge_l(answer, case.expectedAnswer)}

        judge: dict = {}
        if self.use_judge and self.llm_available and answer:
            try:
                judge = _judge(case.question, case.expectedAnswer, answer, context)
            except Exception as exc:  # noqa: BLE001
                judge = {"error": str(exc)}
            if not judge:
                self.judge_failures += 1

        return {
            "id": case.id,
            "group": case.group,
            "question": case.question,
            "expectedAnswer": case.expectedAnswer,
            "expectedDocs": case.expectedDocs,
            "retrievedDocs": files[: self.k],
            "retrievalBackend": backend,
            "answer": answer,
            "judge": judge,
            **ret,
            **offline,
            "latencyMs": int((time.time() - t0) * 1000),
            "error": error,
        }

    # ---- 主流程 ----
    def run(self) -> dict:
        t0 = time.time()
        self.llm_available = _probe_llm() if self.use_judge else False
        if self.use_judge and not self.llm_available:
            self.judge_degraded_reason = _LLM_LAST_ERROR or "LLM 不可用"

        results: list[dict] = []
        with ThreadPoolExecutor(max_workers=max(1, self.workers)) as pool:
            futures = {pool.submit(self._run_case, c): c for c in self.dataset.cases}
            for fut in as_completed(futures):
                try:
                    results.append(fut.result())
                except Exception as exc:  # noqa: BLE001 单用例异常不影响整体
                    case = futures[fut]
                    results.append({"id": case.id, "group": case.group, "question": case.question,
                                    "error": str(exc)})
        results.sort(key=lambda r: r.get("id", ""))

        result = self._aggregate(results)
        result["durationSec"] = round(time.time() - t0, 2)
        return result

    def _aggregate(self, results: list[dict]) -> dict:
        def _mean(key: str) -> float:
            vals = [r[key] for r in results if isinstance(r.get(key), (int, float))]
            return round(sum(vals) / len(vals), 4) if vals else 0.0

        def _judge_mean(key: str) -> float:
            vals = [r["judge"][key] for r in results
                    if isinstance(r.get("judge"), dict) and isinstance(r["judge"].get(key), (int, float))]
            return round(sum(vals) / len(vals), 4) if vals else 0.0

        correctness = [r["judge"]["correctness"] for r in results
                       if isinstance(r.get("judge"), dict) and isinstance(r["judge"].get("correctness"), (int, float))]

        # passRate：LLM judge 可用时用 correctness 口径，否则降级用 ROUGE-L 口径
        if correctness:
            pass_metric = "correctness"
            pass_threshold = self.pass_threshold
            pass_rate = round(sum(1 for v in correctness if v >= pass_threshold) / len(correctness), 4)
        else:
            pass_metric = "rougeL_f1"
            pass_threshold = self.offline_pass_threshold
            rouge_vals = [r["rougeL_f1"] for r in results if isinstance(r.get("rougeL_f1"), (int, float))]
            pass_rate = round(sum(1 for v in rouge_vals if v >= pass_threshold) / len(rouge_vals), 4) if rouge_vals else 0.0

        # 分组统计
        groups: dict[str, dict] = {}
        for r in results:
            g = groups.setdefault(r.get("group", "default"),
                                  {"count": 0, "correctness": [], "recall@k": [], "hit@k": []})
            g["count"] += 1
            if isinstance(r.get("judge"), dict) and isinstance(r["judge"].get("correctness"), (int, float)):
                g["correctness"].append(r["judge"]["correctness"])
            for key in ("recall@k", "hit@k"):
                if isinstance(r.get(key), (int, float)):
                    g[key].append(r[key])
        group_stats = {}
        for name, g in groups.items():
            group_stats[name] = {
                "count": g["count"],
                "correctness": round(sum(g["correctness"]) / len(g["correctness"]), 4) if g["correctness"] else None,
                "recall@k": round(sum(g["recall@k"]) / len(g["recall@k"]), 4) if g["recall@k"] else 0.0,
                "hit@k": round(sum(g["hit@k"]) / len(g["hit@k"]), 4) if g["hit@k"] else 0.0,
            }

        # 检索后端分布
        backends: Counter = Counter(r.get("retrievalBackend", "unavailable") for r in results)

        metrics = {
            "correctness": _judge_mean("correctness") if correctness else None,
            "faithfulness": _judge_mean("faithfulness") if correctness else None,
            "relevance": _judge_mean("relevance") if correctness else None,
            "bleu": _mean("bleu"),
            "rougeL_f1": _mean("rougeL_f1"),
            "recall@k": _mean("recall@k"),
            "hit@k": _mean("hit@k"),
            "mrr": _mean("mrr"),
            "precision@k": _mean("precision@k"),
        }

        return {
            "runId": f"eval-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}",
            "datasetId": self.dataset.datasetId,
            "datasetVersion": self.dataset.version,
            "mode": self.mode,
            "k": self.k,
            "workers": self.workers,
            "caseCount": len(results),
            "passRate": pass_rate,
            "passMetric": pass_metric,
            "passThreshold": pass_threshold,
            "judgeEnabled": self.llm_available,
            "judgeRequested": self.use_judge,
            "judgeDegraded": bool(self.use_judge and not self.llm_available),
            "judgeDegradedReason": self.judge_degraded_reason,
            "judgeFailures": self.judge_failures,
            "retrievalBackends": dict(backends),
            "metrics": metrics,
            "groups": group_stats,
            "cases": results,
        }


def run_eval(
    dataset: EvalDataset,
    index,
    mode: str = "deep",
    k: int = 5,
    workers: int | None = None,
    use_judge: bool | None = None,
    pass_threshold: float = EVAL_PASS_THRESHOLD,
    offline_pass_threshold: float = EVAL_OFFLINE_PASS_THRESHOLD,
) -> dict:
    """便捷入口：构造 EvalRunner 并执行。"""
    return EvalRunner(
        dataset, index, mode=mode, k=k, workers=workers, use_judge=use_judge,
        pass_threshold=pass_threshold, offline_pass_threshold=offline_pass_threshold,
    ).run()


__all__ = [
    "EvalRunner",
    "run_eval",
    "retrieval_metrics",
    "bleu_score",
    "rouge_l",
]