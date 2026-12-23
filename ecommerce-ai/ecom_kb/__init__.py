"""工业品垂直 AI 销售服务平台核心包（项目B）：RAG + 多 Agent + MCP。

模块依赖方向（单向，下层不依赖上层，避免循环 import）：
    config → llm → index → retriever → tools → agent → cli
    products  电商领域数据（商品 / 素材 / 销售记录）
    multiagent  Supervisor + 四业务 Agent + 评审（LangGraph 编排）
    memory/    对话归档记忆（SQLite 后端）
配置全部在 config.py（唯一配置中心）。

便捷导出：API 端可直接 `from ecom_kb import build_agent, create_or_load_index`。
"""

from .agent import build_agent, build_multiagent
from .index import create_or_load_index
from .llm import setup_embed, setup_llm

__all__ = [
    "build_agent",
    "build_multiagent",
    "create_or_load_index",
    "setup_llm",
    "setup_embed",
]
