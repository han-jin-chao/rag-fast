"""Agent 死循环防护：检测重复工具调用 / 参数重复 / 无进展 / 步数超限 / 超时 / 上下文溢出，
并给出恢复策略（重试 / 重置上下文 / 带已有答案定稿 / 中止 / 降级）。

纯标准库实现，可被 meter_kb.agent、multiagent、ai-service 复用；
告警落盘到 data/loop_alerts.jsonl（append-only），并可选上报 Prometheus 指标。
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

# 各检测项的默认严重级别（warn 仅记录，critical 直接中断）
_SEVERITY = {
    "repeat_tool": "critical",
    "repeated_args": "critical",
    "no_progress": "warn",
    "too_many_steps": "critical",
    "timeout": "critical",
    "context_overflow": "critical",
}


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
    """工具 + 参数规范化后的稳定哈希（dict 排序键，避免顺序差异误判）。"""
    try:
        text = json.dumps(args, sort_keys=True, ensure_ascii=False, default=str)
    except Exception:  # noqa: BLE001 不可序列化时退化为 str
        text = str(args)
    digest = hashlib.sha1(text.encode("utf-8", "ignore")).hexdigest()[:16]
    return f"{tool or ''}:{digest}"


class LoopGuard:
    """单轮 Agent 运行的死循环防护器（非线程安全，按 run 使用）。"""

    def __init__(
        self,
        max_steps: int = 12,
        max_same_tool: int = 4,
        max_same_args: int = 3,
        timeout_s: float = 180.0,
        max_output_chars: int = 20000,
    ) -> None:
        self.max_steps = int(max_steps)
        self.max_same_tool = int(max_same_tool)
        self.max_same_args = int(max_same_args)
        self.timeout_s = float(timeout_s)
        self.max_output_chars = int(max_output_chars)
        self._start_time: float | None = None
        self._steps = 0
        self._last_tool: str | None = None
        self._same_tool_count = 0
        self._args_counts: dict[str, int] = {}
        self._last_output: str | None = None
        self._same_output_count = 0
        self._tool_freq: dict[str, int] = {}
        self._signals: list[dict[str, Any]] = []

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

    # ---------------- 检测 ----------------
    def observe(
        self,
        step: int,
        tool: str | None = None,
        args: Any = None,
        output_text: str = "",
        ctx_chars: int = 0,
    ) -> LoopSignal | None:
        """记录一步并检测异常；返回首个命中的信号，无异常返回 None。"""
        self._steps = int(step)
        signal: LoopSignal | None = None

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

        # 4) 连续同一工具调用超限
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

        # 5) 同一工具 + 相同参数重复超限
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

        # 6) 连续 N 步输出无变化（无进展）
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
        """当前步数、工具频次、耗时、触发信号历史。"""
        elapsed = self._elapsed()
        return {
            "steps": self._steps,
            "maxSteps": self.max_steps,
            "toolFreq": dict(self._tool_freq),
            "lastTool": self._last_tool,
            "sameToolCount": self._same_tool_count,
            "elapsed": round(elapsed, 3) if elapsed is not None else None,
            "timeoutS": self.timeout_s,
            "signals": list(self._signals),
        }


def recover_strategy(signal: LoopSignal) -> dict[str, str]:
    """按信号类型给出恢复动作建议。"""
    kind = (signal.kind or "").lower()
    if kind in ("timeout", "context_overflow"):
        return {
            "action": "reset_context",
            "message": "上下文或耗时超限，重置上下文后重新计数（下一轮从干净状态开始）",
        }
    if kind in ("repeat_tool", "repeated_args", "no_progress"):
        return {
            "action": "finalize",
            "message": "检测到重复调用/无进展，带着已有答案定稿收尾，避免继续消耗",
        }
    if kind == "too_many_steps":
        return {
            "action": "finalize",
            "message": "步数已达上限，强制定稿输出当前答案",
        }
    return {
        "action": "abort",
        "message": "无法恢复的异常，中止本轮并保留已产生的答案",
    }


def alert(signal: LoopSignal, ctx_info: dict | None = None) -> None:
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
    "LoopGuard",
    "LoopSignal",
    "alert",
    "recover_strategy",
]
