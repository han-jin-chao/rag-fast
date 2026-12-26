"""内置评测目标（项目B harness）：retrieval / rag / agent 三个目标。

设计要点：
  · 目标只负责产出 ``EvalResult``（含 pred），指标由 runner 统一计算；
  · 检索优先用调用方注入的 ``ctx["retriever"]``（便于测试与复用线上检索），
    未注入时降级为纯标准库本地召回（读 data/docs，无需向量服务）；
  · 生成优先用 ``ctx["generator"]``，未注入时用抽取式兜底答案；
  · 全程不抛异常：任何失败都写进 EvalResult.error。
"""

from __future__ import annotations

import math
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .types import EvalCase, EvalResult

# ecommerce-ai/ecom_kb/harness/targets.py -> parents[2] = ecommerce-ai
_REPO_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_K = 5
_DOC_EXTS = (".md", ".markdown", ".txt")
_TOKEN_RE = re.compile(r"[a-z0-9]+|[\u4e00-\u9fff]")
_SENTENCE_SPLIT_RE = re.compile(r"[。！？\n]")

_DOC_CACHE: dict[str, list[tuple[str, str]]] = {}


# --------------------------------------------------------------------------- #
# 本地召回兜底（纯标准库，无需向量服务）
# --------------------------------------------------------------------------- #
def docs_dir() -> Path:
    """文档目录：环境变量 DOCS_DIR 优先，否则 ecommerce-ai/data/docs。"""
    raw = os.environ.get("DOCS_DIR") or "data/docs"
    path = Path(raw)
    return path if path.is_absolute() else _REPO_ROOT / path


def _tokens(text: str) -> list[str]:
    return _TOKEN_RE.findall((text or "").lower())


def _load_docs() -> list[tuple[str, str]]:
    """懒加载文档目录下的纯文本文件（文件名, 正文），进程内缓存。"""
    base = docs_dir()
    key = str(base)
    if key in _DOC_CACHE:
        return _DOC_CACHE[key]
    docs: list[tuple[str, str]] = []
    try:
        if base.is_dir():
            for path in sorted(base.iterdir()):
                if path.is_file() and path.suffix.lower() in _DOC_EXTS:
                    try:
                        docs.append((path.name, path.read_text(encoding="utf-8", errors="ignore")))
                    except OSError:
                        continue
    except OSError:
        docs = []
    _DOC_CACHE[key] = docs
    return docs


def local_search(question: str, k: int) -> list[dict[str, Any]]:
    """按词重叠打分本地召回，返回 ``[{"file_name", "text", "score"}]`` 降序。"""
    docs = _load_docs()
    size = int(k or 0)
    if not docs or size <= 0:
        return []
    query_tokens = set(_tokens(question))
    if not query_tokens:
        return []
    scored: list[dict[str, Any]] = []
    for name, text in docs:
        tokens = _tokens(text)
        if not tokens:
            continue
        overlap = len(query_tokens & set(tokens))
        if overlap <= 0:
            continue
        score = overlap / math.sqrt(len(tokens))
        scored.append({"file_name": name, "text": text, "score": round(score, 4)})
    scored.sort(key=lambda item: item["score"], reverse=True)
    return scored[:size]


def _normalize_hit(hit: Any) -> dict[str, Any]:
    """把 retriever 返回项规整为 {file_name, text, score}。"""
    if isinstance(hit, dict):
        name = (
            hit.get("file_name")
            or hit.get("fileName")
            or hit.get("doc_id")
            or hit.get("id")
            or ""
        )
        text = str(hit.get("text") or hit.get("content") or "")
        try:
            score = float(hit.get("score") or 0.0)
        except (TypeError, ValueError):
            score = 0.0
        return {"file_name": str(name), "text": text, "score": score}
    return {"file_name": str(hit), "text": "", "score": 0.0}


def search(ctx: dict[str, Any] | None, question: str, k: int) -> list[dict[str, Any]]:
    """检索入口：优先 ctx['retriever']，否则本地召回。"""
    retriever = (ctx or {}).get("retriever")
    if callable(retriever):
        raw = retriever(question, k) or []
        return [_normalize_hit(item) for item in raw]
    return local_search(question, k)


