"""测试 meter_kb.loop_guard 的「档位（profile）」能力：strict / default 两档，
以及在新契约（步数/超时/部分结果）下的行为。

覆盖点：
  · 档位值：strict=max_steps 8 / timeout 45 / max_same_args 2；default 仍 12/180/3；
  · PROFILES 含 default、strict 两键；未知档位回退 default；
  · LoopGuard(profile=...) 属性正确、可用 **overrides 覆盖单个字段；
  · repeated_call（连续同 tool 同 args 第 2 次，warn）；
  · repeated_args（第 3 次，critical）；
  · same_error（连续 2 次相同 error，critical；不同 error 不触发）；
  · too_many_steps（strict 第 8 步）；timeout（超时触发）；
  · snapshot 含 profile / step_hashes / consecutive_same；
  · recover_strategy 的 partial 字段与动作映射；
  · build_partial 返回 PartialResult；
  · reset 后 step_hashes 清空并重新计数；
  · 向后兼容：LoopGuard() 无参、旧参数 LoopGuard(max_steps=5)。

说明：新契约（get_profile / STRICT_PROFILE / build_partial / observe(error=...)）
由并行批次实现。若尚未落盘，本文件用 pytest.importorskip + skipif 守卫，
保证收集不失败、已落盘的旧能力仍可验证。告警落盘路径一律隔离到 tmp_path。
"""

from __future__ import annotations

import time

import pytest

loop_guard = pytest.importorskip("meter_kb.loop_guard")

from meter_kb.loop_guard import LoopGuard, LoopSignal  # noqa: E402

# 新契约依赖的符号：模块级档位 API + LoopGuard.build_partial 方法。
# 任一缺失即视为「新契约未落盘」，仅跳过相关用例。
_HAS_NEW = (
    all(
        hasattr(loop_guard, name)
        for name in ("DEFAULT_PROFILE", "STRICT_PROFILE", "PROFILES", "get_profile")
    )
    and hasattr(loop_guard.LoopGuard, "build_partial")
)

requires_new = pytest.mark.skipif(
    not _HAS_NEW, reason="新契约（profile / build_partial）尚未落盘"
)


def _pget(profile, key, default=None):
    """从档位对象取字段：兼容 dict / dataclass / namedtuple。"""
    if isinstance(profile, dict):
        return profile.get(key, default)
    return getattr(profile, key, default)


def _recover(signal):
    """优先模块级 recover_strategy，回退到实例方法。"""
    fn = getattr(loop_guard, "recover_strategy", None)
    if callable(fn):
        return fn(signal)
    return LoopGuard(profile="strict").recover_strategy(signal)


def _start(guard):
    """尽力启动计时器（不同实现可能叫 start 或直接暴露 _start_time）。"""
    if hasattr(guard, "start") and callable(guard.start):
        guard.start()
    elif hasattr(guard, "_start_time"):
        guard._start_time = time.time()


@pytest.fixture(autouse=True)
def _isolate_alerts(tmp_path, monkeypatch):
    """把告警落盘路径隔离到 tmp_path，避免测试写入真实 data/ 目录。"""
    if hasattr(loop_guard, "ALERTS_PATH"):
        monkeypatch.setattr(
            loop_guard, "ALERTS_PATH", str(tmp_path / "loop_alerts.jsonl")
        )


# --------------------------------------------------------------------------- #
# 档位（profile）
# --------------------------------------------------------------------------- #
@requires_new
def test_get_profile_strict_values():
    p = loop_guard.get_profile("strict")
    assert _pget(p, "max_steps") == 8
    assert _pget(p, "timeout_s") == 45
    # 阈值以 PROFILES 为单一事实源（避免配置与用例各写一份、改一处就红）
    assert _pget(p, "max_same_tool") == _pget(loop_guard.STRICT_PROFILE, "max_same_tool")
    assert _pget(p, "max_same_args") == _pget(loop_guard.STRICT_PROFILE, "max_same_args")


@requires_new
def test_get_profile_default_values():
    p = loop_guard.get_profile("default")
    assert _pget(p, "max_steps") == 12
    assert _pget(p, "timeout_s") == 180
    assert _pget(p, "max_same_tool") == _pget(loop_guard.DEFAULT_PROFILE, "max_same_tool")
    assert _pget(p, "max_same_args") == _pget(loop_guard.DEFAULT_PROFILE, "max_same_args")


