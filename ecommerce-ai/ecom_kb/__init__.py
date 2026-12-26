"""工业品垂直 AI 销售服务平台核心包（项目B）：RAG + 多 Agent + MCP。

模块依赖方向（单向，下层不依赖上层，避免循环 import）：
    config → llm → index → retriever → tools → agent → cli
    products  电商领域数据（商品 / 素材 / 销售记录）
    multiagent  Supervisor + 四业务 Agent + 评审（LangGraph 编排）
    memory/    对话归档记忆（SQLite 后端）
配置全部在 config.py（唯一配置中心）。

便捷导出：API 端可直接 `from ecom_kb import build_agent, create_or_load_index`。

注意：下面的便捷导出改为「按需加载」（PEP 562 `__getattr__`）。
原因是 agent / index 依赖 langgraph、llama-index 等重依赖，若包导入即触发，
会导致轻量子模块（如 `ecom_kb.harness.cli`、`ecom_kb.rag_guard`）在没有这些
依赖的环境里也无法 `python -m` 运行。改为惰性导入后，只有真正用到才加载。
"""

from __future__ import annotations

import importlib
from typing import Any

__all__ = [
    "build_agent",
    "build_multiagent",
    "create_or_load_index",
    "setup_llm",
    "setup_embed",
]

# 导出名 → (所属模块, 属性名)
_EXPORTS: dict[str, tuple[str, str]] = {
    "build_agent": ("ecom_kb.agent", "build_agent"),
    "build_multiagent": ("ecom_kb.agent", "build_multiagent"),
    "create_or_load_index": ("ecom_kb.index", "create_or_load_index"),
    "setup_llm": ("ecom_kb.llm", "setup_llm"),
    "setup_embed": ("ecom_kb.llm", "setup_embed"),
}


def __getattr__(name: str) -> Any:
    """按需导入，避免包级 import 触发重依赖。"""
    target = _EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr = target
    value = getattr(importlib.import_module(module_name), attr)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(list(globals().keys()) + list(_EXPORTS))
