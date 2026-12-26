"""回归门禁：按声明式规则比较当前指标与基线，输出通过与否 / 违规明细。

规则三类（rules 为列表，每项一个规则对象）：
    {"metric": "recall_at_k", "min": 0.5}        # 绝对下限
    {"metric": "hallucination_rate", "max": 0.1} # 绝对上限
    {"metric": "mrr", "max_drop": 0.05}          # 相对基线的最大允许下降

返回 ``{"passed": bool, "violations": [...], "score": float}``：
  · violations 每项含 rule / metric / expected / actual / baseline / message；
  · score = 通过规则数 / 规则总数（无规则时为 1.0）。
"""

from __future__ import annotations

from typing import Any

_EPS = 1e-9


def _num(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _violation(
    rule: str, metric: str, expected: Any, actual: Any, baseline: Any, message: str
) -> dict[str, Any]:
    return {
        "rule": rule,
        "metric": metric,
        "expected": expected,
        "actual": actual,
        "baseline": baseline,
        "message": message,
    }


def evaluate_regression(
    metrics: dict[str, Any],
    rules: list[dict[str, Any]],
    baseline: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """按 rules 评估 metrics 是否回归通过。"""
    current = metrics or {}
    base = baseline or {}
    violations: list[dict[str, Any]] = []
    total = 0
    passed_count = 0

    for rule in rules or []:
        if not isinstance(rule, dict):
            continue
        metric = str(rule.get("metric") or "").strip()
        if not metric:
            continue
        actual = _num(current.get(metric))

        if "min" in rule:
            limit = _num(rule.get("min"))
            if limit is None:
                continue
            total += 1
            if actual is None:
                violations.append(
                    _violation(
                        "min", metric, limit, None, _num(base.get(metric)),
                        f"指标 {metric} 缺失，无法满足 >= {limit}",
                    )
                )
            elif actual + _EPS < limit:
                violations.append(
                    _violation(
                        "min", metric, limit, actual, _num(base.get(metric)),
                        f"{metric}={actual} 低于下限 {limit}",
                    )
                )
            else:
                passed_count += 1

        if "max" in rule:
            limit = _num(rule.get("max"))
            if limit is None:
                continue
            total += 1
            if actual is None:
                violations.append(
                    _violation(
                        "max", metric, limit, None, _num(base.get(metric)),
                        f"指标 {metric} 缺失，无法满足 <= {limit}",
                    )
                )
            elif actual - _EPS > limit:
                violations.append(
                    _violation(
                        "max", metric, limit, actual, _num(base.get(metric)),
                        f"{metric}={actual} 高于上限 {limit}",
                    )
                )
            else:
                passed_count += 1

        if "max_drop" in rule:
            limit = _num(rule.get("max_drop"))
            if limit is None:
                continue
            base_value = _num(base.get(metric))
            if base_value is None:
                # 无基线值则该规则无可比性，跳过（不计入总数）
                continue
            total += 1
            if actual is None:
                violations.append(
                    _violation(
                        "max_drop", metric, round(base_value - limit, 4), None, base_value,
                        f"指标 {metric} 缺失，基线为 {base_value}",
                    )
                )
                continue
            drop = base_value - actual
            if drop - _EPS > limit:
                violations.append(
                    _violation(
                        "max_drop", metric, round(base_value - limit, 4), actual, base_value,
                        f"{metric} 相对基线下降 {round(drop, 4)}，超过允许的 {limit}"
                        f"（基线 {base_value} → 当前 {actual}）",
                    )
                )
            else:
                passed_count += 1

    score = round(passed_count / total, 4) if total else 1.0
    return {"passed": not violations, "violations": violations, "score": score}
