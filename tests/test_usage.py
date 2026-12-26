"""测试 meter_kb.usage：真实用量提取、成本核算与成本账本。

覆盖 usage_metadata / response_metadata 各形态、dict 与字符串数字、total 反推
prompt、全缺兜底、未知模型按 0 计价、CostLedger 的累加/拆分/预算/序列化。
"""

from types import SimpleNamespace

from meter_kb.cost import estimate_cost
from meter_kb.usage import CostLedger, Usage, cost_of, extract_usage

QWEN = "Qwen/Qwen2.5-72B-Instruct"


# --------------------------------------------------------------------------- #
# extract_usage：真实用量提取
# --------------------------------------------------------------------------- #
def test_extract_usage_metadata():
    message = SimpleNamespace(
        usage_metadata={
            "input_tokens": 120,
            "output_tokens": 30,
            "total_tokens": 150,
            "model_name": QWEN,
        }
    )
    usage = extract_usage(message)
    assert usage.prompt == 120
    assert usage.completion == 30
    assert usage.total == 150
    assert usage.model == QWEN
    assert usage.is_real is True


def test_extract_response_metadata_token_usage():
    message = SimpleNamespace(
        response_metadata={
            "token_usage": {
                "prompt_tokens": 200,
                "completion_tokens": 50,
                "total_tokens": 250,
            },
            "model_name": QWEN,
        }
    )
    usage = extract_usage(message)
    assert usage.prompt == 200
    assert usage.completion == 50
    assert usage.model == QWEN
    assert usage.is_real is True


def test_extract_response_metadata_usage():
    message = SimpleNamespace(
        response_metadata={
            "usage": {"prompt_tokens": 40, "completion_tokens": 10},
            "model_name": QWEN,
        }
    )
    usage = extract_usage(message)
    assert usage.prompt == 40
    assert usage.completion == 10
    assert usage.model == QWEN


def test_extract_dict_with_string_numbers():
    message = {
        "usage_metadata": {
            "input_tokens": "12",
            "output_tokens": "5",
            "total_tokens": "17",
            "model_name": QWEN,
        }
    }
    usage = extract_usage(message)
    assert usage.prompt == 12
    assert usage.completion == 5
    assert usage.total == 17
    assert usage.model == QWEN


def test_extract_total_and_completion_derives_prompt():
    message = {"response_metadata": {"token_usage": {"total_tokens": 100, "completion_tokens": 30}}}
    usage = extract_usage(message)
    assert usage.prompt == 70
    assert usage.completion == 30
    assert usage.total == 100


def test_extract_all_missing_returns_empty():
    usage = extract_usage(SimpleNamespace(usage_metadata={}, response_metadata={}))
    assert usage == Usage()
    assert usage.is_real is False

    assert extract_usage(None) == Usage()
    assert extract_usage({}) == Usage()


def test_extract_none_and_bad_values():
    message = {"response_metadata": {"token_usage": {"prompt_tokens": None, "completion_tokens": "abc"}}}
    usage = extract_usage(message)
    assert usage.prompt == 0
    assert usage.completion == 0
    assert usage.is_real is False


# --------------------------------------------------------------------------- #
# cost_of
# --------------------------------------------------------------------------- #
def test_cost_of_matches_estimate_cost():
    usage = Usage(prompt=1_000_000, completion=500_000, model=QWEN)
    # Qwen2.5-72B：输入 0.60 元/百万、输出 1.20 元/百万
    # → 0.60 * 1.0 + 1.20 * 0.5 = 1.20
    assert cost_of(usage) == estimate_cost(QWEN, 1_000_000, 500_000)
    assert cost_of(usage) == 1.20


def test_unknown_model_cost_is_zero():
    usage = Usage(prompt=100_000, completion=100_000, model="mystery-model")
    assert cost_of(usage) == 0.0
    assert estimate_cost("mystery-model", 100_000, 100_000) == 0.0


