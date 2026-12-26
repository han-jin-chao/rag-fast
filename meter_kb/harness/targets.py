"""内置被测目标：retrieval（检索）与 rag（检索 + 生成）。

设计要点：
  · 检索优先走 meter_kb.retriever.build_retriever；任何异常（index 为空、
    缺 llama_index、外部 Embedding 402 等）自动降级到本地 BM25 关键词召回。
  · 本地 BM25 优先复用 meter_kb.ragas_eval.runner._local_bm25_search；
    该模块因重依赖无法导入时，使用本模块的纯标准库等价实现（直接读 data/docs）。
  · RAG 目标在检索结果上：有可用 LLM 则生成，否则用抽取式回答（_extractive_answer）。
  · 输出 TargetOutput.extra 带 {"k", "degraded", ...}，供指标与报告追溯是否降级。
"""

from __future__ import annotations

import math
import os
import re
import threading
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .registry import registry
from .types import HarnessSample, TargetOutput

# 仓库根：meter_kb/harness/targets.py -> parents[2]
_REPO_ROOT = Path(__file__).resolve().parents[2]

_RAG_SYSTEM_PROMPT = (
    "你是电表领域的智能助手。只能依据【参考资料】回答问题，不得编造资料之外的内容；"
    "若资料不足以回答，请明确说明。回答用中文，结论明确，"
    "并在末尾用 [来源:文件名] 标注依据。"
)


# --------------------------------------------------------------------------- #
# 纯标准库本地 BM25（兜底实现，语义与 meter_kb.ragas_eval.runner 保持一致）
# --------------------------------------------------------------------------- #
_LOCAL_DOCS: list[tuple[str, str]] | None = None
_LOCAL_DOCS_LOCK = threading.Lock()
_RUNNER_IMPL: tuple[Callable | None, Callable | None] | None = None


def _resolve_docs_dir() -> Path | None:
    """解析文档目录：兼容仓库根、cwd、容器 /app 与 /app/ai-service 多种布局。"""
    raw = Path("data/docs")
    try:
        from .. import config as _config

        configured = getattr(_config, "DOCS_DIR", None)
        if configured:
            raw = Path(configured)
    except Exception:  # noqa: BLE001,S110 config 不可用时按默认目录
        pass

    candidates: list[Path] = []
    env_docs = os.environ.get("APP_DOCS_DIR")
    if env_docs:
        candidates.append(Path(env_docs))
    candidates.append(raw)
    if not raw.is_absolute():
        candidates.append(_REPO_ROOT / raw)
        candidates.append(Path("/app") / raw)
        candidates.append(Path("/app/ai-service") / raw)
    candidates.append(_REPO_ROOT / "data/docs")
    for c in candidates:
        try:
            if c.exists() and c.is_dir():
                return c
        except OSError:
            continue
    return None


def _load_local_docs() -> list[tuple[str, str]]:
    """懒加载 data/docs 下的纯文本文档（file_name, text），进程内缓存。"""
    global _LOCAL_DOCS
    if _LOCAL_DOCS is not None:
        return _LOCAL_DOCS
    with _LOCAL_DOCS_LOCK:
        if _LOCAL_DOCS is not None:
            return _LOCAL_DOCS
        docs: list[tuple[str, str]] = []
        docs_dir = _resolve_docs_dir()
        if docs_dir is not None:
            for p in sorted(docs_dir.iterdir()):
                if p.is_file() and p.suffix.lower() in (".md", ".markdown", ".txt"):
                    try:
                        docs.append((p.name, p.read_text(encoding="utf-8", errors="ignore")))
                    except OSError:
                        continue
        _LOCAL_DOCS = docs
        return docs


def _bm25_tokens(text: str) -> list[str]:
    """中文按字、英文数字按词切分，统一小写。"""
    out: list[str] = []
    for chunk in re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]", (text or "").lower()):
        if re.fullmatch(r"[a-z0-9]+", chunk):
            out.append(chunk)
        else:
            out.extend(list(chunk))
    return out