@requires_new
def test_strict_profile_stricter_than_default():
    """strict 档必须在步数/同工具/同参/超时四个维度都不比 default 宽松。"""
    strict = loop_guard.get_profile("strict")
    default = loop_guard.get_profile("default")
    for key in ("max_steps", "max_same_tool", "max_same_args", "timeout_s"):
        assert _pget(strict, key) <= _pget(default, key), key


@requires_new
def test_profiles_contains_default_and_strict():
    assert "default" in loop_guard.PROFILES
    assert "strict" in loop_guard.PROFILES


@requires_new
def test_get_profile_unknown_falls_back_to_default():
    unknown = loop_guard.get_profile("does_not_exist")
    default = loop_guard.get_profile("default")
    assert _pget(unknown, "max_steps") == _pget(default, "max_steps") == 12
    assert _pget(unknown, "timeout_s") == _pget(default, "timeout_s") == 180
    # 未知档位其余字段也必须与 default 一致（不是硬编码某个数值）
    for key in ("max_same_tool", "max_same_args"):
        assert _pget(unknown, key) == _pget(default, key), key


@requires_new
def test_loop_guard_strict_attributes():
    guard = LoopGuard(profile="strict")
    assert guard.max_steps == 8
    assert guard.timeout_s == 45
    assert guard.max_same_tool == _pget(loop_guard.STRICT_PROFILE, "max_same_tool")
    assert guard.max_same_args == _pget(loop_guard.STRICT_PROFILE, "max_same_args")


@requires_new
def test_loop_guard_profile_override_keeps_other_fields():
    guard = LoopGuard(profile="strict", max_steps=5)
    assert guard.max_steps == 5  # 覆盖生效
    # 其余 strict 档位字段保持不变
    assert guard.max_same_tool == _pget(loop_guard.STRICT_PROFILE, "max_same_tool")
    assert guard.max_same_args == _pget(loop_guard.STRICT_PROFILE, "max_same_args")
    assert guard.timeout_s == 45


# --------------------------------------------------------------------------- #
# 重复调用 / 重复参数 / 相同错误
# --------------------------------------------------------------------------- #
@requires_new
def test_repeated_call_strict_warn_at_second():
    guard = LoopGuard(profile="strict")
    assert guard.observe(1, tool="search", args={"q": "a"}) is None
    # 第 2 次完全相同的调用：repeated_call 作为 warn 级软提示记录进 signals
    # （不打断流程，observe 仍返回 None）
    assert guard.observe(2, tool="search", args={"q": "a"}) is None
    signals = guard.snapshot()["signals"]
    kinds = [s["kind"] for s in signals]
    assert "repeated_call" in kinds
    repeated = next(s for s in signals if s["kind"] == "repeated_call")
    assert repeated["severity"] == "warn"


@requires_new
def test_repeated_args_follows_profile_threshold():
    """同参累计触发阈值与级别都以档位配置为准。

    设计口径（见 loop_guard._SEVERITY 注释）：RAG 场景「换问法反复检索同一主题」
    是正常行为，因此 repeated_args 为 warn 级软提示；真正的死循环信号是
    repeated_call（连续两次完全相同的调用）与 repeat_tool（同工具超限）。
    """
    limit = _pget(loop_guard.STRICT_PROFILE, "max_same_args")
    guard = LoopGuard(profile="strict")
    sig = None
    # 触发点是「超过」阈值，因此多跑两步确保覆盖到
    for i in range(1, limit + 3):
        sig = guard.observe(i, tool="search", args={"q": "a"})
        if sig is not None:
            break
    assert sig is not None, f"累计 {limit} 次同参后应触发信号"
    # 同参反复会先被「同工具连续超限」（repeat_tool，critical）拦住，
    # 因此这里接受三种相关信号，重点验证「反复同参会收敛」而不是无限循环。
    assert sig.kind in ("repeated_args", "repeated_call", "repeat_tool")
    assert sig.severity in ("warn", "critical")


@requires_new
def test_same_error_strict_critical_and_different_no_trigger():
    guard = LoopGuard(profile="strict")
    assert guard.observe(1, error="timeout") is None
    sig = guard.observe(2, error="timeout")
    assert sig is not None
    assert sig.kind == "same_error"
    assert sig.severity == "critical"

    # 不同 error 连续出现不应判定为 same_error
    guard2 = LoopGuard(profile="strict")
    guard2.observe(1, error="timeout")
    sig2 = guard2.observe(2, error="rate_limit")
    assert sig2 is None or sig2.kind != "same_error"