# --------------------------------------------------------------------------- #
# CostLedger
# --------------------------------------------------------------------------- #
def test_ledger_real_usage_accumulates_and_groups():
    ledger = CostLedger()
    ledger.add(Usage(prompt=1_000_000, completion=0, model=QWEN))       # 0.60
    ledger.add(Usage(prompt=0, completion=1_000_000, model=QWEN))       # 1.20
    ledger.add(Usage(prompt=1_000_000, completion=0, model="bge-m3"))   # 0.10

    assert ledger.calls == 3
    assert ledger.tokens == 3_000_000
    assert ledger.total == 1.90
    assert ledger.real_cost == 1.90
    assert ledger.estimated_cost == 0.0

    breakdown = ledger.breakdown()
    # 按 cost 降序：Qwen 1.80 在前，bge-m3 0.10 在后
    assert [row["model"] for row in breakdown] == [QWEN, "bge-m3"]
    assert breakdown[0]["calls"] == 2
    assert breakdown[0]["prompt"] == 1_000_000
    assert breakdown[0]["completion"] == 1_000_000
    assert breakdown[0]["totalTokens"] == 2_000_000
    assert breakdown[0]["cost"] == 1.80
    assert breakdown[0]["estimatedCalls"] == 0
    assert breakdown[1]["calls"] == 1


def test_ledger_fallback_estimation():
    ledger = CostLedger()
    record = ledger.add(None, fallback_prompt=300, fallback_completion=30, model=QWEN)
    # 字符 ÷3 → 100 prompt、10 completion
    assert record["prompt"] == 100
    assert record["completion"] == 10
    assert record["estimated"] is True

    assert ledger.calls == 1
    assert ledger.tokens == 110
    assert ledger.real_cost == 0.0
    assert ledger.estimated_cost > 0.0
    assert ledger.total == ledger.estimated_cost

    row = ledger.breakdown()[0]
    assert row["model"] == QWEN
    assert row["estimatedCalls"] == 1
    assert row["cost"] == round(estimate_cost(QWEN, 100, 10), 6)


def test_ledger_model_resolution_unknown():
    ledger = CostLedger()
    record = ledger.add(Usage(prompt=1, completion=1, model=""))
    assert record["model"] == "unknown"
    assert ledger.total == 0.0  # 未知模型按 0 计价


def test_ledger_budget_status():
    ledger = CostLedger()
    ledger.add(Usage(prompt=100_000, completion=0, model=QWEN))  # 0.06 元

    under = ledger.budget_status(0.5)
    assert under["exceeded"] is False
    assert under["remaining"] == 0.44
    assert under["ratio"] == 0.12

    over = ledger.budget_status(0.05)
    assert over["exceeded"] is True
    assert over["remaining"] < 0
    assert over["ratio"] == 1.2

    unlimited = ledger.budget_status(0)
    assert unlimited["exceeded"] is False
    assert unlimited["remaining"] == float("inf")
    assert unlimited["ratio"] == 0.0


def test_ledger_to_dict_shape():
    ledger = CostLedger()
    ledger.add(Usage(prompt=1_000, completion=500, model=QWEN))
    ledger.add(None, fallback_prompt=300, fallback_completion=30, model="bge-m3")

    data = ledger.to_dict()
    assert set(data) == {
        "totalCost",
        "calls",
        "totalTokens",
        "realCost",
        "estimatedCost",
        "breakdown",
    }
    assert data["calls"] == 2
    assert isinstance(data["breakdown"], list)
    for key in ("totalCost", "realCost", "estimatedCost"):
        assert data[key] == round(data[key], 6)


def test_ledger_reset():
    ledger = CostLedger()
    ledger.add(Usage(prompt=100, completion=10, model=QWEN))
    assert ledger.calls == 1
    ledger.reset()
    assert ledger.calls == 0
    assert ledger.total == 0.0
    assert ledger.tokens == 0
    assert ledger.breakdown() == []