def _fallback_bm25_search(question: str, k: int) -> list[dict]:
    """纯 Python BM25 检索，返回 [{"file_name", "text", "score"}] 按分数降序。"""
    docs = _load_local_docs()
    if not docs or k <= 0:
        return []
    q_tokens = _bm25_tokens(question)
    if not q_tokens:
        return []
    q_set = set(q_tokens)
    n_docs = len(docs)
    tokenized = [(name, _bm25_tokens(text), text) for name, text in docs]
    avgdl = sum(len(t) for _, t, _ in tokenized) / n_docs or 1.0
    k1, b = 1.5, 0.75
    scored: list[dict] = []
    for name, tokens, text in tokenized:
        dl = len(tokens) or 1
        tf = Counter(tokens)
        score = 0.0
        for term in q_set:
            f = tf.get(term, 0)
            if not f:
                continue
            df = sum(1 for _, t, _ in tokenized if term in t)
            idf = math.log(1 + (n_docs - df + 0.5) / (df + 0.5))
            score += idf * (f * (k1 + 1)) / (f + k1 * (1 - b + b * dl / avgdl))
        if score > 0:
            scored.append({"file_name": name, "text": text, "score": round(score, 4)})
    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:k]


def _fallback_extractive_answer(question: str, hits: list[dict]) -> str:
    """抽取式兜底回答：从最相关文档中取与问题词重叠最高的句子，并标注来源。"""
    if not hits:
        return "知识库暂无相关依据。"
    q_set = set(_bm25_tokens(question))
    best_sent, best_overlap = "", 0
    for hit in hits[:3]:
        for sent in re.split(r"[。！？\n]", hit.get("text", "")):
            s = sent.strip()
            if len(s) < 6:
                continue
            overlap = len(q_set & set(_bm25_tokens(s)))
            if overlap > best_overlap:
                best_overlap, best_sent = overlap, s
    if not best_sent:
        best_sent = (hits[0].get("text") or "")[:120]
    return f"{best_sent}。[来源:{hits[0].get('file_name', '未知')}]"


def _runner_impl() -> tuple[Callable | None, Callable | None]:
    """尝试复用 meter_kb.ragas_eval.runner 的离线兜底；不可导入时返回 (None, None)。"""
    global _RUNNER_IMPL
    if _RUNNER_IMPL is not None:
        return _RUNNER_IMPL
    search_fn = extract_fn = None
    try:
        from ..ragas_eval import runner as _runner  # 重依赖缺失时会抛异常

        cand_search = getattr(_runner, "_local_bm25_search", None)
        cand_extract = getattr(_runner, "_extractive_answer", None)
        if callable(cand_search):
            search_fn = cand_search
        if callable(cand_extract):
            extract_fn = cand_extract
    except Exception:  # noqa: BLE001,S110 缺 llama_index 等依赖时走内置纯标准库实现
        pass
    _RUNNER_IMPL = (search_fn, extract_fn)
    return _RUNNER_IMPL


def _local_search(question: str, k: int) -> list[dict]:
    search_fn, _ = _runner_impl()
    fn = search_fn or _fallback_bm25_search
    return fn(question, k) or []


def _extractive(question: str, hits: list[dict]) -> str:
    _, extract_fn = _runner_impl()
    fn = extract_fn or _fallback_extractive_answer
    return fn(question, hits)


# --------------------------------------------------------------------------- #
# 目标实现
# --------------------------------------------------------------------------- #
def _node_text(node: Any) -> str:
    inner = getattr(node, "node", node)
    return getattr(inner, "text", "") or ""


def _node_file(node: Any) -> str:
    inner = getattr(node, "node", node)
    meta = getattr(inner, "metadata", {}) or {}
    return str(meta.get("file_name", "未知"))


