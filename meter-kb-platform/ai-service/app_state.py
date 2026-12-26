"""全局运行时状态：索引 / 双模式 agent / 记忆 / 入库任务状态。

lifespan 启动时初始化一次，路由层只读用，避免每次请求重建重量级对象。
fast / deep 两个 agent 共享同一个 SqliteSaver，切换模式时对话记忆不丢。
"""

import threading
from contextlib import ExitStack
from pathlib import Path

from meter_kb import build_agent, create_or_load_index, setup_embed, setup_llm
from meter_kb.multiagent import build_research_worker
from meter_kb.memory import MemoryStore
from meter_kb.memory.runtime import open_checkpointer_and_memory
from meter_kb.mcp_client import MCPManager
from meter_kb.token_meter import configure as token_configure, drain as token_drain


class AppState:
    """进程级单例：重量级资源（索引、checkpointer、agent）只建一次。"""

    def __init__(self):
        self.index = None
        self.agents: dict = {}
        # MCP：独立工具服务连接管理器 + 已加载的远程工具（未接入时为空列表）
        self.mcp: MCPManager | None = None
        self.mcp_tools: list = []
        # 技能绑定 Agent 缓存：key=(mode, skill_id, checksum)，技能变更自动重建
        self._skill_agents: dict[tuple[str, str, str], object] = {}
        self._skill_agents_guard = threading.Lock()
        self.memory: MemoryStore | None = None
        self.checkpointer = None
        # 跨会话画像 / 长期事实存储（按 user_id 维度；初始化失败为 None，问答自动跳过注入）
        self.profile_store = None
        self._exit_stack = ExitStack()
        # 入库任务状态：BackgroundTasks 异步执行，/ingest/status 轮询读这里
        self.ingest_lock = threading.Lock()
        self.ingest_status = {"running": False, "last_result": None, "last_time": None}
        # 会话级锁：同一会话同时只允许一个提问，防止工作记忆交叉写入
        self._thread_locks: dict[str, threading.Lock] = {}
        self._thread_locks_guard = threading.Lock()
        # 后台摘要压缩跟踪：thread_id → 完成事件，避免与下一轮问答竞争 checkpointer
        self._compaction_events: dict[str, threading.Event] = {}
        self._compaction_guard = threading.Lock()
        # 后台画像抽取跟踪：thread_id → 完成事件，避免与下一轮问答竞争
        self._profile_events: dict[str, threading.Event] = {}

    async def startup(self, project_root: Path) -> None:
        # Token 计量：建库 + 起后台落库线程（失败不影响主流程）
        try:
            token_configure()
        except Exception as exc:
            print(f"  [Token] 计量初始化失败：{exc}", flush=True)
        setup_llm()
        setup_embed()
        self.index = create_or_load_index()
        # 根据 MEMORY_BACKEND 选择 SQLite（默认）或 SQL Server 记忆后端
        self.checkpointer, self.memory = self._exit_stack.enter_context(
            open_checkpointer_and_memory()
        )
        # 跨会话画像 / 事实存储：失败只记日志，问答侧自动跳过注入（不影响主流程）
        try:
            from meter_kb.memory.runtime import open_profile_store

            self.profile_store = open_profile_store()
            print(
                f"  [记忆] 跨会话画像已启用：{type(self.profile_store).__name__}",
                flush=True,
            )
        except Exception as exc:
            self.profile_store = None
            print(f"  [记忆] 跨会话画像未启用（{exc}），问答跳过注入", flush=True)
        # 接入 MCP：拉取远程规则工具；失败则 mcp_tools 为空，Agent 回退本地实现
        self.mcp = MCPManager()
        self.mcp_tools = await self.mcp.connect()
        if self.mcp_tools:
            print(f"  [MCP] 已连接，远程工具：{self.mcp.tool_names}", flush=True)
        else:
            print(f"  [MCP] 未接入（{self.mcp.last_error}），规则工具走本地实现", flush=True)
        self.agents = {
            mode: build_agent(
                self.index,
                mode=mode,
                checkpointer=self.checkpointer,
                mcp_tools=self.mcp_tools,
            )
            for mode in ("fast", "deep")
        }
        # research 节点的「真 agent」worker：注入后该节点可自主多轮检索；
        # 构造失败（缺 langchain / 工具集为空）返回 None，自动回退固定检索。
        self.research_worker = build_research_worker(self.index)

    async def reload_mcp(self) -> dict:
        """重连 MCP 并按新工具集重建 Agent（运维热更新用）。"""
        old = self.mcp
        self.mcp = MCPManager()
        self.mcp_tools = await self.mcp.connect()
        self.agents = {
            mode: build_agent(
                self.index,
                mode=mode,
                checkpointer=self.checkpointer,
                mcp_tools=self.mcp_tools,
            )
            for mode in ("fast", "deep")
        }
        self._skill_agents.clear()
        if old is not self.mcp:
            # 关闭旧连接，避免每次热更新泄漏一个 stdio 子进程
            await old.close()
        return self.mcp.status()

    async def shutdown(self) -> None:
        try:
            token_drain()
        except Exception as exc:
            print(f"  [Token] 落库收尾失败：{exc}", flush=True)
        try:
            await self.mcp.close()
        except Exception as exc:
            print(f"  [MCP] 连接关闭失败：{exc}", flush=True)
        self._exit_stack.close()

    def skill_agent(self, mode: str, skill):
        """获取强制加载指定技能的 Agent（按技能版本/校验码缓存，工具已按白名单隔离）。"""
        key = (mode, skill.id, skill.checksum)
        with self._skill_agents_guard:
            agent = self._skill_agents.get(key)
            if agent is None:
                agent = build_agent(
                    self.index,
                    mode=mode,
                    checkpointer=self.checkpointer,
                    skill=skill,
                    mcp_tools=self.mcp_tools,
                )
                self._skill_agents[key] = agent
            return agent

    def thread_lock(self, thread_id: str) -> threading.Lock:
        with self._thread_locks_guard:
            if thread_id not in self._thread_locks:
                self._thread_locks[thread_id] = threading.Lock()
            return self._thread_locks[thread_id]

    def drop_thread_lock(self, thread_id: str) -> None:
        """会话删除时顺手清掉锁对象，避免长期运行累积。"""
        with self._thread_locks_guard:
            self._thread_locks.pop(thread_id, None)

    def wait_compaction(self, thread_id: str, timeout: float = 20.0) -> None:
        """等待该会话上一轮的后台摘要压缩完成，保证本轮读取到一致的对话状态。"""
        with self._compaction_guard:
            event = self._compaction_events.get(thread_id)
        if event is not None:
            event.wait(timeout)

    def schedule_compaction(self, thread_id: str) -> None:
        """在后台线程执行记忆摘要压缩，不阻塞 SSE 的 done 事件。"""
        with self._compaction_guard:
            if thread_id in self._compaction_events:
                return  # 该会话已有压缩在跑，跳过避免重复
            event = threading.Event()
            self._compaction_events[thread_id] = event

        def _run() -> None:
            try:
                self.memory.compact_if_needed(
                    self.agents["deep"],
                    {"configurable": {"thread_id": thread_id}},
                    thread_id,
                )
            except Exception as exc:
                print(f"  [记忆整理失败] {exc}", flush=True)
            finally:
                with self._compaction_guard:
                    self._compaction_events.pop(thread_id, None)
                event.set()

        threading.Thread(target=_run, daemon=True, name=f"compact-{thread_id}").start()

    def schedule_profile(self, thread_id: str, user_id: str) -> None:
        """后台抽取跨会话画像 / 长期事实，不阻塞 SSE 的 done 事件。

        触发条件：画像开关打开 + 存储就绪 + user_id 可用 + 归档轮数达阈值。
        任何异常只打日志，绝不影响已完成的回答。
        """
        store = self.profile_store
        if store is None:
            return
        try:
            from meter_kb.config import MEMORY_ENHANCE

            if not MEMORY_ENHANCE.get("profile_enabled", False):
                return
            min_turns = int(MEMORY_ENHANCE.get("profile_extract_min_turns", 4))
        except Exception:
            return
        if not user_id or user_id == "anonymous":
            return
        with self._compaction_guard:
            if thread_id in self._profile_events:
                return  # 该会话已有抽取在跑，跳过
            event = threading.Event()
            self._profile_events[thread_id] = event

        def _run() -> None:
            try:
                rows = self.memory.list_archive(thread_id) if self.memory else []
                # 一轮 = user + assistant 两条；未达阈值先攒着，省 LLM 调用
                if len(rows) < max(2, min_turns * 2):
                    return
                text = "\n".join(
                    f"{r.get('role', '')}: {r.get('content', '')}"
                    for r in rows[-12:]
                    if isinstance(r, dict) and str(r.get("content") or "").strip()
                )
                from meter_kb.memory.profile_extract import extract_profile_items

                items = extract_profile_items(text)
                for kind, content in items:
                    store.add(user_id, kind, content)
                if items:
                    print(f"  [画像] {user_id} 新增 {len(items)} 条", flush=True)
            except Exception as exc:
                print(f"  [画像抽取失败，不影响回答] {exc}", flush=True)
            finally:
                with self._compaction_guard:
                    self._profile_events.pop(thread_id, None)
                event.set()

        threading.Thread(target=_run, daemon=True, name=f"profile-{thread_id}").start()


state = AppState()
