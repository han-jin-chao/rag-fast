"""MCP Client：连接管理 / 工具缓存 / 健康检查 / 降级 / 指标 / 审计。

对齐 meter_kb.mcp_client：
- 按配置建立到 MCP Server 的连接（stdio 子进程或 streamable_http）；
- 启动时拉取工具清单并缓存为 LangChain Tool，注入 Agent；
- 传输层失败自动降级到本地同规则实现（高可用）；
- 采集调用量 / 错误数 / 降级数 / 耗时。

说明：langchain-mcp-adapters 的工具在每次调用时新建会话，与调用所处事件循环解耦，
因此 FastAPI 请求线程与启动线程不同循环也能稳定工作。
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

from langchain_core.tools import StructuredTool
from langchain_mcp_adapters.client import MultiServerMCPClient

from .config import (
    MCP_ARGS,
    MCP_AUDIT_LOG,
    MCP_CALL_TIMEOUT,
    MCP_COMMAND,
    MCP_CONNECT_TIMEOUT,
    MCP_CWD,
    MCP_ENABLED,
    MCP_SERVER_NAME,
    MCP_TRANSPORT,
    MCP_URL,
)
from .tools import LOCAL_FALLBACK


def _audit_client(record: dict) -> None:
    try:
        path = Path(MCP_AUDIT_LOG)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"side": "client", **record}, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001
        pass


def _serialize_server_info(info: dict | None) -> dict:
    out: dict = {}
    for name, result in (info or {}).items():
        try:
            out[name] = result.model_dump(mode="json")
        except Exception:  # noqa: BLE001
            out[name] = {"instructions": getattr(result, "instructions", None)}
    return out


class MCPManager:
    """MCP 连接与工具管理器（AI 服务内单例）。"""

    def __init__(self) -> None:
        self.enabled = MCP_ENABLED
        self.transport = MCP_TRANSPORT
        self.tools: list[StructuredTool] = []
        self.connected = False
        self.last_error: str | None = None
        self.server_info: dict = {}
        self.loaded_at: str | None = None
        self.metrics: dict = {"calls": 0, "errors": 0, "fallbacks": 0, "last_latency_ms": 0}

    @property
    def tool_names(self) -> list[str]:
        return [t.name for t in self.tools]

    def connection(self) -> dict:
        if self.transport == "streamable_http":
            if not MCP_URL:
                raise RuntimeError("MCP_TRANSPORT=streamable_http 时需要配置 MCP_URL")
            return {"transport": "streamable_http", "url": MCP_URL}
        return {
            "transport": "stdio",
            "command": MCP_COMMAND,
            "args": list(MCP_ARGS),
            "cwd": MCP_CWD,
        }

    async def connect(self) -> list[StructuredTool]:
        """连接 MCP Server 并包装工具（带降级）。失败返回空列表。"""
        if not self.enabled:
            self.last_error = "MCP_ENABLED=false"
            return []
        try:
            client = MultiServerMCPClient({MCP_SERVER_NAME: self.connection()})
            raw_tools = await asyncio.wait_for(
                client.get_tools(), timeout=MCP_CONNECT_TIMEOUT
            )
            # 旧版 adapters 没有 get_server_info，缺失时降级为空信息而不影响工具装载
            info: dict | None = None
            getter = getattr(client, "get_server_info", None)
            if callable(getter):
                try:
                    info = await asyncio.wait_for(getter(), timeout=MCP_CONNECT_TIMEOUT)
                except Exception:  # noqa: BLE001
                    info = None
        except Exception as exc:  # noqa: BLE001
            self.connected = False
            self.tools = []
            self.last_error = f"{type(exc).__name__}: {exc}"
            _audit_client({
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "event": "connect_failed", "error": self.last_error,
            })
            return []

        self.tools = [self._wrap(t) for t in raw_tools]
        self.server_info = _serialize_server_info(info)
        self.connected = True
        self.last_error = None
        self.loaded_at = time.strftime("%Y-%m-%dT%H:%M:%S")
        _audit_client({"ts": self.loaded_at, "event": "connect_ok", "tools": self.tool_names})
        return self.tools

    async def health(self) -> dict:
        if not self.enabled:
            return {"enabled": False, "connected": False, "tools": [], "server": {}}
        try:
            client = MultiServerMCPClient({MCP_SERVER_NAME: self.connection()})
            tools, info = await asyncio.gather(
                asyncio.wait_for(client.get_tools(), timeout=MCP_CONNECT_TIMEOUT),
                asyncio.wait_for(client.get_server_info(), timeout=MCP_CONNECT_TIMEOUT),
            )
            return {
                "enabled": True, "connected": True,
                "tools": [t.name for t in tools],
                "server": _serialize_server_info(info),
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "enabled": True, "connected": False, "tools": [], "server": {},
                "error": f"{type(exc).__name__}: {exc}",
            }

    def _wrap(self, tool: StructuredTool) -> StructuredTool:
        fallback = LOCAL_FALLBACK.get(tool.name)
        if fallback is None:
            return tool
        metrics = self.metrics

        def _extract_text(result) -> str:
            # langchain-mcp-adapters 的 ainvoke 返回 content 列表
            if isinstance(result, list):
                parts = [c.get("text", "") for c in result if isinstance(c, dict) and c.get("type") == "text"]
                return "".join(parts) if parts else str(result)
            if isinstance(result, tuple):
                return str(result[0])
            return str(result)

        async def safe(*args, **kwargs):
            payload = args[0] if args and isinstance(args[0], dict) else dict(kwargs)
            t0 = time.perf_counter()
            metrics["calls"] += 1
            try:
                result = await asyncio.wait_for(tool.ainvoke(payload), timeout=MCP_CALL_TIMEOUT)
                metrics["last_latency_ms"] = int((time.perf_counter() - t0) * 1000)
                text = _extract_text(result)
                return text, {"content": text, "artifact": text}
            except Exception as exc:  # noqa: BLE001
                metrics["errors"] += 1
                metrics["fallbacks"] += 1
                _audit_client({
                    "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                    "event": "fallback", "tool": tool.name,
                    "error": f"{type(exc).__name__}: {exc}",
                    "arguments": payload,
                })
                text = fallback(payload)
                return text, {"content": text, "artifact": text}

        def sync_safe(*args, **kwargs):
            return asyncio.run(safe(*args, **kwargs))

        return StructuredTool(
            name=tool.name,
            description=tool.description,
            args_schema=tool.args_schema,
            func=sync_safe,
            coroutine=safe,
            response_format="content_and_artifact",
            handle_tool_error=False,
        )

    def status(self) -> dict:
        return {
            "enabled": self.enabled,
            "transport": self.transport,
            "connected": self.connected,
            "server": MCP_SERVER_NAME,
            "tools": self.tool_names,
            "toolDetails": [
                {"name": t.name, "description": getattr(t, "description", "") or ""}
                for t in self.tools
            ],
            "loadedAt": self.loaded_at,
            "lastError": self.last_error,
            "metrics": self.metrics,
            "serverInfo": self.server_info,
        }
