"""补测：工具参数校验（meter_kb.tools._check_params / validate_action）。

此前 tools.py 无独立测试，参数校验只被 guardrails 间接覆盖。
这里锁住「白名单 + 各工具参数规则」的行为，避免新增工具时把校验写漏。
"""

from __future__ import annotations

import sys
import types

import pytest


def _ensure_langchain_stubs() -> None:
    """tools.py 依赖 langchain_core 的 @tool 装饰器与 RunnableConfig。

    本机测试环境未安装 langchain_core，注入最小替身，保证参数校验逻辑可测。
    """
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

    # conftest.py 可能已经注入过 langchain_core 占位模块（只带 callbacks），
    # 这里复用已有模块并补齐 runnables / tools 子模块，避免互相覆盖。
    lc = sys.modules.get("langchain_core")
    if lc is None:
        lc = types.ModuleType("langchain_core")
        lc.__path__ = []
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


def test_whitelist_contains_expected_tools():
    from meter_kb.tools import TOOL_WHITELIST

    assert "search_meter_kb" in TOOL_WHITELIST
    assert "check_protocol_frame" in TOOL_WHITELIST
    assert "load_skill" in TOOL_WHITELIST
    assert isinstance(TOOL_WHITELIST, set)


def test_unknown_tool_rejected():
    from meter_kb.tools import validate_action

    ok, reason = validate_action("no_such_tool", {})
    assert ok is False
    assert "白名单" in reason


@pytest.mark.parametrize("question", ["", "   ", None])
def test_search_tool_empty_question(question):
    from meter_kb.tools import validate_action

    ok, reason = validate_action("search_meter_kb", {"question": question})
    assert ok is False
    assert reason


def test_search_tool_too_long_question():
    from meter_kb.tools import validate_action

    ok, reason = validate_action("search_meter_kb", {"question": "电" * 500})
    assert ok is False
    assert "过长" in reason or "长度" in reason


def test_search_tool_valid():
    from meter_kb.tools import validate_action

    ok, reason = validate_action("search_meter_kb", {"question": "Err-08 怎么处理"})
    assert ok is True
    assert reason == ""


def test_protocol_tool_rejects_non_hex():
    from meter_kb.tools import validate_action

    ok, reason = validate_action("check_protocol_frame", {"frame": "ZZZZ"})
    assert ok is False
    assert reason


def test_protocol_tool_accepts_hex():
    from meter_kb.tools import validate_action

    ok, _ = validate_action("check_protocol_frame", {"frame": "01 03 00 00 00 01 84 0A"})
    assert ok is True


def test_skill_tool_rejects_bad_id():
    from meter_kb.tools import validate_action

    ok, reason = validate_action("load_skill", {"skill_id": "Bad-Id!"})
    assert ok is False
    assert "技能 id" in reason


def test_skill_tool_accepts_valid_id():
    from meter_kb.tools import validate_action

    ok, _ = validate_action("load_skill", {"skill_id": "fault_diagnosis"})
    assert ok is True


def test_validate_action_without_guard_skips_authz():
    """不传 _guard 时保持旧行为：只做参数校验，不做越权判定。"""
    from meter_kb.tools import validate_action

    ok, _ = validate_action("export_audit_log", {"limit": 10})
    assert ok is True


def test_validate_action_args_not_dict():
    from meter_kb.tools import validate_action

    # 非 dict 入参不应抛异常
    ok, reason = validate_action("search_meter_kb", None)  # type: ignore[arg-type]
    assert ok is False
    assert reason
