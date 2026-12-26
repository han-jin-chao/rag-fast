"""Agent 死循环防护：检测重复工具调用 / 参数重复 / 无进展 / 步数超限 / 超时 / 上下文溢出，
并给出恢复策略（重试 / 重置上下文 / 带部分结果收尾 / 中止 / 降级）。

纯标准库实现，可被 meter_kb.agent、multiagent、ai-service 复用；
告警落盘到 data/loop_alerts.jsonl（append-only），并可选上报 Prometheus 指标。

档位（profile）：
  · default —— 12 步 / 180s / 同参 3 次
  · strict  —— 8 步 / 45s / 同参 2 次（面试答案：8 步强制收敛、45 秒总超时）
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# 连续 N 步输出完全一致视为「无进展」（warn 级软信号）
NO_PROGRESS_LIMIT = 3

# 告警落盘路径：默认 <项目根>/data/loop_alerts.jsonl，可用 LOOP_ALERTS_PATH 覆盖
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
ALERTS_PATH = os.environ.get(
    "LOOP_ALERTS_PATH", str(_PROJECT_ROOT / "data" / "loop_alerts.jsonl")
)

# ---------------- 档位 ----------------
DEFAULT_PROFILE: dict[str, Any] = {
    "max_steps": 12,
    # 与 routers/chat.py 的工具预算（fast 4 / auto 8 / deep 12）对齐：
    # 单工具上限高于预算才会真正由预算收口，避免「还能调但已被防护打断」。
    "max_same_tool": 8,
    # 同一入参的累计次数上限：RAG 场景下「换个问法反复检索同一主题」是正常行为
    # （多 Agent 对比两个规约时会多次检索同一关键词），3 次就判死循环会误杀正常任务。
    "max_same_args": 6,
    "timeout_s": 180.0,
    "max_output_chars": 20000,
}
STRICT_PROFILE: dict[str, Any] = {
    "max_steps": 8,
    "max_same_tool": 6,
    "max_same_args": 4,
    "timeout_s": 45.0,
    "max_output_chars": 20000,
}
PROFILES: dict[str, dict[str, Any]] = {
    "default": DEFAULT_PROFILE,
    "strict": STRICT_PROFILE,
}

# 各检测项的默认严重级别（warn 仅记录，critical 直接中断）
_SEVERITY = {
    "repeat_tool": "critical",
    # 「累计同参次数」降为 warn：检索类任务反复用同一 query 是常态，真正的死循环
    # 信号是 repeated_call（连续两次完全相同的调用）与 repeat_tool（同工具超限）。
    # 保持 critical 会把正常的对比/排查任务在 4 步处打断，只产出「部分结果」元叙述。
    "repeated_args": "warn",
    "repeated_call": "warn",  # 连续两次完全相同调用：软提示「换个方向」
    "same_error": "critical",  # 连续两次相同错误
    "no_progress": "warn",
    "too_many_steps": "critical",
    "timeout": "critical",
    "context_overflow": "critical",
}

# recover_strategy 中应携带部分结果的信号（action=finalize 时）
# 需要「带部分结果定稿」的信号；timeout/context_overflow 走 reset_context（重开上下文）
_PARTIAL_KINDS = {"too_many_steps", "repeated_call", "same_error", "repeat_tool", "repeated_args", "no_progress"}

# 关键信号 kind → PartialResult.reason 的归一化映射
_PARTIAL_REASON_MAP = {
    "too_many_steps": "max_steps",
    "timeout": "timeout",
    "repeated_call": "repeated_call",
    "same_error": "same_error",
}


def get_profile(name: str = "default") -> dict:
    """按名字取档位副本（未知名字回退 default）。"""
    return dict(PROFILES.get(name, DEFAULT_PROFILE))


@dataclass
class LoopSignal:
    """一次死循环检测信号。"""

    kind: str
    detail: str = ""
    step: int = 0
    severity: str = "warn"  # warn | critical
    ts: float = field(default_factory=lambda: round(time.time(), 3))

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "detail": self.detail,
            "step": self.step,
            "severity": self.severity,
            "ts": self.ts,
        }


def _args_key(tool: str | None, args: Any) -> str:
    """工具 + 参数规范化后的稳定哈希（与 _step_hash 同源，避免两套算法）。"""
    return _step_hash(tool, args)


def _step_hash(tool: str | None, args: Any) -> str:
    """工具 + 参数 的 sha256[:16] 稳定指纹（用于 step_hashes 与连续同参判断）。"""
    try:
        text = json.dumps(args, sort_keys=True, ensure_ascii=False, default=str)
    except Exception:  # noqa: BLE001 不可序列化时退化为 str
        text = str(args)
    raw = f"{tool or ''}:{text}"
    return hashlib.sha256(raw.encode("utf-8", "ignore")).hexdigest()[:16]


class LoopGuard:
    """单轮 Agent 运行的死循环防护器（非线程安全，按 run 使用）。"""

    def __init__(
        self,
        max_steps: int | None = None,
        max_same_tool: int | None = None,
        max_same_args: int | None = None,
        timeout_s: float | None = None,
        max_output_chars: int | None = None,
        profile: str = "default",
        **overrides: Any,
    ) -> None:
        # 先取档位默认值，再被显式参数 / overrides 覆盖
        cfg = get_profile(profile)
        self.profile_name = profile if profile in PROFILES else "default"
        explicit = {
            "max_steps": max_steps,
            "max_same_tool": max_same_tool,
            "max_same_args": max_same_args,
            "timeout_s": timeout_s,
            "max_output_chars": max_output_chars,
        }
        for key, value in explicit.items():
            if value is not None:
                cfg[key] = value
        for key, value in overrides.items():
            if key in cfg:
                cfg[key] = value

        self.max_steps = int(cfg["max_steps"])
        self.max_same_tool = int(cfg["max_same_tool"])
        self.max_same_args = int(cfg["max_same_args"])
        self.timeout_s = float(cfg["timeout_s"])
        self.max_output_chars = int(cfg["max_output_chars"])
        self._start_time: float | None = None
        self._steps = 0
        self._last_tool: str | None = None
        self._same_tool_count = 0
        self._args_counts: dict[str, int] = {}
        self._last_output: str | None = None
        self._same_output_count = 0
        self._tool_freq: dict[str, int] = {}
        self._signals: list[dict[str, Any]] = []
        # 步指纹 / 连续同参 / 连续同错
        self.step_hashes: list[str] = []
        self._last_hash: str | None = None
        self._consecutive_same = 0
        self._last_error: str | None = None
        self._same_error_count = 0

    # ---------------- 生命周期 ----------------
    def start(self) -> None:
        """开始计时并清空计数器（一次 Agent 运行的起点）。"""
        self._start_time = time.time()
        self._reset_counters()

    def reset(self) -> None:
        """清空状态（上下文重置后重新计数）；若已在计时则重新开始计时。"""
        self._reset_counters()
        self._signals.clear()
        if self._start_time is not None:
            self._start_time = time.time()

    def _reset_counters(self) -> None:
        self._steps = 0
        self._last_tool = None
        self._same_tool_count = 0
        self._args_counts.clear()
        self._last_output = None
        self._same_output_count = 0
        self._tool_freq.clear()
        self.step_hashes.clear()
        self._last_hash = None
        self._consecutive_same = 0
        self._last_error = None
        self._same_error_count = 0

    # ---------------- 检测 ----------------
    def observe(
        self,
        step: int,
        tool: str | None = None,
        args: Any = None,
        output_text: str = "",
        ctx_chars: int = 0,
        error: str | None = None,
    ) -> LoopSignal | None:
        """记录一步并检测异常；返回首个命中的信号，无异常返回 None。

        · repeated_call（warn）为「连续两次完全相同调用」的软提示，记录进 signals 但不打断流程；
        · same_error（critical）在连续两次相同错误文本时触发。
        """
        self._steps = int(step)
        signal: LoopSignal | None = None

        # 记录步指纹 + 连续同参计数
        if tool is not None:
            h = _step_hash(tool, args)
            self.step_hashes.append(h)
            if self._last_hash is not None and h == self._last_hash:
                self._consecutive_same += 1
            else:
                self._consecutive_same = 1
            self._last_hash = h
        else:
            self._last_hash = None
            self._consecutive_same = 0

        # 记录错误文本 + 连续同错计数
        if error:
            if self._last_error is not None and error == self._last_error:
                self._same_error_count += 1
            else:
                self._same_error_count = 1
            self._last_error = error
        else:
            self._last_error = None
            self._same_error_count = 0

        # 1) 超时（最紧急）
        elapsed = self._elapsed()
        if self.timeout_s > 0 and elapsed is not None and elapsed > self.timeout_s:
            signal = self._make(
                "timeout",
                f"运行耗时 {elapsed:.1f}s 超过阈值 {self.timeout_s:.1f}s",
                self._steps,
            )
        # 2) 上下文溢出
        elif self.max_output_chars > 0 and int(ctx_chars) > self.max_output_chars:
            signal = self._make(
                "context_overflow",
                f"上下文 {int(ctx_chars)} 字符超过阈值 {self.max_output_chars}",
                self._steps,
            )
        # 3) 步数超限
        elif self.max_steps > 0 and self._steps >= self.max_steps:
            signal = self._make(
                "too_many_steps",
                f"步数 {self._steps} 达到上限 {self.max_steps}",
                self._steps,
            )

        # 工具频次始终累计（便于 snapshot 观察）
        if tool:
            self._tool_freq[tool] = self._tool_freq.get(tool, 0) + 1

        # 4) 连续相同错误（critical）
        if signal is None and error and self._same_error_count >= 2:
            signal = self._make(
                "same_error",
                f"连续 {self._same_error_count} 次相同错误：{error}",
                self._steps,
            )

        # 5) 连续同一工具调用超限
        if signal is None and tool:
            if tool == self._last_tool:
                self._same_tool_count += 1
            else:
                self._last_tool = tool
                self._same_tool_count = 1
            if self._same_tool_count > self.max_same_tool:
                signal = self._make(
                    "repeat_tool",
                    f"工具 {tool} 连续调用 {self._same_tool_count} 次（阈值 {self.max_same_tool}）",
                    self._steps,
                )

        # 6) 同一工具 + 相同参数重复超限
        if tool is not None:
            key = _args_key(tool, args)
            count = self._args_counts.get(key, 0) + 1
            self._args_counts[key] = count
            if signal is None and count > self.max_same_args:
                signal = self._make(
                    "repeated_args",
                    f"工具 {tool} 相同参数重复 {count} 次（阈值 {self.max_same_args}）",
                    self._steps,
                )

        # 7) 连续 N 步输出无变化（无进展）
        if output_text:
            if output_text == self._last_output:
                self._same_output_count += 1
            else:
                self._last_output = output_text
                self._same_output_count = 1
            if signal is None and self._same_output_count >= NO_PROGRESS_LIMIT:
                signal = self._make(
                    "no_progress",
                    f"连续 {self._same_output_count} 步输出完全一致",
                    self._steps,
                )

        # 8) 连续两次完全相同调用：warn 级软提示，记录进 signals（不打断流程）
        if self._consecutive_same >= 2:
            self._signals.append(
                self._make(
                    "repeated_call",
                    f"连续 {self._consecutive_same} 次相同工具+参数调用"
                    f"（hash={self._last_hash}），建议换个方向",
                    self._steps,
                ).to_dict()
            )

        if signal is not None:
            self._signals.append(signal.to_dict())
        return signal

    def _elapsed(self) -> float | None:
        if self._start_time is None:
            return None
        return time.time() - self._start_time

    def _make(self, kind: str, detail: str, step: int) -> LoopSignal:
        return LoopSignal(
            kind=kind,
            detail=detail,
            step=step,
            severity=_SEVERITY.get(kind, "warn"),
        )

    # ---------------- 处置 ----------------
    def should_abort(self, signal: LoopSignal) -> bool:
        """critical 直接中断；warn 仅记录，允许继续。"""
        return (signal.severity or "").lower() == "critical"

    def snapshot(self) -> dict[str, Any]:
        """当前步数、工具频次、耗时、触发信号历史、档位与步指纹。"""
        elapsed = self._elapsed()
        return {
            "steps": self._steps,
            "maxSteps": self.max_steps,
            "toolFreq": dict(self._tool_freq),
            "lastTool": self._last_tool,
            "sameToolCount": self._same_tool_count,
            "elapsed": round(elapsed, 3) if elapsed is not None else None,
            "timeoutS": self.timeout_s,
            "profile": self.profile_name,
            "step_hashes": list(self.step_hashes),
            "consecutive_same": self._consecutive_same,
            # 驼峰别名（与既有 snapshot 字段风格保持一致）
            "stepHashes": list(self.step_hashes),
            "consecutiveSame": self._consecutive_same,
            "signals": list(self._signals),
        }

    def build_partial(
        self,
        *,
        facts: list[str] | None = None,
        evidence: list[dict] | None = None,
        timeline: list[dict] | None = None,
        unconfirmed: list[str] | None = None,
        missing_evidence: list[str] | None = None,
        next_steps: list[str] | None = None,
    ):
        """用当前 snapshot 组装部分结果（steps_used / elapsed_s / reason）。"""
        from .partial_result import build_partial_result

        snap = self.snapshot()
        reason = "max_steps"
        for sig in reversed(self._signals):
            if (sig.get("severity") or "").lower() == "critical":
                kind = str(sig.get("kind", ""))
                reason = _PARTIAL_REASON_MAP.get(kind, kind or "max_steps")
                break
        return build_partial_result(
            facts=facts,
            evidence=evidence,
            timeline=timeline,
            unconfirmed=unconfirmed,
            missing_evidence=missing_evidence,
            next_steps=next_steps,
            reason=reason,
            steps_used=snap["steps"],
            elapsed_s=snap["elapsed"] or 0.0,
        )


def recover_strategy(signal: LoopSignal) -> dict[str, Any]:
    """按信号类型给出恢复动作建议（finalize 时携带部分结果标记）。"""
    kind = (signal.kind or "").lower()
    if kind in ("timeout", "context_overflow"):
        action, message = (
            "reset_context",
            "上下文或耗时超限，重置上下文后重新计数（下一轮从干净状态开始）",
        )
    elif kind in ("repeat_tool", "repeated_args", "no_progress"):
        action, message = (
            "finalize",
            "检测到重复调用/无进展，带部分结果收尾，不输出未经验证的结论",
        )
    elif kind in ("too_many_steps", "repeated_call", "same_error"):
        action, message = (
            "finalize",
            "带部分结果收尾，不输出未经验证的结论",
        )
    else:
        action, message = (
            "abort",
            "无法恢复的异常，中止本轮并保留已产生的部分结果",
        )
    partial = action == "finalize" and kind in _PARTIAL_KINDS
    return {"action": action, "partial": partial, "message": message}


def alert(
    signal: LoopSignal, ctx_info: dict | None = None, profile: str = "default"
) -> None:
    """落盘告警 + 打印日志 + 可选上报指标（失败不影响主流程）。"""
    level = "CRITICAL" if (signal.severity or "").lower() == "critical" else "WARN"
    print(
        f"[LOOP-GUARD][{level}] {signal.kind} step={signal.step}: {signal.detail}",
        flush=True,
    )
    row = {
        "ts": round(time.time(), 3),
        "kind": signal.kind,
        "severity": signal.severity,
        "step": signal.step,
        "detail": signal.detail,
        "profile": profile or (ctx_info or {}).get("profile", "default"),
        "ctx": ctx_info or {},
    }
    try:
        path = Path(ALERTS_PATH)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception as exc:  # noqa: BLE001 告警落盘失败不能影响业务
        print(f"[LOOP-GUARD] 告警落盘失败：{exc}", flush=True)
    try:
        from . import observability

        observability.observe_tool(
            f"loop_guard_{signal.kind}", ok=False, reason=signal.severity
        )
    except Exception:  # noqa: BLE001 指标上报失败静默降级
        pass


__all__ = [
    "ALERTS_PATH",
    "NO_PROGRESS_LIMIT",
    "DEFAULT_PROFILE",
    "STRICT_PROFILE",
    "PROFILES",
    "get_profile",
    "LoopGuard",
    "LoopSignal",
    "alert",
    "recover_strategy",
]