def _node_score(node: Any) -> float:
    try:
        return float(getattr(node, "score", 0.0) or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _rank_files_from_hits(hits: list[dict]) -> list[dict]:
    """文件级排序：同文件取最高分，按分数降序。"""
    best: dict[str, float] = {}
    for h in hits:
        fn = str(h.get("file_name") or h.get("fileName") or "未知")
        sc = float(h.get("score") or 0.0)
        if fn not in best or sc > best[fn]:
            best[fn] = sc
    ordered = sorted(best.items(), key=lambda kv: kv[1], reverse=True)
    return [{"fileName": fn, "score": round(sc, 4)} for fn, sc in ordered]


class RetrievalTarget:
    """检索目标：优先 build_retriever，失败自动降级本地 BM25。"""

    name = "retrieval"

    def __init__(self, index: Any = None, mode: str = "fast", k: int = 5) -> None:
        self.index = index
        self.mode = mode or "fast"
        self.k = max(1, int(k or 5))

    # -- 主路径：build_retriever ------------------------------------------ #
    def _primary(self, question: str) -> tuple[list[dict], list[str], list[dict]]:
        from .. import evaluation as _ev
        from ..config import RETRIEVE_MODES
        from ..retriever import build_retriever, rerank_documents

        cfg = RETRIEVE_MODES.get(self.mode) or RETRIEVE_MODES.get("fast")
        retriever = build_retriever(self.index, self.mode)
        nodes = retriever.retrieve(question) or []
        use_rerank = bool(getattr(cfg, "use_rerank", False))
        if use_rerank and nodes:
            nodes = rerank_documents(question, nodes, getattr(cfg, "rerank_top_k", self.k))
        # 候选池与上下文块数解耦：池子决定召回质量，context_k 决定 token 成本
        keep = getattr(cfg, "context_k", 0) or getattr(cfg, "retrieve_top_k", self.k)
        ctx_nodes = nodes[:keep] if keep else nodes
        ranked = _ev.rank_files(nodes)
        contexts = [_node_text(n) for n in ctx_nodes]
        hits = [
            {"file_name": _node_file(n), "text": _node_text(n), "score": _node_score(n)}
            for n in ctx_nodes
        ]
        return ranked, contexts, hits

    # -- 兜底路径：本地 BM25 ---------------------------------------------- #
    def _fallback(self, question: str) -> tuple[list[dict], list[str], list[dict]]:
        raw = _local_search(question, self.k)
        hits: list[dict] = []
        for h in raw:
            if not isinstance(h, dict):
                continue
            hits.append(
                {
                    "file_name": str(h.get("file_name") or h.get("fileName") or "未知"),
                    "text": str(h.get("text") or ""),
                    "score": float(h.get("score") or 0.0),
                }
            )
        ranked = _rank_files_from_hits(hits)
        contexts = [h["text"] for h in hits[: self.k]]
        return ranked, contexts, hits

    def _retrieve(
        self, question: str
    ) -> tuple[list[dict], list[str], list[dict], bool, str | None, str | None]:
        """返回 (ranked_docs, contexts, hits, degraded, degrade_reason, error)。"""
        try:
            ranked, contexts, hits = self._primary(question)
            return ranked, contexts, hits, False, None, None
        except Exception as exc:  # noqa: BLE001 任何异常（含 402 / 缺依赖）都降级
            reason = f"{type(exc).__name__}: {exc}"
        try:
            ranked, contexts, hits = self._fallback(question)
            return ranked, contexts, hits, True, reason, None
        except Exception as exc2:  # noqa: BLE001 兜底也失败才标记错误
            return [], [], [], True, reason, f"检索失败：{reason}；本地兜底失败：{exc2}"

    def run(self, sample: HarnessSample) -> TargetOutput:
        started = time.perf_counter()
        question = (sample.question or "").strip()
        ranked, contexts, hits, degraded, reason, error = self._retrieve(question)
        latency_ms = (time.perf_counter() - started) * 1000
        extra: dict[str, Any] = {
            "k": self.k,
            "degraded": degraded,
            "mode": self.mode,
            "hit_count": len(hits),
        }
        if reason:
            extra["degrade_reason"] = reason
        return TargetOutput(
            ranked_docs=ranked,
            contexts=contexts,
            latency_ms=round(latency_ms, 2),
            error=error,
            extra=extra,
        )


class RAGTarget(RetrievalTarget):
    """RAG 目标：检索上下文 +（LLM 生成 | 抽取式回答）。"""

    name = "rag"

    def __init__(self, index: Any = None, mode: str = "fast", k: int = 5) -> None:
        super().__init__(index=index, mode=mode, k=k)
        self._llm: Any = None
        self._llm_checked = False
        self._llm_lock = threading.Lock()

    def _get_llm(self) -> Any:
        """惰性构建 LLM；不可用（缺依赖 / 未配置 / 禁用）时返回 None。"""
        if self._llm_checked:
            return self._llm
        with self._llm_lock:
            if self._llm_checked:
                return self._llm
            self._llm_checked = True
            if os.environ.get("HARNESS_DISABLE_LLM", "").strip() not in ("", "0", "false", "False"):
                self._llm = None
                return None
            try:
                from ..llm import make_chat_llm

                self._llm = make_chat_llm(streaming=False)
            except Exception:  # noqa: BLE001 缺依赖 / 配置缺失时用抽取式兜底
                self._llm = None
            return self._llm

    def _generate(self, question: str, hits: list[dict]) -> str | None:
        """用 LLM 基于上下文生成回答；任何异常返回 None（由调用方抽取式兜底）。"""
        llm = self._get_llm()
        if llm is None:
            return None
        context = "\n\n----\n\n".join(
            f"[来源:{h.get('file_name', '未知')}]\n{h.get('text', '')}" for h in hits
        )
        try:
            msg = llm.invoke(
                [
                    ("system", _RAG_SYSTEM_PROMPT),
                    ("user", f"【参考资料】\n{context}\n\n【问题】\n{question}"),
                ]
            )
            text = getattr(msg, "content", "") or ""
            return text.strip() or None
        except Exception:  # noqa: BLE001 生成失败（如 402）降级抽取式
            return None

    def run(self, sample: HarnessSample) -> TargetOutput:
        started = time.perf_counter()
        question = (sample.question or "").strip()
        ranked, contexts, hits, degraded, reason, error = self._retrieve(question)
        if error:
            latency_ms = (time.perf_counter() - started) * 1000
            return TargetOutput(
                ranked_docs=ranked,
                contexts=contexts,
                latency_ms=round(latency_ms, 2),
                error=error,
                extra={"k": self.k, "degraded": degraded, "mode": self.mode, "llm": False},
            )

        answer = self._generate(question, hits)
        llm_used = answer is not None
        if answer is None:
            try:
                answer = _extractive(question, hits)
            except Exception as exc:  # noqa: BLE001 抽取式兜底异常
                answer = ""
                error = f"抽取式回答失败：{type(exc).__name__}: {exc}"

        latency_ms = (time.perf_counter() - started) * 1000
        extra: dict[str, Any] = {
            "k": self.k,
            "degraded": degraded,
            "mode": self.mode,
            "llm": llm_used,
            "extractive": not llm_used,
            "hit_count": len(hits),
        }
        if reason:
            extra["degrade_reason"] = reason
        return TargetOutput(
            answer=answer or "",
            contexts=contexts,
            ranked_docs=ranked,
            latency_ms=round(latency_ms, 2),
            error=error,
            extra=extra,
        )


def register_builtin_targets() -> list[str]:
    """注册内置目标：retrieval / rag。"""
    registry.register_target(
        "retrieval",
        RetrievalTarget,
        "检索目标：build_retriever 优先，失败自动降级本地 BM25",
    )
    registry.register_target(
        "rag",
        RAGTarget,
        "RAG 目标：检索 + LLM 生成，LLM 不可用时抽取式回答",
    )
    return ["retrieval", "rag"]


# 模块导入时自动注册
register_builtin_targets()
