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

说明：以下便捷导出采用惰性加载（PEP 562 `__getattr__`），
避免 `import meter_kb` 时强制加载 langchain/llama_index 等重型依赖，
让 harness / tests 等纯标准库子模块可以直接运行。
"""

from importlib import import_module

__all__ = ["build_agent", "create_or_load_index", "setup_llm", "setup_embed"]

_LAZY = {
    "build_agent": (".agent", "build_agent"),
    "create_or_load_index": (".index", "create_or_load_index"),
    "setup_llm": (".llm", "setup_llm"),
    "setup_embed": (".llm", "setup_embed"),
}


def __getattr__(name: str):
    target = _LAZY.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr = target
    module = import_module(module_name, __name__)
    value = getattr(module, attr)
    globals()[name] = value
    return value
