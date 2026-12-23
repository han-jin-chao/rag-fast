"""Agent 编排入口：组装 LLM / 检索器 / 工具组 / 记忆 checkpointer。

工具实现与动作校验在 tools.py（新增工具按组归位），域判定在 domain.py。
对外保持兼容，以下导入路径均有效：
    from meter_kb.agent import build_agent, validate_action, is_meter_domain, TOOL_WHITELIST
"""

from langchain.agents import create_agent
from langgraph.checkpoint.memory import InMemorySaver

from .config import AGENT_BACKEND, SYSTEM_PROMPT
from .domain import is_meter_domain
from .llm import make_chat_llm
from .retriever import build_retriever
from .tools import (
    TOOL_WHITELIST,
    make_calc_tools,
    make_protocol_tools,
    make_retrieval_tools,
    make_skill_tools,
    make_web_tools,
    validate_action,
)

__all__ = [
    "TOOL_WHITELIST",
    "build_agent",
    "build_toolset",
    "is_meter_domain",
    "validate_action",
]


def build_toolset(index, mode: str = "fast", skill=None, mcp_tools=None):
    """构建当前模式工具集；传入技能时按 allowed_tools 做硬隔离（只绑定允许的工具）。

    mcp_tools：MCP Server 提供的远程工具（LangChain Tool）。与本地协议 / 计算工具
    同名时按名替换，使规则能力走独立 MCP 进程（跨进程复用）；未接入 MCP 时自动
    回退本地 @tool，工具名与语义完全一致。
    """
    retriever = build_retriever(index, mode)
    mcp_by_name = {getattr(t, "name", ""): t for t in (mcp_tools or [])}
    protocol_calc = [
        mcp_by_name.get(t.name, t) for t in (*make_protocol_tools(), *make_calc_tools())
    ]
    tools = [
        *make_retrieval_tools(retriever, mode),
        *protocol_calc,
        *make_skill_tools(),
        *make_web_tools(),
    ]
    if skill is not None:
        allowed = set(skill.allowed_tools or [])
        tools = [t for t in tools if getattr(t, "name", "") in allowed]
    return tools


def build_agent(index, mode: str = "fast", checkpointer=None, skill=None, mcp_tools=None):
    """按模式构建可直接 invoke/stream 的 LangGraph agent。

    传入 skill 时强制加载该技能规范，并只绑定技能 allowed_tools 中的工具，
    从运行时结构上隔离越权工具调用（不是仅靠提示词软约束）。
    """
    llm = make_chat_llm()
    if checkpointer is None:
        checkpointer = InMemorySaver()
    tools = build_toolset(index, mode=mode, skill=skill, mcp_tools=mcp_tools)
    system_prompt = SYSTEM_PROMPT
    if skill is not None:
        from .skills.runtime import instruction_text

        allowed_names = ", ".join(sorted({t.name for t in tools}))
        system_prompt += (
            f"\n\n【已强制加载企业技能：{skill.name}（{skill.id} v{skill.version}）】\n"
            + instruction_text(skill.id)
            + "\n本技能已加载，无需再调用 list_skills / load_skill。"
            + f"本技能仅允许使用以下工具：{allowed_names}；禁止调用其他业务工具。"
        )
    if AGENT_BACKEND == "deep":
        # LangChain Deep Agents：在 ReAct 之上内置规划待办、文件读写/编辑、Shell、子代理等工具，
        # 更适合多步、长链路的企业知识任务（配置中心可切回 react）。
        from deepagents import create_deep_agent

        return create_deep_agent(
            llm,
            tools=tools,
            system_prompt=system_prompt,
            checkpointer=checkpointer,
        )
    return create_agent(
        llm,
        tools=tools,
        system_prompt=system_prompt,
        checkpointer=checkpointer,
    )
