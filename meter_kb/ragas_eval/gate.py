"""质量门禁：按指标阈值判定一次评测是否可发布。

规则用 operator 模块比对（不 eval）；score 为通过项权重占比，
任一规则违规或没有规则即判不通过。配置覆盖来自 config.RAGAS["gate"]。
"""

from __future__ import annotations

import operator

from .. import config as _config


DEFAULT_RULES = {
    "faithfulness": {"op": ">=", "threshold": 0.70, "weight": 1.0},
    "answer_relevancy": {"op": ">=", "threshold": 0.70, "weight": 1.0},
    "context_precision": {"op": ">=", "threshold": 0.60, "weight": 1.0},
    "context_recall": {"op": ">=", "threshold": 0.60, "weight": 1.0},
    "answer_correctness": {"op": ">=", "threshold": 0.60, "weight": 1.0},
    "hallucinationRate": {"op": "<=", "threshold": 0.40, "weight": 1.0},
}

# 离线评测（RAGAS LLM 指标不可用）时的门禁规则：只看检索与离线生成指标
OFFLINE_RULES = {
    "recallAtK": {"op": ">=", "threshold": 0.70, "weight": 1.0},
    "mrr": {"op": ">=", "threshold": 0.50, "weight": 0.5},
    "hallucinationRate": {"op": "<=", "threshold": 0.40, "weight": 1.0},
    "citationAccuracy": {"op": ">=", "threshold": 0.70, "weight": 0.5},
}

_OPS = {
    ">=": operator.ge,
    ">": operator.gt,
    "<=": operator.le,
    "<": operator.lt,
    "==": operator.eq,
}


def _config_gate() -> dict:
    """读取 config.RAGAS["gate"]，缺失时返回空字典。"""
    ragas = getattr(_config, "RAGAS", None) or {}
    return ragas.get("gate") or {}


def resolve_rules(config_rules: dict | None = None) -> dict:
    """合并默认规则与配置覆盖（同指标覆盖 op/threshold/weight），返回完整规则集。"""
    rules = {name: dict(rule) for name, rule in DEFAULT_RULES.items()}
    overrides = config_rules if config_rules is not None else _config_gate()
    for name, rule in (overrides or {}).items():
        merged = rules.get(name, {"op": ">=", "threshold": 0.0, "weight": 1.0})
        merged.update({k: rule[k] for k in ("op", "threshold", "weight") if k in rule})
        rules[name] = merged
    return rules


def evaluate_gate(avg_metrics: dict, rules: dict | None = None, use_offline: bool = False) -> dict:
    """按规则逐项判定均值指标。

    返回 {passed, score, violations, details}：
    · score = 通过项权重和 / 总权重和（保留 4 位）；
    · passed = 无违规且至少 1 条规则；
    · 指标缺失（actual=None）即判不通过，并记入 violations。
    · use_offline=True 时只用离线规则（RAGAS 指标不可用的降级场景）。
    """
    resolved = dict(OFFLINE_RULES) if use_offline else resolve_rules(rules)
    total_weight = 0.0
    passed_weight = 0.0
    violations: list[dict] = []
    details: list[dict] = []

    for metric, rule in resolved.items():
        op = rule.get("op")
        threshold = rule.get("threshold")
        weight = float(rule.get("weight", 1.0))
        actual = (avg_metrics or {}).get(metric)

        func = _OPS.get(op)
        ok = False
        if func is not None and actual is not None:
            try:
                ok = bool(func(float(actual), float(threshold)))
            except (TypeError, ValueError):
                ok = False

        total_weight += weight
        if ok:
            passed_weight += weight

        details.append(
            {
                "metric": metric,
                "op": op,
                "threshold": threshold,
                "actual": actual,
                "passed": ok,
                "weight": weight,
            }
        )
        if not ok:
            violations.append(
                {
                    "metric": metric,
                    "op": op,
                    "threshold": threshold,
                    "actual": actual,
                    "weight": weight,
                }
            )

    score = round(passed_weight / total_weight, 4) if total_weight else 0.0
    passed = not violations and len(resolved) >= 1
    return {"passed": passed, "score": score, "violations": violations, "details": details}