def _extractive_answer(question: str, hits: list[dict[str, Any]]) -> str:
    """抽取式兜底答案：取与问题词重叠最高的句子并标注来源。"""
    if not hits:
        return "知识库暂无相关依据。"
    query_tokens = set(_tokens(question))
    best_sentence, best_overlap = "", -1
    for hit in hits[:3]:
        for sentence in _SENTENCE_SPLIT_RE.split(str(hit.get("text") or "")):
            text = sentence.strip()
            if len(text) < 6:
                continue
            overlap = len(query_tokens & set(_tokens(text)))
            if overlap > best_overlap:
                best_overlap, best_sentence = overlap, text
    if not best_sentence:
        best_sentence = str(hits[0].get("text") or "")[:120]
    return f"{best_sentence}。[来源:{hits[0].get('file_name', '未知')}]"


# --------------------------------------------------------------------------- #
# 目标实现
# --------------------------------------------------------------------------- #
def _run_retrieval(case: EvalCase, ctx: dict[str, Any] | None) -> EvalResult:
    started = time.perf_counter()
    k = int((ctx or {}).get("k") or DEFAULT_K)
    hits = search(ctx, case.question, k)
    latency = round((time.perf_counter() - started) * 1000, 2)
    return EvalResult(
        case_id=case.id,
        group=case.group,
        question=case.question,
        latency_ms=latency,
        pred={
            "docs": [str(h.get("file_name") or "") for h in hits],
            "contexts": [str(h.get("text") or "") for h in hits if h.get("text")],
            "hits": hits,
            "latency_ms": latency,
        },
    )


def _run_rag(case: EvalCase, ctx: dict[str, Any] | None) -> EvalResult:
    started = time.perf_counter()
    result = _run_retrieval(case, ctx)
    hits = list(result.pred.get("hits") or [])
    generator = (ctx or {}).get("generator")
    if callable(generator):
        try:
            answer = str(generator(case.question, result.pred.get("contexts") or []) or "")
        except Exception as exc:  # noqa: BLE001 生成失败降级抽取式
            answer = _extractive_answer(case.question, hits)
            result.error = f"生成失败已降级：{type(exc).__name__}: {exc}"
    else:
        answer = _extractive_answer(case.question, hits)
    latency = round((time.perf_counter() - started) * 1000, 2)
    result.latency_ms = latency
    result.pred["answer"] = answer
    result.pred["latency_ms"] = latency
    return result


def _run_agent(case: EvalCase, ctx: dict[str, Any] | None) -> EvalResult:
    started = time.perf_counter()
    result = _run_rag(case, ctx)
    tools = [str(t) for t in ((ctx or {}).get("tools") or ["search_docs"])]
    docs = result.pred.get("docs") or []
    result.pred["tool_calls"] = [
        {
            "tool": tools[0],
            "args": {"query": case.question},
            "ok": bool(docs),
            "hits": len(docs),
        }
    ]
    latency = round((time.perf_counter() - started) * 1000, 2)
    result.latency_ms = latency
    result.pred["latency_ms"] = latency
    return result


@dataclass
class Target:
    """评测目标：名称 + 说明 + 单样本执行函数。"""

    name: str
    description: str
    run_case: Callable[[EvalCase, dict[str, Any] | None], EvalResult]

    def to_dict(self) -> dict[str, str]:
        return {"name": self.name, "description": self.description}


TARGETS: dict[str, Target] = {}


def register_target(name: str, description: str = ""):
    """注册目标（装饰器）。"""

    def _decorator(func: Callable[[EvalCase, dict[str, Any] | None], EvalResult]):
        TARGETS[str(name)] = Target(str(name), description or "", func)
        return func

    return _decorator


def get_target(name: str) -> Target:
    """取目标；未注册抛 KeyError 并列出可用目标。"""
    target = TARGETS.get(str(name))
    if target is None:
        raise KeyError(
            f"未注册的目标：{name}；可用目标：{', '.join(sorted(TARGETS)) or '无'}"
        )
    return target


def list_targets() -> list[dict[str, str]]:
    """列出全部目标（按注册顺序）。"""
    return [target.to_dict() for target in TARGETS.values()]


@register_target("retrieval", "检索目标：只评测召回质量（优先 ctx['retriever']，否则本地召回）")
def retrieval_target(case: EvalCase, ctx: dict[str, Any] | None) -> EvalResult:
    return _run_retrieval(case, ctx)


@register_target("rag", "RAG 目标：检索 + 生成（优先 ctx['generator']，否则抽取式回答）")
def rag_target(case: EvalCase, ctx: dict[str, Any] | None) -> EvalResult:
    return _run_rag(case, ctx)


@register_target("agent", "Agent 目标：检索 + 生成 + 工具调用轨迹")
def agent_target(case: EvalCase, ctx: dict[str, Any] | None) -> EvalResult:
    return _run_agent(case, ctx)
