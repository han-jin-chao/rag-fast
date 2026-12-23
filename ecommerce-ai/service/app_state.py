"""全局运行时状态（项目B）：索引 / 单 Agent / 多 Agent 图 / MCP。

lifespan 启动时初始化一次，路由层只读用，避免每次请求重建重量级对象。
"""

from __future__ import annotations

import threading
from contextlib import ExitStack
from pathlib import Path

from ecom_kb import build_agent, build_multiagent, create_or_load_index, setup_embed, setup_llm
from ecom_kb.memory import MemoryStore
from ecom_kb.memory.runtime import open_checkpointer_and_memory
from ecom_kb.mcp_client import MCPManager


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
        self.agent = build_agent(
            self.index, mode="fast", checkpointer=self.checkpointer, mcp_tools=self.mcp_tools
        )
        self.graph = build_multiagent(self.index, mode="fast")

    def shutdown(self) -> None:
        self._exit_stack.close()


state = AppState()
