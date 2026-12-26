"""MCP 工具直连调用路由（项目B）。

供 Java 后端 /api/mcp/call 转发：按「工具名 + 参数」直接调用 MCP Server 上的
无状态查询 / 规则工具，返回结构化结果。

调用优先级（简单可靠）：
  1. 已连接的 MCP 远程工具（``state.mcp.tools``，langchain-mcp-adapters 封装，
     其内部已带本地降级）；
  2. 未连接 / 远程调用失败时，退回 ``ecom_kb.tools.LOCAL_FALLBACK`` 的本地
     同语义实现（与 MCP Server 工具完全同源，见 ecom_kb/tools.py）。

响应约定（HTTP 恒 200，由调用方按 ok 字段判定）：
  · 成功：``{"ok": true, "result": "<文本>", "tool": name}``
  · 工具不存在：``{"ok": false, "error": "工具不存在: <name>", "tool": name}``
  · 调用异常：``{"ok": false, "error": "<脱敏错误>", "tool": name}``

鉴权：与 /api/mcp/status 一致——依赖全局 InternalAuthMiddleware，本路由
**不**加入白名单，因此非白名单请求仍需携带 X-Internal-Token / Bearer。
"""

from __future__ import annotations

import json

from fastapi import APIRouter
from pydantic import BaseModel, Field

from ..app_state import state

router = APIRouter(prefix="/api/mcp", tags=["mcp"])

# 本地兜底工具清单（与 ecom_kb/mcp_server.py 暴露的工具一致）
LOCAL_TOOL_NAMES: tuple[str, ...] = (
    "query_product",
    "search_material",
    "list_sales_logs",
    "get_sales_log",
    "sync_product_spec",
    "list_tools",
)


class McpCallIn(BaseModel):
    name: str = Field(description="工具名，如 query_product")
    args: dict = Field(default_factory=dict, description="工具参数（键值对）")


def _sanitize(exc: Exception) -> str:
    """脱敏并截断异常信息，避免把内部细节 / 密钥透传给调用方。"""
    return f"{type(exc).__name__}: {str(exc)[:300]}"


def _normalize(result) -> str:
    """统一工具返回：content_and_artifact 元组 / content 列表 / artifact 字典 → 文本。"""
    if isinstance(result, tuple):
        result = result[0]
    if isinstance(result, dict):
        content = result.get("content")
        if isinstance(content, str):
            return content
        return json.dumps(result, ensure_ascii=False)
    if isinstance(result, list):
        parts = [
            c.get("text", "")
            for c in result
            if isinstance(c, dict) and c.get("type") == "text"
        ]
        if parts:
            return "".join(parts)
    return result if isinstance(result, str) else str(result)


def _local_list_tools() -> str:
    """本地版 list_tools（MCP 未连接时的治理巡检兜底）。"""
    from ecom_kb.config import MCP_PROTOCOL_VERSION, MCP_SERVER_NAME

    return json.dumps(
        {
            "server": MCP_SERVER_NAME,
            "protocolVersion": MCP_PROTOCOL_VERSION,
            "tools": list(LOCAL_TOOL_NAMES),
        },
        ensure_ascii=False,
    )


def _invoke_local(name: str, args: dict) -> str:
    """本地直连：调用与 MCP Server 同源的领域函数。工具不存在抛 KeyError。"""
    from ecom_kb.tools import LOCAL_FALLBACK

    if name == "list_tools":
        return _local_list_tools()
    fn = LOCAL_FALLBACK.get(name)
    if fn is None:
        raise KeyError(name)
    return fn(args)


def _find_remote_tool(name: str):
    """在已连接的 MCP 远程工具中按名查找；未连接返回 None。"""
    mcp = state.mcp
    if mcp is None or not mcp.connected:
        return None
    for tool in mcp.tools:
        if tool.name == name:
            return tool
    return None


@router.post("/call")
async def mcp_call(req: McpCallIn) -> dict:
    """按名调用 MCP 工具：``{"name", "args"}`` → ``{"ok", "result", "tool"}``。"""
    name = (req.name or "").strip()
    args = req.args or {}

    remote = _find_remote_tool(name)
    remote_error: Exception | None = None
    if remote is not None:
        try:
            result = await remote.ainvoke(args)
            return {"ok": True, "result": _normalize(result), "tool": name}
        except Exception as exc:  # noqa: BLE001 远程失败 → 本地同语义兜底
            remote_error = exc

    try:
        return {"ok": True, "result": _invoke_local(name, args), "tool": name}
    except KeyError:
        # 远程工具存在但本地无对应实现：回报远程错误；否则才是真的「工具不存在」
        if remote_error is not None:
            return {"ok": False, "error": _sanitize(remote_error), "tool": name}
        return {"ok": False, "error": f"工具不存在: {name}", "tool": name}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": _sanitize(exc), "tool": name}


__all__ = ["router", "mcp_call", "LOCAL_TOOL_NAMES"]