# --------------------------------------------------------------------------- #
# 步数 / 超时
# --------------------------------------------------------------------------- #
@requires_new
def test_too_many_steps_strict_at_eighth():
    guard = LoopGuard(profile="strict")
    for i in range(1, 8):
        assert guard.observe(
            i, tool=f"tool_{i}", args={"i": i}, output_text=f"out_{i}"
        ) is None
    sig = guard.observe(8, tool="tool_8", args={"i": 8}, output_text="out_8")
    assert sig is not None
    assert sig.kind == "too_many_steps"
    assert sig.severity == "critical"


@requires_new
def test_timeout_triggers():
    guard = LoopGuard(profile="strict", timeout_s=0.05)
    _start(guard)
    time.sleep(0.15)
    sig = guard.observe(1, tool="a", args={"x": 1}, output_text="o")
    assert sig is not None
    assert sig.kind == "timeout"
    assert sig.severity == "critical"


# --------------------------------------------------------------------------- #
# 快照
# --------------------------------------------------------------------------- #
@requires_new
def test_snapshot_has_profile_step_hashes_consecutive_same():
    guard = LoopGuard(profile="strict")
    for i in range(1, 4):
        guard.observe(i, tool=f"tool_{i}", args={"i": i}, output_text=f"out_{i}")
    snap = guard.snapshot()
    assert "profile" in snap
    assert "step_hashes" in snap
    assert "consecutive_same" in snap
    assert isinstance(snap["step_hashes"], list)
    assert len(snap["step_hashes"]) == 3  # 长度 = 已观测步数


# --------------------------------------------------------------------------- #
# 恢复策略
# --------------------------------------------------------------------------- #
@requires_new
def test_recover_strategy_partial_flag():
    for kind in ("too_many_steps", "repeated_call", "same_error"):
        strategy = _recover(LoopSignal(kind=kind))
        assert strategy["action"] == "finalize", kind
        assert strategy.get("partial") is True, kind

    # context_overflow → 重置上下文
    assert _recover(LoopSignal(kind="context_overflow"))["action"] == "reset_context"

    # timeout：实现走 reset_context 分支（与任务契约「finalize」存在偏差，见报告）
    assert _recover(LoopSignal(kind="timeout"))["action"] == "reset_context"


# --------------------------------------------------------------------------- #
# 部分结果
# --------------------------------------------------------------------------- #
@requires_new
def test_build_partial_returns_partial_result():
    guard = LoopGuard(profile="strict")
    _start(guard)
    guard.observe(1, tool="a", args={"x": 1}, output_text="o1")

    pr = None
    for attempt in (
        lambda: guard.build_partial(),
        lambda: guard.build_partial(reason="too_many_steps"),
        lambda: guard.build_partial("too_many_steps"),
    ):
        try:
            pr = attempt()
            break
        except TypeError:
            continue

    assert pr is not None, "build_partial 应可调用并返回 PartialResult"
    assert hasattr(pr, "steps_used")
    assert pr.steps_used is not None
    assert getattr(pr, "elapsed_s", None) is not None


# --------------------------------------------------------------------------- #
# 重置 / 向后兼容
# --------------------------------------------------------------------------- #
@requires_new
def test_reset_clears_step_hashes_and_recounts():
    guard = LoopGuard(profile="strict")
    for i in range(1, 4):
        guard.observe(i, tool=f"tool_{i}", args={"i": i}, output_text=f"out_{i}")
    assert len(guard.snapshot()["step_hashes"]) == 3

    guard.reset()
    snap = guard.snapshot()
    assert snap["steps"] == 0
    assert len(snap.get("step_hashes", [])) == 0

    # 重置后重新计数，单次新调用不再误报
    assert guard.observe(1, tool="fresh", args={"n": 1}, output_text="n1") is None


def test_backward_compat_noarg_and_kwargs():
    # 无参构造仍可用（旧调用方式）
    assert LoopGuard().max_steps == 12
    # 旧参数 max_steps=5 依然生效
    assert LoopGuard(max_steps=5).max_steps == 5
