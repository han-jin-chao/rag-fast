"""全局运行时状态（项目B）：索引 / 单 Agent / 多 Agent 图 / MCP。

lifespan 启动时初始化一次，路由层只读用，避免每次请求重建重量级对象。
"""

from __future__ import annotations

import threading
from contextlib import ExitStack
from pathlib import Path

from ecom_kb import build_agent, build_multiagent, create_or_load_index, setup_embed, setup_llm
from ecom_kb.config import MCP_PROTOCOL_VERSION, MCP_SERVER_NAME, MCP_TRANSPORT, MCP_URL
from ecom_kb.memory import MemoryStore
from ecom_kb.memory.runtime import open_checkpointer_and_memory
from ecom_kb.mcp_client import MCPManager
from ecom_kb.registry import registry


class AppState:
    """进程级单例：重量级资源只建一次。"""

    def __init__(self):
        self.index = None
        self.agent = None
        self.graph = None
        self.mcp: MCPManager | None = None
        self.mcp_tools: list = []
        self.memory: MemoryStore | None = None
        self.checkpointer = None
        self._exit_stack = ExitStack()
        # 入库任务状态：BackgroundTasks 异步执行，/ingest/status 轮询读这里
        self.ingest_lock = threading.Lock()
        self.ingest_status = {"running": False, "last_result": None, "last_time": None}

    async def startup(self, project_root: Path) -> None:
        setup_llm()
        setup_embed()
        # 领域数据落库：建表 + 空库播种 + 载入内存缓存（失败走内存兜底）
        try:
            from ecom_kb.products import init_db

            catalog = init_db()
            print(f"  [Catalog] 领域数据落库：{catalog.get('counts')}", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"  [Catalog] 领域数据落库失败（走内存兜底）：{exc}", flush=True)
        self.index = create_or_load_index()
        self.checkpointer, self.memory = self._exit_stack.enter_context(
            open_checkpointer_and_memory()
        )
        # 接入 MCP：失败则 mcp_tools 为空，Agent 回退本地工具
        self.mcp = MCPManager()
        self.mcp_tools = await self.mcp.connect()
        if self.mcp_tools:
            print(f"  [MCP] 已连接，远程工具：{self.mcp.tool_names}", flush=True)
        else:
            print(f"  [MCP] 未接入（{self.mcp.last_error}），走本地工具", flush=True)
        self._register_mcp_governance()
        self.agent = build_agent(
            self.index, mode="fast", checkpointer=self.checkpointer, mcp_tools=self.mcp_tools
        )
        self.graph = build_multiagent(self.index, mode="fast")

    def _register_mcp_governance(self) -> None:
        """把本次连接的 MCP Server 登记进治理注册表，供集群/注册中心查询。"""
        try:
            registry.register_mcp({
                "serverName": MCP_SERVER_NAME,
                "displayName": "工业品电商工具服务",
                "transport": MCP_TRANSPORT,
                "endpoint": MCP_URL or "stdio://ecom-mcp-server:8766",
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "authType": "bearer" if MCP_URL else "none",
                "tools": list(self.mcp.tool_names) if self.mcp else [],
                "enabled": True,
            })
            print("  [Registry] MCP 服务已登记", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"  [Registry] MCP 登记失败：{exc}", flush=True)

    def shutdown(self) -> None:
        self._exit_stack.close()


state = AppState()
