"""运维路由：健康检查 / MCP 状态 / 多 Agent 图结构 / 文档入库。"""

from __future__ import annotations

import time

from fastapi import APIRouter, BackgroundTasks, Depends

from ..app_state import state
from ..security import require_internal
from ecom_kb.index import add_new_documents
from ecom_kb.multiagent.core import GRAPH_SCHEMA

from . import trace, usage

router = APIRouter(prefix="/api", tags=["ops"])

# Agent 调用轨迹可视化：挂在 /api 前缀下 → /api/trace/recent、/api/trace/record
router.include_router(trace.router)
# Token 用量汇总 / 上报：挂在 /api 前缀下 → /api/usage/summary、/api/usage/report
router.include_router(usage.router)


async def _run_ingest() -> None:
    """后台增量入库，状态写入 state.ingest_status 供轮询。"""
    with state.ingest_lock:
        if state.ingest_status["running"]:
            return
        state.ingest_status["running"] = True
    try:
        result = add_new_documents(state.index)
        state.ingest_status["last_result"] = result
    except Exception as exc:  # noqa: BLE001
        state.ingest_status["last_result"] = {"error": str(exc)}
    finally:
        state.ingest_status["last_time"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        state.ingest_status["running"] = False


@router.get("/health")
def health() -> dict:
    mcp = state.mcp
    return {
        "status": "ok",
        "mcp": None if mcp is None else mcp.status(),
    }


@router.get("/mcp/status")
def mcp_status() -> dict:
    return {} if state.mcp is None else state.mcp.status()


@router.get("/graph")
def graph_schema() -> dict:
    return GRAPH_SCHEMA


@router.post("/ingest", dependencies=[Depends(require_internal)])
def ingest(background: BackgroundTasks) -> dict:
    background.add_task(_run_ingest)
    return {"ok": True, "message": "入库任务已提交"}


@router.get("/ingest/status")
def ingest_status() -> dict:
    return state.ingest_status
