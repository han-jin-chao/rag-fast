"""测试 meter_kb.loop_guard：死循环检测、处置策略与告警落盘。

覆盖：
  · observe 各触发条件：too_many_steps / repeat_tool / repeated_args /
    no_progress / timeout / context_overflow；
  · 正常流程不误报；
  · should_abort 的 critical / warn 区分；
  · reset 后重新计数；snapshot 字段完整；
  · recover_strategy 映射（timeout→reset_context、repeat_tool→finalize、未知→abort）；
  · alert 告警落盘（monkeypatch 指向 tmp_path，不写真实 data/）；
  · harness 评测目标 guard_targets.LoopTarget 的信号识别与基线。
"""

from __future__ import annotations

import json

import pytest

loop_guard = pytest.importorskip("meter_kb.loop_guard")
from meter_kb.loop_guard import (
    NO_PROGRESS_LIMIT,
    LoopGuard,
    LoopSignal,
    alert,
    recover_strategy,
)


# --------------------------------------------------------------------------- #
# observe 触发条件
# --------------------------------------------------------------------------- #
def test_observe_too_many_steps():
    guard = LoopGuard(max_steps=3)
    assert guard.observe(step=1) is None
    assert guard.observe(step=2) is None
    sig = guard.observe(step=3)
    assert sig is not None and sig.kind == "too_many_steps"
    assert sig.severity == "critical"


def test_observe_repeat_tool():
    guard = LoopGuard(max_same_tool=2, max_steps=100)
    assert guard.observe(1, tool="search", args={"i": 1}) is None
    assert guard.observe(2, tool="search", args={"i": 2}) is None
    sig = guard.observe(3, tool="search", args={"i": 3})
    assert sig is not None and sig.kind == "repeat_tool"
    assert sig.severity == "critical"


def test_observe_repeated_args():
    guard = LoopGuard(max_same_args=2, max_same_tool=100, max_steps=100)
    assert guard.observe(1, tool="calc", args={"v": 1}) is None
    assert guard.observe(2, tool="calc", args={"v": 1}) is None
    sig = guard.observe(3, tool="calc", args={"v": 1})
    assert sig is not None and sig.kind == "repeated_args"


def test_observe_no_progress():
    guard = LoopGuard(max_steps=100)
    for i in range(1, NO_PROGRESS_LIMIT):
        assert guard.observe(i, output_text="same output") is None
    sig = guard.observe(NO_PROGRESS_LIMIT, output_text="same output")
    assert sig is not None and sig.kind == "no_progress"
    assert sig.severity == "warn"


def test_observe_timeout():
    import time

    guard = LoopGuard(timeout_s=5)
    guard._start_time = time.time() - 100  # 伪造已运行 100s
    sig = guard.observe(1)
    assert sig is not None and sig.kind == "timeout"


def test_observe_context_overflow():
    guard = LoopGuard(max_output_chars=10)
    sig = guard.observe(1, ctx_chars=999)
    assert sig is not None and sig.kind == "context_overflow"


def test_observe_normal_flow_no_signal():
    guard = LoopGuard()
    guard.start()
    assert guard.observe(1, tool="a", args={"q": "1"}, output_text="结果1") is None
    assert guard.observe(2, tool="b", args={"q": "2"}, output_text="结果2") is None
    assert guard.observe(3, tool="c", args={"q": "3"}, output_text="结果3") is None
    assert guard.snapshot()["signals"] == []


# --------------------------------------------------------------------------- #
# 处置
# --------------------------------------------------------------------------- #
def test_should_abort_critical_vs_warn():
    guard = LoopGuard()
    assert guard.should_abort(LoopSignal(kind="repeat_tool", severity="critical")) is True
    assert guard.should_abort(LoopSignal(kind="no_progress", severity="warn")) is False


def test_reset_restarts_counting():
    guard = LoopGuard(max_same_tool=1, max_steps=100)
    guard.observe(1, tool="x", args={"i": 1})
    guard.observe(2, tool="x", args={"i": 2})  # 触发 repeat_tool
    guard.reset()
    assert guard.snapshot()["steps"] == 0
    assert guard.snapshot()["signals"] == []
    # 重置后可重新计数，单次调用不再触发
    assert guard.observe(1, tool="x", args={"i": 1}) is None


def test_snapshot_fields_complete():
    guard = LoopGuard(max_steps=8, timeout_s=42)
    guard.start()
    guard.observe(1, tool="a", args={"q": "1"}, output_text="o1")
    snap = guard.snapshot()
    for key in (
        "steps",
        "maxSteps",
        "toolFreq",
        "lastTool",
        "sameToolCount",
        "elapsed",
        "timeoutS",
        "signals",
    ):
        assert key in snap
    assert snap["steps"] == 1
    assert snap["maxSteps"] == 8
    assert snap["toolFreq"] == {"a": 1}
    assert isinstance(snap["signals"], list)


def test_recover_strategy_mapping():
    assert recover_strategy(LoopSignal(kind="timeout"))["action"] == "reset_context"
    assert (
        recover_strategy(LoopSignal(kind="context_overflow"))["action"] == "reset_context"
    )
    assert recover_strategy(LoopSignal(kind="repeat_tool"))["action"] == "finalize"
    assert recover_strategy(LoopSignal(kind="repeated_args"))["action"] == "finalize"
    assert recover_strategy(LoopSignal(kind="no_progress"))["action"] == "finalize"
    assert recover_strategy(LoopSignal(kind="too_many_steps"))["action"] == "finalize"
    assert recover_strategy(LoopSignal(kind="something_unknown"))["action"] == "abort"


def test_alert_writes_to_path(tmp_path, monkeypatch, capsys):
    path = tmp_path / "loop_alerts.jsonl"
    monkeypatch.setattr(loop_guard, "ALERTS_PATH", str(path))
    sig = LoopSignal(kind="timeout", detail="超时", step=5, severity="critical")
    alert(sig)
    assert path.exists()
    rows = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert rows[0]["kind"] == "timeout"
    assert rows[0]["severity"] == "critical"
    # 同时打印了日志
    assert "LOOP-GUARD" in capsys.readouterr().out


# --------------------------------------------------------------------------- #
# harness 评测目标（guard_targets.LoopTarget）
# --------------------------------------------------------------------------- #
def test_loop_target_detects_repeat_tool():
    gt = pytest.importorskip("meter_kb.harness.guard_targets")
    sample = {
        "metadata": {
            "steps": [{"repeat_tool": "search", "n": 6}],
            "config": {"max_same_tool": 2},
        }
    }
    out = gt.LoopTarget().run(sample)
    assert out.extra["signal"] == "repeat_tool"
    assert out.extra["action"] == "finalize"
    assert out.extra["detect_enabled"] is True


def test_loop_target_disabled_baseline():
    gt = pytest.importorskip("meter_kb.harness.guard_targets")
    out = gt.LoopTarget(detect_enabled=False).run({"metadata": {"steps": []}})
    assert out.extra["detect_enabled"] is False
    assert out.extra["signal"] == ""
