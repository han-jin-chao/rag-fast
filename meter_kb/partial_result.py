"""部分结果返回（Partial Result）：Agent 触达步数/超时/重复调用上限时，
不硬编答案，而是返回「已确认事实 + 证据 + 未确认项 + 缺失证据 + 建议下一步」的部分结果，
并给出「不输出未经验证结论」的收尾话术。

纯标准库实现，可被 meter_kb.loop_guard、meter_kb.agent、multiagent、ai-service 复用。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

__all__ = [
    "PartialResult",
    "build_partial_result",
    "finalize_message",
    "merge_evidence",
    "summarize_evidence",
]

_EVIDENCE_SNIPPET = 80  # 摘要时 content 截断长度


@dataclass
class PartialResult:
    """一次被中断/收敛的 Agent 运行所留下的部分结果。"""

    status: str = "partial"  # partial | completed | aborted
    reason: str = ""  # max_steps | timeout | repeated_call | same_error | aborted
    facts: list[str] = field(default_factory=list)  # 已确认事实
    evidence: list[dict] = field(default_factory=list)  # [{type, source, content, at}]
    timeline: list[dict] = field(default_factory=list)  # [{at, event}]
    unconfirmed: list[str] = field(default_factory=list)  # 未确认项
    missing_evidence: list[str] = field(default_factory=list)  # 缺失证据
    next_steps: list[str] = field(default_factory=list)  # 建议下一步
    steps_used: int = 0
    elapsed_s: float = 0.0

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "reason": self.reason,
            "facts": list(self.facts),
            "evidence": [dict(e) for e in self.evidence],
            "timeline": [dict(t) for t in self.timeline],
            "unconfirmed": list(self.unconfirmed),
            "missing_evidence": list(self.missing_evidence),
            "next_steps": list(self.next_steps),
            "steps_used": self.steps_used,
            "elapsed_s": round(float(self.elapsed_s), 3),
        }

    def to_markdown(self) -> str:
        """面向人读的 Markdown 汇报。"""
        lines: list[str] = [
            f"## 部分结果（status={self.status}，reason={self.reason}）",
            "",
            f"- 已排查 {self.steps_used} 步 / 耗时 {float(self.elapsed_s):.1f} 秒",
            "",
            "### 已确认事实",
        ]
        lines += [f"- {f}" for f in self.facts] or ["- （暂无已确认事实）"]

        lines += ["", "### 证据"]
        summary = summarize_evidence(self.evidence)
        lines += [f"- {s}" for s in summary] or ["- （暂无证据）"]

        lines += ["", "### 未确认项"]
        lines += [f"- {u}" for u in self.unconfirmed] or ["- （无）"]

        lines += ["", "### 缺失证据"]
        lines += [f"- {m}" for m in self.missing_evidence] or ["- （无）"]

        lines += ["", "### 建议下一步"]
        lines += [f"- {n}" for n in self.next_steps] or ["- （无）"]

        lines += ["", "> 为避免给出未经证实的结论，本次不输出确定性答案。"]
        return "\n".join(lines)

    def to_llm_text(self) -> str:
        """给 LLM 的部分结果上下文（紧凑纯文本，便于回填 prompt）。"""
        parts: list[str] = [
            f"[部分结果] status={self.status} reason={self.reason} "
            f"已排查 {self.steps_used} 步 / 耗时 {float(self.elapsed_s):.1f} 秒"
        ]
        if self.facts:
            parts.append("已确认事实：" + "；".join(self.facts))
        if self.evidence:
            parts.append("证据：" + "；".join(summarize_evidence(self.evidence)))
        if self.unconfirmed:
            parts.append("未能确认：" + "；".join(self.unconfirmed))
        if self.missing_evidence:
            parts.append("缺失证据：" + "；".join(self.missing_evidence))
        if self.next_steps:
            parts.append("建议下一步：" + "；".join(self.next_steps))
        parts.append("请基于以上部分结果继续排查，不要编造未经证实的结论。")
        return "\n".join(parts)


def build_partial_result(
    *,
    facts: list[str] | None = None,
    evidence: list[dict] | None = None,
    timeline: list[dict] | None = None,
    unconfirmed: list[str] | None = None,
    missing_evidence: list[str] | None = None,
    next_steps: list[str] | None = None,
    reason: str = "max_steps",
    steps_used: int = 0,
    elapsed_s: float = 0.0,
) -> PartialResult:
    """构造部分结果；空列表统一兜底，status 固定为 partial。"""
    return PartialResult(
        status="partial",
        reason=reason,
        facts=[str(f) for f in (facts or [])],
        evidence=[dict(e) for e in (evidence or []) if isinstance(e, dict)],
        timeline=[dict(t) for t in (timeline or []) if isinstance(t, dict)],
        unconfirmed=[str(u) for u in (unconfirmed or [])],
        missing_evidence=[str(m) for m in (missing_evidence or [])],
        next_steps=[str(n) for n in (next_steps or [])],
        steps_used=int(steps_used),
        elapsed_s=float(elapsed_s),
    )


def finalize_message(pr: PartialResult) -> str:
    """不硬编答案的收尾话术：只汇报已确认/未确认/缺失证据与下一步。"""
    facts = "；".join(pr.facts) if pr.facts else "（暂无）"
    unconfirmed = "；".join(pr.unconfirmed) if pr.unconfirmed else "（无）"
    missing = "；".join(pr.missing_evidence) if pr.missing_evidence else "（无）"
    next_steps = "；".join(pr.next_steps) if pr.next_steps else "（无）"
    return "\n".join(
        [
            f"本次运行已排查 {pr.steps_used} 步 / 耗时 {float(pr.elapsed_s):.1f} 秒"
            f"（收尾原因：{pr.reason or '上限'}）。",
            f"已确认：{facts}",
            f"未能确认：{unconfirmed}",
            f"缺失证据：{missing}",
            f"建议下一步：{next_steps}",
            "为避免给出未经证实的结论，本次不输出确定性答案。",
        ]
    )


def merge_evidence(*lists: list[dict] | None) -> list[dict]:
    """按 (type, source, content) 去重合并多份证据列表。"""
    merged: list[dict] = []
    seen: set[tuple] = set()
    for lst in lists:
        for item in lst or []:
            if not isinstance(item, dict):
                continue
            key = (
                str(item.get("type", "")),
                str(item.get("source", "")),
                str(item.get("content", "")),
            )
            if key in seen:
                continue
            seen.add(key)
            merged.append(dict(item))
    return merged


def summarize_evidence(evidence: list[dict] | None, limit: int = 5) -> list[str]:
    """抽取每条证据的简短摘要（content 前 80 字），最多 limit 条。"""
    out: list[str] = []
    for item in (evidence or [])[: max(0, int(limit))]:
        if isinstance(item, dict):
            content = str(item.get("content", ""))
            label = "/".join(
                str(x) for x in (item.get("type", ""), item.get("source", "")) if x
            )
        else:
            content, label = str(item), ""
        snippet = content[: _EVIDENCE_SNIPPET]
        out.append(f"{label}: {snippet}" if label else snippet)
    return out
