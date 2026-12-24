"""结构化检索来源路由：返回带 file/chunk_id/score/snippet 的来源列表。

供前端「来源卡片」渲染，与知识库检索（/ai/search）解耦：
只做检索、不做生成（answer 留空），便于前端单独消费结构化来源。
"""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from meter_kb.config import RETRIEVE_MODES
from meter_kb.retriever import build_retriever, rerank_documents, structured_sources

from app_state import state

router = APIRouter(prefix="/search", tags=["结构化检索"])


class StructuredSearchRequest(BaseModel):
    question: str = Field(min_length=1)
    mode: str = Field(default="fast", pattern="^(fast|deep)$")
    k: int = Field(default=5, ge=1, le=20)


@router.post("/structured", summary="结构化检索：返回带来源元数据的命中片段")
def search_structured(req: StructuredSearchRequest):
    """检索并返回结构化来源（不做生成）。

    fast：粗召回不精排；deep：粗召回 + rerank 精排。
    返回 {question, mode, answer, sources}，answer 留空，来源供前端卡片渲染。
    """
    cfg = RETRIEVE_MODES[req.mode]
    retriever = build_retriever(state.index, req.mode)
    nodes = retriever.retrieve(req.question)
    if cfg.use_rerank and nodes:
        nodes = rerank_documents(req.question, nodes, cfg.rerank_top_k)

    sources = structured_sources(nodes, top_k=req.k)
    return {
        "question": req.question,
        "mode": req.mode,
        "answer": "",
        "sources": sources,
    }