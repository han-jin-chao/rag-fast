"""回归：L0~L5 分级压缩器必须真正接入主链路。

历史问题：`meter_kb/context_compressor.py` 只有 `/rag-guard/compress*` 与脚本在用，
Agent 工具输出与 RAG 检索上下文都没经过它（属于"有实现、未使用"）。

本次接入两处：
  ① `tools._compress_tool_result`（工具输出，覆盖单 Agent / 多 Agent / MCP 降级）；
  ② `services/rag_direct._compress_retrieval_context`（RAG 直答的检索上下文）。
本文件覆盖 ① 与压缩器本身的行为；② 走容器内端到端验证。
"""

from __future__ import annotations

import sys
import types

import pytest


def _ensure_langchain_stubs() -> None:
    """tools.py 依赖 langchain_core；测试环境未安装时注入最小替身。"""
    try:
        import langchain_core.tools  # noqa: F401
        import langchain_core.runnables  # noqa: F401

        return
    except ImportError:
        pass

    def _identity_tool(func=None, **kwargs):
        def _wrap(fn):
            return fn

        return _wrap if func is None else func

    lc = sys.modules.get("langchain_core")
    if lc is None:
        lc = types.ModuleType("langchain_core")
        sys.modules["langchain_core"] = lc
    if not hasattr(lc, "__path__"):
        lc.__path__ = []

    runnables = sys.modules.get("langchain_core.runnables") or types.ModuleType(
        "langchain_core.runnables"
    )
    if not hasattr(runnables, "RunnableConfig"):
        runnables.RunnableConfig = dict
    tools_mod = sys.modules.get("langchain_core.tools") or types.ModuleType(
        "langchain_core.tools"
    )
    if not hasattr(tools_mod, "tool"):
        tools_mod.tool = _identity_tool
    if not hasattr(tools_mod, "StructuredTool"):
        class _StructuredTool:
            """宽松替身：允许 StructuredTool(name=..., func=...) 与 from_function 两种用法。"""

            def __init__(self, *args, **kwargs):
                self.args = args
                for key, value in kwargs.items():
                    setattr(self, key, value)

            @staticmethod
            def from_function(**kwargs):
                return _StructuredTool(**kwargs)

        tools_mod.StructuredTool = _StructuredTool
    callbacks = sys.modules.get("langchain_core.callbacks") or types.ModuleType(
        "langchain_core.callbacks"
    )
    if not hasattr(callbacks, "BaseCallbackHandler"):
        callbacks.BaseCallbackHandler = type("BaseCallbackHandler", (), {})

    lc.runnables = runnables
    lc.tools = tools_mod
    lc.callbacks = callbacks
    sys.modules["langchain_core.runnables"] = runnables
    sys.modules["langchain_core.tools"] = tools_mod
    sys.modules["langchain_core.callbacks"] = callbacks


_ensure_langchain_stubs()

# 构造一段"工具返回很长"的 Markdown（含标题、表格、噪声），确保越过软上限
_LONG_MD = (
    "# 电表故障手册\n\n"
    + "| 故障码 | 含义 | 处理 |\n| --- | --- | --- |\n"
    + "| Err-08 | 时钟异常 | 校准时钟 |\n" * 200
    + "\n\n"
    + "".join(f"第 {i} 节：详细说明电表在现场运行时的注意事项。\n" for i in range(400))
)


# ============================ 配置 ============================


def test_context_compress_config_defaults():
    from meter_kb.config import CONTEXT_COMPRESS

    assert CONTEXT_COMPRESS["enabled"] is True, "默认必须开启，否则接入等于没接"
    assert CONTEXT_COMPRESS["tool_soft_limit"] >= 1000
    assert CONTEXT_COMPRESS["tool_budget"] > CONTEXT_COMPRESS["tool_soft_limit"]
    assert CONTEXT_COMPRESS["retrieval_budget"] > 0


# ============================ 工具输出接入 ============================


def test_short_tool_result_passes_through():
    from meter_kb.tools import _compress_tool_result

    short = "Err-08 表示时钟异常。"
    assert _compress_tool_result("search_meter_kb", short) == short


def test_non_string_result_passes_through():
    from meter_kb.tools import _compress_tool_result

    assert _compress_tool_result("t", None) is None
    assert _compress_tool_result("t", {"a": 1}) == {"a": 1}
    assert _compress_tool_result("t", 123) == 123


def test_long_tool_result_is_compressed():
    from meter_kb.tools import _compress_tool_result

    out = _compress_tool_result("search_meter_kb", _LONG_MD)
    assert out != _LONG_MD
    assert len(out) < len(_LONG_MD), "压缩后必须变短"
    assert "[上下文压缩]" in out
    assert "L" in out  # 形如 L1_CLEAN / L2_STRUCTURED / L3_SUMMARY


def test_compression_disabled_keeps_original(monkeypatch):
    from meter_kb.config import CONTEXT_COMPRESS
    from meter_kb.tools import _compress_tool_result

    monkeypatch.setitem(CONTEXT_COMPRESS, "enabled", False)
    assert _compress_tool_result("search_meter_kb", _LONG_MD) == _LONG_MD


def test_compression_failure_falls_back_to_original(monkeypatch):
    """压缩器抛异常时必须降级为原文，不能把工具结果弄丢。"""
    import meter_kb.context_compressor as cc
    from meter_kb.tools import _compress_tool_result

    def _boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(cc, "compress_tool_output", _boom)
    assert _compress_tool_result("search_meter_kb", _LONG_MD) == _LONG_MD


# ============================ 压缩器自身行为 ============================


def test_compress_context_respects_budget():
    from meter_kb.context_compressor import compress_context

    result = compress_context({"retrieval": _LONG_MD}, total_budget=6000)
    assert result["total_chars"] <= result["budget"]["total"]
    assert result["within_budget"] is True
    assert result["texts"]["retrieval"]


def test_compress_context_empty_parts():
    from meter_kb.context_compressor import compress_context

    result = compress_context({})
    assert result["total_chars"] == 0
    assert result["within_budget"] is True


@pytest.mark.parametrize("level", ["L0_RAW", "L1_CLEAN", "L2_STRUCTURED", "L3_SUMMARY"])
def test_all_levels_are_reachable(level):
    """四个层级都必须真实存在（L4/L5 是缓存与子 Agent 建议，不在此断言）。"""
    from meter_kb.context_compressor import CompressionLevel

    assert CompressionLevel(level).value == level
