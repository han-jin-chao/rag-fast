"""Agent 组装核心：单 Agent（ReAct）与多 Agent 图（LangGraph 编排）。

对齐 meter_kb.agent 的组装职责：
  · build_agent        构建带工具的单 Agent（知识库检索 + 本地/MCP 工具），支持记忆 checkpointer；
  · build_multiagent   构建 Supervisor + 四业务 Agent + 评审的多 Agent 图。

工具优先级：MCP 远程工具 > 本地降级工具；检索类工具始终本地（索引闭包不进 MCP 进程）。
"""

from __future__ import annotations

from typing import Any

from langgraph.prebuilt import create_react_agent

from .config import AGENT_RECURSION_LIMIT, MAX_TOOL_CALLS, SYSTEM_PROMPT
from .llm import make_chat_llm
from .multiagent.core import build_graph
from .tools import build_local_tools


def _kb_tools(index) -> list:
    """把知识库检索封装成 LangChain 工具（本地闭包，不进 MCP）。"""
    from langchain_core.tools import StructuredTool

    def search_ecom_kb(query: str) -> str:
        """检索工业品电商知识库（产品手册 / 规格书 / 交付资料）。"""
        from .retriever import retrieve

        nodes = retrieve(index, query, mode="fast")
        if not nodes:
            return "知识库暂无相关依据。"
        out = []
        for n in nodes[:5]:
            meta = n.node.metadata or {}
            src = meta.get("file_name") or meta.get("source") or "未知"
            out.append(f"[{src}] {n.node.text or ''}")
        return "\n\n".join(out)

    return [
        StructuredTool.from_function(
            func=search_ecom_kb,
            name="search_ecom_kb",
            description="检索工业品电商知识库，获取产品手册、规格书、交付资料等依据。",
        )
    ]


def build_agent(index, mode: str = "fast", checkpointer=None, mcp_tools: list | None = None):
    """构建单 Agent（ReAct）。

    Args:
        index:      向量索引
        mode:       检索模式 fast / deep
        checkpointer: LangGraph checkpointer（会话记忆）
        mcp_tools:  已连接的 MCP 远程工具；为空则用本地工具降级
    """
    tools = _kb_tools(index) + (list(mcp_tools) if mcp_tools else build_local_tools())
    llm = make_chat_llm()
    return create_react_agent(
        llm,
        tools,
        prompt=SYSTEM_PROMPT,
        checkpointer=checkpointer,
    )


def build_multiagent(index, mode: str = "fast"):
    """构建多 Agent 协作图（Supervisor + 客服 / 素材 / 考核 / 商品维护 + 评审）。"""
    return build_graph(index)


__all__ = [
    "build_agent",
    "build_multiagent",
    "MAX_TOOL_CALLS",
    "AGENT_RECURSION_LIMIT",
]
