"""MCP 运维接口：连接状态 / 实时健康检查 / 重连热更新 / 调用审计。"""

import json
from pathlib import Path

from fastapi import APIRouter, Query

from app_state import state
from meter_kb.config import MCP_AUDIT_LOG

router = APIRouter()


@router.get("/mcp/status")
def mcp_status():
    """当前 MCP 连接与指标快照（不发起真实握手，读取内存状态）。"""
    mcp = state.mcp
    return {"ok": True, "data": None if mcp is None else mcp.status()}


@router.get("/mcp/health")
async def mcp_health():
    """实时健康检查：重新与 MCP Server 握手并拉取工具清单。"""
    mcp = state.mcp
    if mcp is None:
        return {"ok": False, "data": {"enabled": False, "connected": False}}
    return {"ok": True, "data": await mcp.health()}


@router.post("/mcp/reload")
async def mcp_reload():
    """重连 MCP 并按最新工具集重建 Agent（技能 Agent 缓存一并清空）。"""
    return {"ok": True, "data": await state.reload_mcp()}


@router.get("/mcp/audit")
def mcp_audit(limit: int = Query(50, ge=1, le=500)):
    """读取 MCP 调用审计（Server 侧调用记录 + Client 侧降级记录，append-only）。"""
    path = Path(MCP_AUDIT_LOG)
    if not path.exists():
        return {"ok": True, "data": [], "total": 0}
    lines = path.read_text(encoding="utf-8").splitlines()
    records = []
    for line in lines[-limit:]:
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return {"ok": True, "data": records, "total": len(lines)}
