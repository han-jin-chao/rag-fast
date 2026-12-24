"""评测 Harness 数据契约：样本 / 目标输出 / 单样本结果 / 实验结果的 dataclass。

全部只依赖标准库；每个类型都提供 to_dict() / from_dict() 便于 JSON 持久化与跨进程传递。
键名统一使用 snake_case，from_dict 同时兼容 camelCase（前端 / 旧评测契约）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


def _pick(data: dict, *keys: str, default: Any = None) -> Any:
    """按优先级取第一个存在且非 None 的键，兼容 camelCase / snake_case。"""
    for k in keys:
        if k in data and data[k] is not None:
            return data[k]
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
class HarnessSample:
    """一条评测样本：问题 + 期望答案 + 期望命中文档 + 分组/标签/难度。"""

    id: str
    question: str
    expected_answer: str = ""
    expected_docs: list[str] = field(default_factory=list)
    group: str = ""
    tags: list[str] = field(default_factory=list)
    difficulty: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "question": self.question,
            "expected_answer": self.expected_answer,
            "expected_docs": list(self.expected_docs),
            "group": self.group,
            "tags": list(self.tags),
            "difficulty": self.difficulty,
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> HarnessSample:
        data = data or {}
        return cls(
            id=str(_pick(data, "id", "sample_id", "sampleId", default="")),
            question=str(_pick(data, "question", default="")),
            expected_answer=str(
                _pick(data, "expected_answer", "expectedAnswer", default="")
            ),
            expected_docs=list(
                _pick(data, "expected_docs", "expectedDocs", default=[]) or []
            ),
            group=str(_pick(data, "group", default="") or ""),
            tags=list(_pick(data, "tags", default=[]) or []),
            difficulty=str(_pick(data, "difficulty", default="") or ""),
            metadata=dict(_pick(data, "metadata", default={}) or {}),
        )


@dataclass
class TargetOutput:
    """被测目标（检索 / RAG / Agent …）对单条样本的输出。"""

    answer: str = ""
    contexts: list[str] = field(default_factory=list)
    ranked_docs: list[dict[str, Any]] = field(default_factory=list)
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    tokens: int = 0
    cost: float = 0.0
    latency_ms: float = 0.0
    error: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "answer": self.answer,
            "contexts": list(self.contexts),
            "ranked_docs": [dict(r) if isinstance(r, dict) else r for r in self.ranked_docs],
            "tool_calls": [dict(t) if isinstance(t, dict) else t for t in self.tool_calls],
            "tokens": int(self.tokens or 0),
            "cost": float(self.cost or 0.0),
            "latency_ms": float(self.latency_ms or 0.0),
            "error": self.error,
            "extra": dict(self.extra or {}),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> TargetOutput:
        data = data or {}
        return cls(
            answer=str(_pick(data, "answer", default="") or ""),
            contexts=list(_pick(data, "contexts", default=[]) or []),
            ranked_docs=list(
                _pick(data, "ranked_docs", "rankedDocs", default=[]) or []
            ),
            tool_calls=list(
                _pick(data, "tool_calls", "toolCalls", default=[]) or []
            ),
            tokens=int(_pick(data, "tokens", default=0) or 0),
            cost=float(_pick(data, "cost", default=0.0) or 0.0),
            latency_ms=float(
                _pick(data, "latency_ms", "latencyMs", default=0.0) or 0.0
            ),
            error=_pick(data, "error", "errorMsg", default=None),
            extra=dict(_pick(data, "extra", default={}) or {}),
        )


@dataclass
class SampleResult:
    """单条样本的评测结果：目标输出 + 各指标分数（None 表示该指标不适用）。"""

    sample_id: str = ""
    question: str = ""
    group: str = ""
    output: TargetOutput = field(default_factory=TargetOutput)
    metrics: dict[str, float | None] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "sample_id": self.sample_id,
            "question": self.question,
            "group": self.group,
            "output": self.output.to_dict(),
            "metrics": {k: _as_float(v) for k, v in (self.metrics or {}).items()},
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> SampleResult:
        data = data or {}
        raw_out = _pick(data, "output", default={}) or {}
        output = (
            raw_out if isinstance(raw_out, TargetOutput) else TargetOutput.from_dict(raw_out)
        )
        raw_metrics = _pick(data, "metrics", default={}) or {}
        return cls(
            sample_id=str(_pick(data, "sample_id", "sampleId", "id", default="")),
            question=str(_pick(data, "question", default="") or ""),
            group=str(_pick(data, "group", default="") or ""),
            output=output,
            metrics={str(k): _as_float(v) for k, v in raw_metrics.items()},
        )


@dataclass
class ExperimentResult:
    """一次实验的完整结果：聚合指标 + 分组指标 + 逐样本明细 + 配置快照。"""

    experiment_id: str = ""
    name: str = ""
    target: str = ""
    dataset: str = ""
    dataset_version: str = ""
    metrics: dict[str, float | None] = field(default_factory=dict)
    by_group: dict[str, Any] = field(default_factory=dict)
    samples: list[SampleResult] = field(default_factory=list)
    config: dict[str, Any] = field(default_factory=dict)
    started_at: str = ""
    duration_ms: int = 0
    passed: bool | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "experiment_id": self.experiment_id,
            "name": self.name,
            "target": self.target,
            "dataset": self.dataset,
            "dataset_version": self.dataset_version,
            "metrics": {k: _as_float(v) for k, v in (self.metrics or {}).items()},
            "by_group": self.by_group,
            "samples": [s.to_dict() for s in self.samples],
            "config": self.config,
            "started_at": self.started_at,
            "duration_ms": int(self.duration_ms or 0),
            "passed": self.passed,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> ExperimentResult:
        data = data or {}
        raw_metrics = _pick(data, "metrics", default={}) or {}
        raw_samples = _pick(data, "samples", default=[]) or []
        raw_passed = _pick(data, "passed", default=None)
        return cls(
            experiment_id=str(
                _pick(data, "experiment_id", "experimentId", "id", default="")
            ),
            name=str(_pick(data, "name", default="") or ""),
            target=str(_pick(data, "target", default="") or ""),
            dataset=str(_pick(data, "dataset", default="") or ""),
            dataset_version=str(
                _pick(data, "dataset_version", "datasetVersion", default="") or ""
            ),
            metrics={str(k): _as_float(v) for k, v in raw_metrics.items()},
            by_group=dict(_pick(data, "by_group", "byGroup", default={}) or {}),
            samples=[
                s if isinstance(s, SampleResult) else SampleResult.from_dict(s)
                for s in raw_samples
            ],
            config=dict(_pick(data, "config", default={}) or {}),
            started_at=str(
                _pick(data, "started_at", "startedAt", default="") or ""
            ),
            duration_ms=int(
                _pick(data, "duration_ms", "durationMs", default=0) or 0
            ),
            passed=None if raw_passed is None else bool(raw_passed),
        )
