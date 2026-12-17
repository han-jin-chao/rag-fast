"""电表知识库核心包：检索 + Agent 编排。

模块依赖方向（单向，下层不依赖上层，避免循环 import）：
    config → llm → index → retriever → tools → agent → cli
    domain    域判断（纯函数，agent 工具层与 ai-service 路由层共用）
    protocol  报文校验规则引擎（tools 调用）
    memory/   三层记忆 + SQLite/SQL Server 后端工厂
    readers/  已入库全文 / 附件解析 / 图片理解
配置全部在 config.py（唯一配置中心）

便捷导出：API 端可直接 `from meter_kb import build_agent, create_or_load_index`，
无需写一长串 `meter_kb.xxx`。
原 step4_agent.py 保留不动，本包为拆分后的等价实现。
"""

from .agent import build_agent
from .index import create_or_load_index
from .llm import setup_embed, setup_llm

__all__ = ["build_agent", "create_or_load_index", "setup_llm", "setup_embed"]
