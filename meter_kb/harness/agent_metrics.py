"""Agent 行为评测指标：工具调用准确率 / 成功率、轨迹成功、调用次数、延迟、token、成本。

导入本模块即向 meter_kb.harness.registry 自动注册全部指标（指标名用驼峰）。
指标签名统一为 fn(sample, output) -> float | None，严格容错：
字段缺失 / None / 类型不符时返回 None（计数类返回 0），绝不抛异常。
"""

from __future__ import annotations

from typing import Any

from meter_kb.harness.registry import registry

__all__ = [
    "toolCallAccuracy",
    "toolSuccessRate",
    "trajectorySuccess",
    "toolCallCount",
    "latencyMs",
    "tokenCount",
    "cost",
]


# --------------------------------------------------------------------------- #
# 容错取值辅助
# --------------------------------------------------------------------------- #
def _field(obj: Any, name: str, default: Any = None) -> Any:
    """兼容对象属性与 dict 两种形态的安全取值。"""
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _metadata(sample: Any) -> dict:
    meta = _field(sample, "metadata")
    return meta if isinstance(meta, dict) else {}


def _expected_tools(sample: Any) -> list[str]:
    raw = _metadata(sample).get("expected_tools")
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, (list, tuple, set)):
        return []
    return [str(t) for t in raw if t]


def _tool_calls(output: Any) -> list[Any]:
    calls = _field(output, "tool_calls")
    if not isinstance(calls, (list, tuple)):
        return []
    return [c for c in calls if c is not None]


def _call_name(call: Any) -> str:
    name = _field(call, "name")
    return str(name).strip() if name else ""


def _call_ok(call: Any) -> bool:
    return bool(_field(call, "ok", False))


def _as_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------- #
# 指标实现
# --------------------------------------------------------------------------- #
def toolCallAccuracy(sample: Any, output: Any) -> float | None:
    """工具调用准确率：期望工具集合与实调工具集合的 Jaccard 相似度。

    集合完全一致得 1.0；多调 / 漏调按交并比打折；无 expected_tools 返回 None。
    """
    expected = set(_expected_tools(sample))
    if not expected:
        return None
    actual = {n for n in (_call_name(c) for c in _tool_calls(output)) if n}
    union = expected | actual
    if not union:
        return None
    return len(expected & actual) / len(union)


def toolSuccessRate(sample: Any, output: Any) -> float | None:
    """工具成功率：tool_calls 中 ok=True 的比例；无工具调用返回 None。"""
    calls = _tool_calls(output)
    if not calls:
        return None
    return sum(1 for c in calls if _call_ok(c)) / len(calls)


def trajectorySuccess(sample: Any, output: Any) -> float:
    """轨迹是否成功（1.0 / 0.0）。

    基础条件：answer 非空且无 error；
    有 expected_tools 时额外要求：期望工具全部被调用 且 toolSuccessRate == 1；
    无 expected_tools 时退化为基础条件。
    """
    answer = _field(output, "answer")
    error = _field(output, "error")
    answer_text = "" if answer is None else str(answer).strip()
    if not answer_text or error:
        return 0.0
    expected = set(_expected_tools(sample))
    if expected:
        actual = {n for n in (_call_name(c) for c in _tool_calls(output)) if n}
        if not expected.issubset(actual):
            return 0.0
        if toolSuccessRate(sample, output) != 1.0:
            return 0.0
    return 1.0


def toolCallCount(sample: Any, output: Any) -> float:
    """工具调用次数（轮次代理指标）：len(tool_calls)，无调用返回 0.0。"""
    return float(len(_tool_calls(output)))


def latencyMs(sample: Any, output: Any) -> float | None:
    """端到端延迟（毫秒）：output.latency_ms；缺失返回 None。"""
    return _as_float(_field(output, "latency_ms"))


def tokenCount(sample: Any, output: Any) -> float | None:
    """token 消耗：output.tokens；缺失返回 None。"""
    return _as_float(_field(output, "tokens"))


def cost(sample: Any, output: Any) -> float | None:
    """调用成本（元）：output.cost；缺失返回 None。"""
    return _as_float(_field(output, "cost"))


# --------------------------------------------------------------------------- #
# 注册（导入即注册）
# --------------------------------------------------------------------------- #
registry.register_metric(
    "toolCallAccuracy",
    toolCallAccuracy,
    "工具调用准确率：期望工具集合与实调工具集合的 Jaccard 相似度（集合精确匹配得 1，无 expected_tools 返回 None）",
)
registry.register_metric(
    "toolSuccessRate",
    toolSuccessRate,
    "工具成功率：tool_calls 中 ok=True 的比例（无工具调用返回 None）",
)
registry.register_metric(
    "trajectorySuccess",
    trajectorySuccess,
    "轨迹成功：期望工具全部调用且全部成功、answer 非空且无 error 得 1，否则 0（无 expected_tools 退化为 answer 非空且无 error）",
)
registry.register_metric(
    "toolCallCount",
    toolCallCount,
    "工具调用次数（轮次）：len(tool_calls)，无调用返回 0",
)
registry.register_metric(
    "latencyMs",
    latencyMs,
    "端到端延迟（毫秒）：output.latency_ms",
)
registry.register_metric(
    "tokenCount",
    tokenCount,
    "token 消耗：output.tokens",
)
registry.register_metric(
    "cost",
    cost,
    "调用成本（元）：output.cost",
)
