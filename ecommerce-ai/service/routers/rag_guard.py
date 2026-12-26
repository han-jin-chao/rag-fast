"""RAG 深化能力接口层（项目B 工业品 AI 销售）。

对外提供：
  POST /rag-guard/intent          意图识别（classify_intent）
  POST /rag-guard/terms           领域术语抽取（extract_terms）
  POST /rag-guard/terms/confirm   术语人工确认落审计（apply_human_decision）
  POST /rag-guard/verify          答案支撑校验（verify_answer）
  POST /rag-guard/guard           答案防幻觉拦截（guard_answer）
  POST /rag-guard/corpus-review   文档入库前内容审核（review_document）

设计约束：
  · 只做参数校验 + 转发，业务逻辑全部在 ecom_kb/rag_guard/；
  · 必填字段为空（strip 后为空串）返回 400，不做静默兜底；
  · 不打印 / 不回显任何密钥。
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ecom_kb.rag_guard.hallucination import guard_answer, verify_answer
from ecom_kb.rag_guard.intent import classify_intent
from ecom_kb.rag_guard.review import review_document
from ecom_kb.rag_guard.terminology import (
    apply_human_decision,
    extract_terms,
    needs_human_review,
)

router = APIRouter(prefix="/rag-guard", tags=["rag-guard"])


# --------------------------------------------------------------------------- #
# 请求模型
# --------------------------------------------------------------------------- #
class IntentRequest(BaseModel):
    """意图识别请求。"""

    question: str = Field(..., description="用户问题，不能为空")


class TermsRequest(BaseModel):
    """术语抽取请求。"""

    text: str = Field(..., description="待抽取术语的文本，不能为空")


class TermConfirmRequest(BaseModel):
    """术语人工确认请求。"""

    term: str = Field(..., description="待确认的术语")
    decision: str = Field(..., description="confirm / correct / delete")
    reviewer: str = Field(default="", description="确认人")


class VerifyRequest(BaseModel):
    """答案支撑校验请求。"""

    answer: str = Field(..., description="待校验的答案，不能为空")
    contexts: list[str] = Field(default_factory=list, description="召回上下文正文列表")
    question: str = Field(default="", description="原始问题（可选，用于降级话术）")


class GuardRequest(BaseModel):
    """答案防幻觉拦截请求。"""

    answer: str = Field(..., description="待校验的答案，不能为空")
    nodes: list[dict] = Field(default_factory=list, description="召回节点列表")
    question: str = Field(default="", description="原始问题（可选）")


class CorpusReviewRequest(BaseModel):
    """文档内容审核请求。"""

    text: str = Field(..., description="文档正文，不能为空")
    filename: str = Field(default="", description="文件名（可选，仅用于回显）")


def _require(value: str, field: str) -> str:
    """必填校验：strip 后为空抛 400。"""
    stripped = (value or "").strip()
    if not stripped:
        raise HTTPException(status_code=400, detail=f"{field} 不能为空")
    return stripped


# --------------------------------------------------------------------------- #
# 端点
# --------------------------------------------------------------------------- #
@router.post("/intent")
def intent_endpoint(req: IntentRequest) -> dict:
    """意图识别：返回 {intent, name, confidence, signals, source}。"""
    question = _require(req.question, "question")
    return {"ok": True, **classify_intent(question)}


@router.post("/terms")
def terms_endpoint(req: TermsRequest) -> dict:
    """领域术语抽取：返回 {count, terms, needsReview}。"""
    text = _require(req.text, "text")
    terms = extract_terms(text)
    return {
        "ok": True,
        "count": len(terms),
        "terms": terms,
        "needsReview": any(needs_human_review(t) for t in terms),
    }


@router.post("/terms/confirm")
def terms_confirm_endpoint(req: TermConfirmRequest) -> dict:
    """术语人工确认：落审计 data/rag_guard/term_reviews.jsonl。"""
    term = _require(req.term, "term")
    decision = _require(req.decision, "decision")
    return {"ok": True, **apply_human_decision(term, decision, req.reviewer)}


@router.post("/verify")
def verify_endpoint(req: VerifyRequest) -> dict:
    """答案支撑校验：返回 {supported, unsupported_sentences, citation_accuracy, ...}。"""
    answer = _require(req.answer, "answer")
    return {"ok": True, **verify_answer(answer, req.contexts, req.question)}


@router.post("/guard")
def guard_endpoint(req: GuardRequest) -> dict:
    """答案防幻觉拦截：不通过时 blocked=True 并返回降级话术。"""
    answer = _require(req.answer, "answer")
    return {"ok": True, **guard_answer(answer, req.nodes, req.question)}


@router.post("/corpus-review")
def corpus_review_endpoint(req: CorpusReviewRequest) -> dict:
    """文档入库前内容审核：返回 {status, score, issues, stats}。"""
    text = _require(req.text, "text")
    return {"ok": True, **review_document(text, req.filename)}


__all__ = [
    "router",
    "IntentRequest",
    "TermsRequest",
    "TermConfirmRequest",
    "VerifyRequest",
    "GuardRequest",
    "CorpusReviewRequest",
]