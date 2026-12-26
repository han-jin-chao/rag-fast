"""MCP Client：连接管理 / 工具缓存 / 健康检查 / 降级 / 指标 / 审计。

职责（可写进方案 / 简历）：
- 按配置建立到 MCP Server 的连接（stdio 子进程或 streamable_http 远程服务）；
- 启动时拉取工具清单并缓存为 LangChain Tool，注入 Agent；
- 每次调用做超时控制，传输层失败时自动降级到本地同规则实现（高可用）；
- 采集调用量 / 错误数 / 降级数 / 耗时，供运维接口与观测使用。

说明：langchain-mcp-adapters 0.3.x 的 `get_tools()` 返回的工具在**每次调用时新建会话**，
因此工具对象与调用所处的事件循环解耦——FastAPI 请求线程与启动线程不同循环也能稳定工作。
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any

from langchain_core.tools import StructuredTool
from langchain_mcp_adapters.client import MultiServerMCPClient

from . import protocol as protocol_rules
from .calc import calc_meter_error as _calc_error
from .config import (
    MCP_ARGS,
    MCP_AUDIT_LOG,
    MCP_AUTH_TOKEN,
    MCP_CALL_TIMEOUT,
    MCP_COMMAND,
    MCP_CONNECT_TIMEOUT,
    MCP_CWD,
    MCP_ENABLED,
    MCP_SERVER_NAME,
    MCP_TRANSPORT,
    MCP_URL,
)

# 本地降级实现：与 MCP Server 工具同名同语义，MCP 不可用时 Agent 能力不中断
_LOCAL_FALLBACK = {
    "check_protocol_frame": lambda a: protocol_rules.check_frame(
        str(a.get("frame") or ""), str(a.get("protocol") or "DL/T 645")
    ),
    "parse_protocol_frame": lambda a: protocol_rules.parse_frame(
        str(a.get("frame") or ""), str(a.get("protocol") or "DL/T 645")
    ),
    "build_protocol_frame": lambda a: protocol_rules.build_frame(
        str(a.get("address") or ""),
        str(a.get("control") or "11"),
        str(a.get("data_hex") or ""),
        str(a.get("protocol") or "DL/T 645"),
    ),
    "calc_meter_error": lambda a: _calc_error(
        a.get("standard_value"), a.get("tested_value"), str(a.get("accuracy_class") or "1.0")
    ),
}


def _audit_client(record: dict) -> None:
    """客户端侧审计（降级 / 连接事件），与 Server 侧共用同一 JSONL。"""
    try:
        path = Path(MCP_AUDIT_LOG)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"side": "client", **record}, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001 审计失败不影响主流程
        pass


def _serialize_server_info(info: dict | None) -> dict:
    """把 MCP InitializeResult 转成可 JSON 序列化的字典（能力声明 / 版本 / 说明）。"""
    out: dict[str, Any] = {}
    for name, result in (info or {}).items():
        try:
            out[name] = result.model_dump(mode="json")
        except Exception:  # noqa: BLE001 非标准实现退化处理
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
        self.metrics: dict[str, Any] = {
            "calls": 0,
            "errors": 0,
            "fallbacks": 0,
            "last_latency_ms": 0,
        }
        # 当前持有的 MCP 连接；必须在重连前关闭、在 close() 中释放，否则 stdio 子进程泄漏
        self._client: Any | None = None

    @property
    def tool_names(self) -> list[str]:
        return [t.name for t in self.tools]

    def connection(self) -> dict:
        """构造 langchain-mcp-adapters 连接配置。"""
        if self.transport == "streamable_http":
            if not MCP_URL:
                raise RuntimeError("MCP_TRANSPORT=streamable_http 时需要配置 MCP_URL")
            config: dict[str, Any] = {"transport": "streamable_http", "url": MCP_URL}
            # HTTP 传输带 Bearer Token：服务端 BearerAuthBackend 校验，缺失/无效直接 401
            if MCP_AUTH_TOKEN:
                config["headers"] = {"Authorization": f"Bearer {MCP_AUTH_TOKEN}"}
            return config
        return {
            "transport": "stdio",
            "command": MCP_COMMAND,
            "args": list(MCP_ARGS),
            "cwd": MCP_CWD,
        }

    @staticmethod
    async def _close_client(client: Any, reason: str) -> None:
        """关闭 MCP client：优先 aclose()，兼容只有 __aexit__ 的旧版本，都没有则跳过。

        关闭异常单独吞掉并记录，不能因为释放失败让健康检查 / 连接失败。
        """
        if client is None:
            return
        try:
            if hasattr(client, "aclose"):
                await client.aclose()
                return
            if hasattr(client, "__aexit__"):
                await client.__aexit__(None, None, None)
                return
            _audit_client(
                {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "event": "close_skipped",
                 "reason": reason}
            )
        except Exception as exc:  # noqa: BLE001 释放失败不影响主流程
            _audit_client(
                {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "event": "close_failed",
                 "reason": reason, "error": f"{type(exc).__name__}: {exc}"}
            )

    async def close(self) -> None:
        """释放当前 MCP 连接（stdio 子进程 / HTTP 会话），并置为未连接。"""
        client, self._client = self._client, None
        await self._close_client(client, "close")
        self.connected = False
        self.tools = []

    async def connect(self) -> list[StructuredTool]:
        """连接 MCP Server，拉取工具清单并包装（带降级）。失败返回空列表（调用方回退本地工具）。"""
        if not self.enabled:
            self.last_error = "MCP_ENABLED=false"
            return []
        try:
            # 重连前先释放旧连接，避免旧 stdio 子进程残留
            previous, self._client = self._client, None
            await self._close_client(previous, "reconnect")
            client = MultiServerMCPClient({MCP_SERVER_NAME: self.connection()})
            self._client = client
            raw_tools, info = await asyncio.gather(
                asyncio.wait_for(client.get_tools(), timeout=MCP_CONNECT_TIMEOUT),
                asyncio.wait_for(client.get_server_info(), timeout=MCP_CONNECT_TIMEOUT),
            )
        except Exception as exc:  # noqa: BLE001 连接失败降级，不阻断服务启动
            failed, self._client = self._client, None
            await self._close_client(failed, "connect_failed")
            self.connected = False
            self.tools = []
            self.last_error = f"{type(exc).__name__}: {exc}"
            _audit_client(
                {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "event": "connect_failed",
                 "error": self.last_error}
            )
            return []

        self.tools = [self._wrap(t) for t in raw_tools]
        self.server_info = _serialize_server_info(info)
        self.connected = True
        self.last_error = None
        self.loaded_at = time.strftime("%Y-%m-%dT%H:%M:%S")
        _audit_client(
            {"ts": self.loaded_at, "event": "connect_ok", "tools": self.tool_names}
        )
        return self.tools

    async def health(self) -> dict:
        """健康检查：重新握手一次，返回连通性、工具清单与 Server 能力声明。探测 client 用完即关。"""
        if not self.enabled:
            return {"enabled": False, "connected": False, "tools": [], "server": {}}
        client = None
        try:
            client = MultiServerMCPClient({MCP_SERVER_NAME: self.connection()})
            tools, info = await asyncio.gather(
                asyncio.wait_for(client.get_tools(), timeout=MCP_CONNECT_TIMEOUT),
                asyncio.wait_for(client.get_server_info(), timeout=MCP_CONNECT_TIMEOUT),
            )
            return {
                "enabled": True,
                "connected": True,
                "tools": [t.name for t in tools],
                "server": _serialize_server_info(info),
            }
        except Exception as exc:  # noqa: BLE001 健康检查只报告，不抛
            return {
                "enabled": True,
                "connected": False,
                "tools": [],
                "server": {},
                "error": f"{type(exc).__name__}: {exc}",
            }
        finally:
            # 每次探测新建的 client 必须关闭，否则每调一次 health 就多起一个 stdio 子进程
            await self._close_client(client, "health")

    def _wrap(self, tool: StructuredTool) -> StructuredTool:
        """包装 MCP 工具：超时控制 + 传输失败降级到本地实现 + 指标采集。"""
        fallback = _LOCAL_FALLBACK.get(tool.name)
        if fallback is None:
            return tool
        coroutine = tool.coroutine
        metrics = self.metrics

        async def safe(*args, **kwargs):
            payload = args[0] if args and isinstance(args[0], dict) else dict(kwargs)
            t0 = time.perf_counter()
            metrics["calls"] += 1
            try:
                result = await asyncio.wait_for(
                    coroutine(*args, **kwargs), timeout=MCP_CALL_TIMEOUT
                )
                metrics["last_latency_ms"] = int((time.perf_counter() - t0) * 1000)
                return result
            except Exception as exc:  # noqa: BLE001 传输/超时/协议异常 → 本地降级
                metrics["errors"] += 1
                metrics["fallbacks"] += 1
                _audit_client(
                    {
                        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                        "event": "fallback",
                        "tool": tool.name,
                        "error": f"{type(exc).__name__}: {exc}",
                        "arguments": payload,
                    }
                )
                # 降级返回需与 MCP 一致：(content, artifact) 二元组，否则 ToolNode 报格式错误
                text = fallback(payload)
                return text, {"content": text}

        def sync_safe(*args, **kwargs):
            # ToolNode 同步路径（FastAPI 线程池）没有事件循环，新建一个执行异步调用
            return asyncio.run(safe(*args, **kwargs))

        return StructuredTool(
            name=tool.name,
            description=tool.description,
            args_schema=tool.args_schema,
            func=sync_safe,
            coroutine=safe,
            response_format="content_and_artifact",
            handle_tool_error=True,
        )

    def status(self) -> dict:
        """当前连接与指标快照（供运维接口）。"""
        return {
            "enabled": self.enabled,
            "transport": self.transport,
            "connected": self.connected,
            "server": MCP_SERVER_NAME,
            "tools": self.tool_names,
            "loadedAt": self.loaded_at,
            "lastError": self.last_error,
            "metrics": self.metrics,
            "serverInfo": self.server_info,
        }
