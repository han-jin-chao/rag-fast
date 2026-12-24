"""回归门禁：按声明式规则比较当前实验与基线实验，输出通过与否 / 违规明细 / 得分。

rules 示例：
    {
      "min": {"recallAtK": 0.9},          # 当前指标不得低于阈值
      "max": {"hallucinationRate": 0.4},  # 当前指标不得高于阈值（可选）
      "max_drop": {"mrr": 0.05}           # 相对 baseline 的最大允许下降
    }

返回值：{"passed": bool, "violations": [...], "score": float}
  · violations 每项含 rule / metric / expected / actual / baseline / message
  · score = 通过规则数 / 规则总数（无规则时为 1.0）
"""

from __future__ import annotations

from typing import Any

from .types import ExperimentResult

_EPS = 1e-9


def _metrics_of(result: ExperimentResult | dict[str, Any] | None) -> dict[str, Any]:
    if result is None:
        return {}
    if isinstance(result, ExperimentResult):
        return dict(result.metrics or {})
    if isinstance(result, dict):
        return dict(result.get("metrics") or {})
    return {}


def _num(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def evaluate_regression(
    current: ExperimentResult | dict[str, Any],
    baseline: ExperimentResult | dict[str, Any] | None,
    rules: dict[str, Any] | None,
) -> dict[str, Any]:
    """按 rules 评估 current 相对 baseline 是否回归通过。"""
    cur = _metrics_of(current)
    base = _metrics_of(baseline)
    rules = rules or {}

    violations: list[dict[str, Any]] = []
    total = 0
    passed_count = 0

    # 1) 绝对下限
    for metric, threshold in (rules.get("min") or {}).items():
        limit = _num(threshold)
        if limit is None:
            continue
        total += 1
        actual = _num(cur.get(metric))
        if actual is None:
            violations.append(
                {
                    "rule": "min",
                    "metric": metric,
                    "expected": limit,
                    "actual": None,
                    "baseline": _num(base.get(metric)),
                    "message": f"指标 {metric} 缺失，无法满足 >= {limit}",
                }
            )
            continue
        if actual + _EPS < limit:
            violations.append(
                {
                    "rule": "min",
                    "metric": metric,
                    "expected": limit,
                    "actual": actual,
                    "baseline": _num(base.get(metric)),
                    "message": f"{metric}={actual} 低于下限 {limit}",
                }
            )
        else:
            passed_count += 1

    # 2) 绝对上限（如幻觉率）
    for metric, threshold in (rules.get("max") or {}).items():
        limit = _num(threshold)
        if limit is None:
            continue
        total += 1
        actual = _num(cur.get(metric))
        if actual is None:
            violations.append(
                {
                    "rule": "max",
                    "metric": metric,
                    "expected": limit,
                    "actual": None,
                    "baseline": _num(base.get(metric)),
                    "message": f"指标 {metric} 缺失，无法满足 <= {limit}",
                }
            )
            continue
        if actual - _EPS > limit:
            violations.append(
                {
                    "rule": "max",
                    "metric": metric,
                    "expected": limit,
                    "actual": actual,
                    "baseline": _num(base.get(metric)),
                    "message": f"{metric}={actual} 高于上限 {limit}",
                }
            )
        else:
            passed_count += 1

    # 3) 相对基线的最大允许下降
    for metric, allowed in (rules.get("max_drop") or {}).items():
        limit = _num(allowed)
        if limit is None:
            continue
        base_val = _num(base.get(metric))
        if base_val is None:
            # 基线没有该指标：无可比性，跳过该规则
            continue
        total += 1
        actual = _num(cur.get(metric))
        if actual is None:
            violations.append(
                {
                    "rule": "max_drop",
                    "metric": metric,
                    "expected": round(base_val - limit, 4),
                    "actual": None,
                    "baseline": base_val,
                    "message": f"指标 {metric} 缺失，基线为 {base_val}",
                }
            )
            continue
        drop = base_val - actual
        if drop - _EPS > limit:
            violations.append(
                {
                    "rule": "max_drop",
                    "metric": metric,
                    "expected": round(base_val - limit, 4),
                    "actual": actual,
                    "baseline": base_val,
                    "message": (
                        f"{metric} 相对基线下降 {round(drop, 4)}，"
                        f"超过允许的 {limit}（基线 {base_val} → 当前 {actual}）"
                    ),
                }
            )
        else:
            passed_count += 1

    score = round(passed_count / total, 4) if total else 1.0
    return {
        "passed": not violations,
        "violations": violations,
        "score": score,
    }
