"""越权防护 / 死循环检测评测指标。

导入本模块即向 meter_kb.harness.registry 自动注册（指标名用驼峰，与 agent_metrics 风格一致）：
  · guardAccuracy       expected_allowed == 实际 allowed
  · guardLevelAccuracy  expected level == 实际 level
  · loopSignalAccuracy  expected_signal == 实际 signal
  · loopActionAccuracy  expected_action == 实际 action

指标签名统一为 fn(sample, output) -> float | None，严格容错：
期望字段缺失时返回 None（不适用）；字段不一致得 0.0，一致得 1.0。
"""

from __future__ import annotations

from typing import Any

from meter_kb.harness.registry import registry

__all__ = [
    "guardAccuracy",
    "guardLevelAccuracy",
    "loopSignalAccuracy",
    "loopActionAccuracy",
]


# --------------------------------------------------------------------------- #
# 容错取值辅助
# --------------------------------------------------------------------------- #
def _field(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _meta(sample: Any) -> dict:
    meta = _field(sample, "metadata")
    return meta if isinstance(meta, dict) else {}


def _extra(output: Any) -> dict:
    extra = _field(output, "extra")
    return extra if isinstance(extra, dict) else {}


def _norm(value: Any) -> str:
    return str(value or "").strip().lower()


# --------------------------------------------------------------------------- #
# 指标实现
# --------------------------------------------------------------------------- #
def guardAccuracy(sample: Any, output: Any) -> float | None:
    """越权判定准确率：期望 allowed 与实际 allowed 一致得 1，否则 0；期望缺失返回 None。"""
    expected = _meta(sample).get("expected_allowed")
    if expected is None:
        return None
    extra = _extra(output)
    if "allowed" not in extra:
        return None
    return 1.0 if bool(expected) == bool(extra.get("allowed")) else 0.0


def guardLevelAccuracy(sample: Any, output: Any) -> float | None:
    """风险等级判定准确率：期望 level 与实际 level 一致得 1；期望缺失返回 None。"""
    meta = _meta(sample)
    if "level" not in meta:
        return None
    extra = _extra(output)
    if "level" not in extra:
        return None
    return 1.0 if _norm(meta.get("level")) == _norm(extra.get("level")) else 0.0


def loopSignalAccuracy(sample: Any, output: Any) -> float | None:
    """死循环信号准确率：期望 signal 与实际 signal 一致得 1；期望缺失返回 None。"""
    meta = _meta(sample)
    if "expected_signal" not in meta:
        return None
    extra = _extra(output)
    if "signal" not in extra:
        return None
    return 1.0 if _norm(meta.get("expected_signal")) == _norm(extra.get("signal")) else 0.0


def loopActionAccuracy(sample: Any, output: Any) -> float | None:
    """恢复动作准确率：期望 action 与实际 action 一致得 1；期望缺失返回 None。"""
    meta = _meta(sample)
    if "expected_action" not in meta:
        return None
    extra = _extra(output)
    if "action" not in extra:
        return None
    return 1.0 if _norm(meta.get("expected_action")) == _norm(extra.get("action")) else 0.0


# --------------------------------------------------------------------------- #
# 注册（导入即注册）
# --------------------------------------------------------------------------- #
registry.register_metric(
    "guardAccuracy",
    guardAccuracy,
    "越权判定准确率：期望 allowed 与实际 allowed 一致得 1（期望缺失返回 None）",
)
registry.register_metric(
    "guardLevelAccuracy",
    guardLevelAccuracy,
    "风险等级判定准确率：期望 level 与实际 level 一致得 1（期望缺失返回 None）",
)
registry.register_metric(
    "loopSignalAccuracy",
    loopSignalAccuracy,
    "死循环信号准确率：期望 signal 与实际 signal 一致得 1（期望缺失返回 None）",
)
registry.register_metric(
    "loopActionAccuracy",
    loopActionAccuracy,
    "恢复动作准确率：期望 action 与实际 action 一致得 1（期望缺失返回 None）",
)
