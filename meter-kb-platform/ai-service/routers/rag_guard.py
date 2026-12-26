"""RAG 深化能力接口：意图识别 / 术语识别+人工确认 / 防幻觉校验 / 内容审核 / 结构化解析。

能力实现全部在 meter_kb.rag_guard（纯标准库）与 meter_kb.readers（表格/图片解析）。
本路由只做 HTTP 编排：
  · 轻量读接口（intent / terms / verify）直接放行；
  · 写 / 重接口（terms/confirm、parse、corpus-review）用 Depends(require_internal) 鉴权。
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from meter_kb.config import DOCS_DIR
from meter_kb.rag_guard.hallucination import guard_answer, verify_answer
from meter_kb.rag_guard.intent import (
    classify_intent,
    detect_intent_mismatch,
    rewrite_query,
)
from meter_kb.rag_guard.review import build_quality_report, review_corpus
from meter_kb.rag_guard.terminology import (
    apply_human_decision,
    build_review_prompt,
    extract_terms,
    needs_human_review,
)

from security import require_internal

router = APIRouter(prefix="/rag-guard", tags=["RAG 深化"])


class IntentReq(BaseModel):
    question: str = Field(default="", description="用户问题")


class TermsReq(BaseModel):
    text: str = Field(default="", description="待识别术语的文本")


class TermsConfirmReq(BaseModel):
    terms: list[dict] = Field(default_factory=list, description="待确认术语列表")
    decisions: dict = Field(default_factory=dict, description="人工确认结果")


class VerifyReq(BaseModel):
    answer: str = Field(default="", description="待校验的回答")
    contexts: list = Field(default_factory=list, description="检索到的上下文")
    question: str = Field(default="", description="用户问题")


class ParseReq(BaseModel):
    file: str = Field(default="", description="文件路径（相对 DOCS_DIR 或绝对路径）")


def _resolve_file(file: str, docs_dir: str | Path | None = None) -> Path:
    """把入参解析为实际路径：绝对或相对 docs_dir（缺省 DOCS_DIR）。

    归一化后必须位于根目录内，否则视为路径穿越并抛 ValueError。
    """
    root = Path(docs_dir or DOCS_DIR).resolve()
    target = Path(file)
    if not target.is_absolute():
        target = root / target
    resolved = target.resolve()
    if not resolved.is_relative_to(root):
        raise ValueError("文件路径必须在知识库目录内")
    return resolved


@router.post("/intent")
def rag_intent(req: IntentReq) -> dict:
    """意图分类 + 改写后 query（规则优先，LLM 兜底）。"""
    result = classify_intent(req.question)
    intent = result["intent"]
    return {
        "intent": intent,
        "confidence": result["confidence"],
        "signals": result["signals"],
        "source": result.get("source", "rule"),
        "rewritten_query": rewrite_query(req.question, intent),
    }


@router.post("/terms")
def rag_terms(req: TermsReq) -> dict:
    """术语识别 + 是否需人工确认 + 确认清单。"""
    terms = extract_terms(req.text)
    review = needs_human_review(terms)
    return {
        "terms": terms,
        "needs_review": review,
        "review_prompt": build_review_prompt(terms) if review else "",
    }


@router.post("/terms/confirm", dependencies=[Depends(require_internal)])
def rag_terms_confirm(req: TermsConfirmReq) -> dict:
    """合并人工确认结果（确认 / 纠正 / 删除），并落盘审计日志。"""
    merged = apply_human_decision(req.terms, req.decisions)
    return {"terms": merged}


@router.post("/verify")
def rag_verify(req: VerifyReq) -> dict:
    """防幻觉多重校验：引用 / 句子支撑 / 数字 / 拒答 四层。"""
    return verify_answer(req.answer, req.contexts, req.question)


@router.post("/guard")
def rag_guard_answer(req: VerifyReq) -> dict:
    """校验并给出降级答案（不通过时 blocked=True）。"""
    return guard_answer(req.answer, req.contexts, req.question)


@router.get("/corpus-review", dependencies=[Depends(require_internal)])
def rag_corpus_review(docs_dir: str = "") -> dict:
    """知识库质量审核：结构化汇总 + Markdown 报告。"""
    # 只允许审核知识库目录内的路径，避免用 docs_dir 列出任意磁盘目录
    target = _resolve_file(docs_dir) if docs_dir else Path(DOCS_DIR)
    return {
        "summary": review_corpus(target),
        "report": build_quality_report(target),
    }


@router.post("/parse", dependencies=[Depends(require_internal)])
def rag_parse(req: ParseReq) -> dict:
    """结构化解析：文本 + 表格 + 图片 + 元信息。"""
    from meter_kb.readers.doc import parse_with_layout

    path = _resolve_file(req.file)
    if not path.exists():
        return {"error": f"文件不存在：{req.file}", "path": str(path)}
    return parse_with_layout(str(path))


# ============================ 上下文压缩 / 查询改写 / 意图体系 V2 ============================
# 只做 HTTP 编排，能力实现全部在 meter_kb 对应模块（纯标准库）。
# 约束：新导入一律放函数内 try/except，模块缺失时返回 503，绝不因缺依赖抛 500。


def _unavailable(exc: Exception):
    """能力模块不可用时的降级响应（503），避免把导入异常暴露成 500。"""
    from fastapi.responses import JSONResponse

    return JSONResponse(
        status_code=503,
        content={"degraded": True, "error": f"能力模块不可用：{exc}"},
    )


class CompressReq(BaseModel):
    text: str = Field(default="", description="待压缩的原始工具输出")
    tool: str = Field(default="", description="工具名（用于缓存命名）")
    kind: str | None = Field(default=None, description="html/md/text；缺省自动识别")
    budget: int | None = Field(default=None, description="字符预算；缺省用单工具预算")
    allowCache: bool = Field(default=True, description="允许落盘缓存")
    allowSubagent: bool = Field(default=True, description="允许子 Agent 建议")


class CompressContextReq(BaseModel):
    retrieval: str = Field(default="", description="检索片段")
    tool: str = Field(default="", description="工具输出")
    history: str = Field(default="", description="历史对话")
    totalBudget: int | None = Field(default=None, description="总字符预算；缺省用 CTX_BUDGET_TOTAL")


class RewriteReq(BaseModel):
    question: str = Field(default="", description="待改写的问题")
    paths: list[str] | None = Field(default=None, description="改写路径子集（缺省用默认路径）")


class RewriteRetrieveReq(BaseModel):
    question: str = Field(default="", description="待改写并多路检索的问题")
    k: int = Field(default=5, description="每路检索深度")
    topN: int = Field(default=5, description="融合后返回条数")
    paths: list[str] | None = Field(default=None, description="改写路径子集（缺省用默认路径）")


@router.post("/compress", dependencies=[Depends(require_internal)])
def rag_compress(req: CompressReq) -> dict:
    """工具输出分层压缩（L0→L4）：返回层级 / 原始与压缩后字符数 / 压缩比 / 缓存 ID 等。"""
    try:
        from meter_kb.context_compressor import compress_tool_output
    except Exception as exc:  # noqa: BLE001 模块缺失降级 503
        return _unavailable(exc)
    result = compress_tool_output(
        req.text,
        tool=req.tool,
        kind=req.kind,
        budget=req.budget,
        allow_cache=req.allowCache,
        allow_subagent=req.allowSubagent,
    )
    return result.to_dict()


@router.post("/compress-context", dependencies=[Depends(require_internal)])
def rag_compress_context(req: CompressContextReq) -> dict:
    """按 retrieval / tool / history 三部分分别压缩整段上下文，给出预算与是否达标。"""
    try:
        from meter_kb.context_compressor import compress_context
    except Exception as exc:  # noqa: BLE001 模块缺失降级 503
        return _unavailable(exc)
    return compress_context(
        {"retrieval": req.retrieval, "tool": req.tool, "history": req.history},
        total_budget=req.totalBudget,
    )


@router.post("/rewrite")
def rag_rewrite(req: RewriteReq) -> dict:
    """查询改写：把口语化 / 多实体问题改写成多路 query 变体。"""
    try:
        from meter_kb.query_rewrite import rewrite
    except Exception as exc:  # noqa: BLE001 模块缺失降级 503
        return _unavailable(exc)
    return rewrite(req.question, paths=req.paths)


@router.post("/rewrite-retrieve", dependencies=[Depends(require_internal)])
def rag_rewrite_retrieve(req: RewriteRetrieveReq) -> dict:
    """多路改写检索 + RRF 融合；索引未就绪或检索异常时降级（degraded=True），不抛 500。"""
    try:
        from meter_kb.query_rewrite import retrieve_multi
    except Exception as exc:  # noqa: BLE001 模块缺失降级 503
        return _unavailable(exc)

    try:
        from app_state import state

        if state.index is None:
            return {"degraded": True, "reason": "索引未就绪（state.index 为 None）"}
        return retrieve_multi(
            state.index,
            req.question,
            k=req.k,
            paths=req.paths,
            top_n=req.topN,
        )
    except Exception as exc:  # noqa: BLE001 索引/检索/导入异常都降级，不 500
        return {"degraded": True, "reason": f"多路检索失败：{exc}"}


@router.get("/intent-taxonomy")
def rag_intent_taxonomy() -> dict:
    """意图体系 V2 契约：类别定义 / Markdown 分类表 / key 列表 / 互斥性自检结果。"""
    try:
        from meter_kb.rag_guard.intent_taxonomy import (
            INTENT_KEYS,
            INTENT_SPECS,
            taxonomy_table,
            validate_taxonomy,
        )
    except Exception as exc:  # noqa: BLE001 模块缺失降级 503
        return _unavailable(exc)
    return {
        "specs": INTENT_SPECS,
        "table": taxonomy_table(),
        "keys": INTENT_KEYS,
        "validation": validate_taxonomy(),
    }


@router.post("/intent-v2")
def rag_intent_v2(req: IntentReq) -> dict:
    """意图体系 V2 分类：classify() 结果 + explain() 人读解释。"""
    try:
        from meter_kb.rag_guard.intent_taxonomy import classify, explain
    except Exception as exc:  # noqa: BLE001 模块缺失降级 503
        return _unavailable(exc)
    return {
        "classification": classify(req.question),
        "explain": explain(req.question),
    }
