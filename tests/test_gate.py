"""测试 ragas_eval.gate 的质量门禁判定。

覆盖 resolve_rules 的默认规则合并 / 配置覆盖，以及 evaluate_gate 的
通过率、权重得分、缺失指标、非法操作符与空规则边界。
"""

import pytest

import meter_kb.config as config
from meter_kb.ragas_eval import gate


def test_resolve_rules_returns_defaults_copy():
    rules = gate.resolve_rules({})
    assert set(rules) == set(gate.DEFAULT_RULES)
    # 返回的是副本，修改不影响默认规则
    rules["faithfulness"]["threshold"] = 0.0
    assert gate.DEFAULT_RULES["faithfulness"]["threshold"] == 0.70


def test_resolve_rules_merges_override_and_adds_unknown_metric():
    rules = gate.resolve_rules(
        {
            "faithfulness": {"threshold": 0.9, "weight": 2.0},
            "custom_metric": {"op": ">", "threshold": 0.5},
        }
    )
    assert rules["faithfulness"]["threshold"] == 0.9
    assert rules["faithfulness"]["weight"] == 2.0
    assert rules["faithfulness"]["op"] == ">="
    assert rules["custom_metric"] == {"op": ">", "threshold": 0.5, "weight": 1.0}


def test_resolve_rules_reads_config_gate(monkeypatch):
    monkeypatch.setitem(config.RAGAS, "gate", {"faithfulness": {"threshold": 0.99}})
    rules = gate.resolve_rules()
    assert rules["faithfulness"]["threshold"] == 0.99
    assert rules["answer_relevancy"]["threshold"] == 0.70


def test_evaluate_gate_all_pass():
    avg = {
        "faithfulness": 0.9,
        "answer_relevancy": 0.8,
        "context_precision": 0.7,
        "context_recall": 0.7,
        "answer_correctness": 0.7,
        "hallucinationRate": 0.1,
    }
    result = gate.evaluate_gate(avg)
    assert result["passed"] is True
    assert result["score"] == 1.0
    assert result["violations"] == []
    assert len(result["details"]) == 6
    assert result["details"][0]["metric"] == "faithfulness"


def test_evaluate_gate_one_violation_reduces_score():
    avg = {
        "faithfulness": 0.1,
        "answer_relevancy": 0.8,
        "context_precision": 0.7,
        "context_recall": 0.7,
        "answer_correctness": 0.7,
        "hallucinationRate": 0.1,
    }
    result = gate.evaluate_gate(avg)
    assert result["passed"] is False
    assert result["score"] == pytest.approx(5 / 6, abs=1e-4)
    assert [v["metric"] for v in result["violations"]] == ["faithfulness"]


def test_evaluate_gate_missing_metric_fails():
    result = gate.evaluate_gate({"faithfulness": 0.9})
    assert result["passed"] is False
    missing = {v["metric"] for v in result["violations"]}
    assert "answer_relevancy" in missing
    assert result["score"] == pytest.approx(1 / 6, abs=1e-4)


def test_evaluate_gate_weighted_score(monkeypatch):
    monkeypatch.setattr(gate, "DEFAULT_RULES", {})
    rules = {
        "a": {"op": ">=", "threshold": 1.0, "weight": 3.0},
        "b": {"op": "<=", "threshold": 0.2, "weight": 1.0},
    }
    result = gate.evaluate_gate({"a": 0.5, "b": 0.1}, rules)
    assert result["passed"] is False
    assert result["score"] == 0.25
    assert result["details"][0]["weight"] == 3.0


@pytest.mark.parametrize(
    "op,threshold,actual,expected",
    [
        (">=", 0.7, 0.7, True),
        (">", 0.7, 0.7, False),
        ("<=", 0.4, 0.4, True),
        ("<", 0.4, 0.4, False),
        ("==", 0.5, 0.5, True),
    ],
)
def test_operator_boundaries(monkeypatch, op, threshold, actual, expected):
    monkeypatch.setattr(gate, "DEFAULT_RULES", {})
    result = gate.evaluate_gate({"m": actual}, {"m": {"op": op, "threshold": threshold}})
    assert result["details"][0]["passed"] is expected


def test_invalid_operator_and_non_numeric_actual_fail(monkeypatch):
    monkeypatch.setattr(
        gate, "DEFAULT_RULES", {"m": {"op": "~~", "threshold": 0.5, "weight": 1.0}}
    )
    result = gate.evaluate_gate({"m": 0.9})
    assert result["passed"] is False
    assert result["details"][0]["passed"] is False

    monkeypatch.setattr(gate, "DEFAULT_RULES", {})
    result = gate.evaluate_gate(
        {"m": "not-a-number"}, {"m": {"op": ">=", "threshold": 0.5}}
    )
    assert result["passed"] is False


def test_no_rules_never_passes(monkeypatch):
    monkeypatch.setattr(gate, "DEFAULT_RULES", {})
    result = gate.evaluate_gate({"m": 1.0}, {})
    assert result == {"passed": False, "score": 0.0, "violations": [], "details": []}