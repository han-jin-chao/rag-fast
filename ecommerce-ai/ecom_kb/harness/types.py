"""评测 Harness 数据契约（项目B ecommerce-ai）：样本 / 单样本结果 / 指标规格。

只依赖标准库；每个类型都提供 to_dict() / from_dict()，便于 JSON 持久化与跨进程传递。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


def _pick(data: dict, *keys: str, default: Any = None) -> Any:
    """按优先级取第一个存在且非 None 的键，兼容 camelCase / snake_case。"""
    for key in keys:
        if key in data and data[key] is not None:
            return data[key]
    return default


def _as_float(value: Any) -> float | None:
    """安全转 float；None / 非法值返回 None。"""
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


@dataclass
class EvalCase:
    """一条评测样本：问题 + 期望命中文档 + 期望答案 + 分组。"""

    id: str
    question: str
    expected_docs: list[str] = field(default_factory=list)
    expected_answer: str = ""
    group: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "question": self.question,
            "expected_docs": list(self.expected_docs),
            "expected_answer": self.expected_answer,
            "group": self.group,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "EvalCase":
        data = data or {}
        return cls(
            id=str(_pick(data, "id", "case_id", "caseId", default="")),
            question=str(_pick(data, "question", "query", default="") or ""),
            expected_docs=[
                str(x)
                for x in (_pick(data, "expected_docs", "expectedDocs", default=[]) or [])
            ],
            expected_answer=str(
                _pick(data, "expected_answer", "expectedAnswer", "answer", default="") or ""
            ),
            group=str(_pick(data, "group", "category", default="") or ""),
        )


@dataclass
class EvalResult:
    """单条样本的评测结果。

    ``pred`` 保存被测目标的原始输出（docs / contexts / answer / latency_ms / tokens），
    供 runner 统一计算指标；不写入报告正文。
    """

    case_id: str
    metrics: dict[str, float | None] = field(default_factory=dict)
    latency_ms: float = 0.0
    error: str | None = None
    group: str = ""
    question: str = ""
    pred: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "group": self.group,
            "question": self.question,
            "metrics": {k: _as_float(v) for k, v in (self.metrics or {}).items()},
            "latency_ms": float(self.latency_ms or 0.0),
            "error": self.error,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "EvalResult":
        data = data or {}
        raw_metrics = _pick(data, "metrics", default={}) or {}
        return cls(
            case_id=str(_pick(data, "case_id", "caseId", "id", default="")),
            metrics={str(k): _as_float(v) for k, v in raw_metrics.items()},
            latency_ms=float(_pick(data, "latency_ms", "latencyMs", default=0.0) or 0.0),
            error=_pick(data, "error", default=None),
            group=str(_pick(data, "group", default="") or ""),
            question=str(_pick(data, "question", default="") or ""),
        )


@dataclass
class MetricSpec:
    """指标规格：名称 + 计算函数 + 说明。"""

    name: str
    fn: Any
    description: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "description": self.description}
