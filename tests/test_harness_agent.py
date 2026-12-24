"""测试 Harness 的 Agent 扩展：agent_metrics 指标与 agent_target 目标/数据集。

agent 扩展模块若尚未就绪则整模块跳过；已就绪时真实校验注册、指标与脚本化轨迹。
"""

from __future__ import annotations

import pytest

pytest.importorskip("meter_kb.harness.registry")
agent_metrics = pytest.importorskip("meter_kb.harness.agent_metrics")
agent_target = pytest.importorskip("meter_kb.harness.agent_target")

from meter_kb.harness.registry import registry
from meter_kb.harness.runner import run_experiment
from meter_kb.harness.types import HarnessSample, TargetOutput


def _sample_with_tools(tools=None):
    metadata = {}
    if tools is not None:
        metadata["expected_tools"] = list(tools)
    return HarnessSample(id="a1", question="电表如何校准？", metadata=metadata)


# --------------------------------------------------------------------------- #
# agent_metrics：直接调用
# --------------------------------------------------------------------------- #
def test_agent_metrics_perfect_trajectory():
    sample = _sample_with_tools(["search_meter_kb"])
    output = TargetOutput(
        answer="ok",
        tool_calls=[{"name": "search_meter_kb", "ok": True, "latency_ms": 50}],
    )
    assert agent_metrics.toolCallAccuracy(sample, output) == 1.0
    assert agent_metrics.toolSuccessRate(sample, output) == 1.0
    assert agent_metrics.trajectorySuccess(sample, output) == 1.0
    assert agent_metrics.toolCallCount(sample, output) == 1.0


def test_agent_metrics_missing_tool_call():
    sample = _sample_with_tools(["search_meter_kb"])
    output = TargetOutput(answer="ok", tool_calls=[])
    accuracy = agent_metrics.toolCallAccuracy(sample, output)
    assert accuracy is not None and accuracy < 1.0
    assert accuracy == 0.0
    assert agent_metrics.toolSuccessRate(sample, output) is None
    assert agent_metrics.trajectorySuccess(sample, output) == 0.0


def test_agent_metrics_wrong_and_extra_tool_calls():
    sample = _sample_with_tools(["search_meter_kb"])
    wrong = TargetOutput(
        answer="ok",
        tool_calls=[{"name": "web_search", "ok": True, "latency_ms": 10}],
    )
    assert agent_metrics.toolCallAccuracy(sample, wrong) == 0.0

    extra = TargetOutput(
        answer="ok",
        tool_calls=[
            {"name": "search_meter_kb", "ok": True, "latency_ms": 50},
            {"name": "web_search", "ok": True, "latency_ms": 10},
        ],
    )
    assert agent_metrics.toolCallAccuracy(sample, extra) == pytest.approx(0.5)


def test_agent_metrics_no_expected_tools_returns_none():
    sample = _sample_with_tools()
    output = TargetOutput(answer="ok", tool_calls=[])
    assert agent_metrics.toolCallAccuracy(sample, output) is None
    # 无期望工具时轨迹成功退化为：answer 非空且无 error
    assert agent_metrics.trajectorySuccess(sample, output) == 1.0
    assert (
        agent_metrics.trajectorySuccess(
            sample, TargetOutput(answer="", error="boom")
        )
        == 0.0
    )


def test_agent_metrics_tool_failure_and_resource_fields():
    sample = _sample_with_tools(["search_meter_kb"])
    output = TargetOutput(
        answer="ok",
        tool_calls=[
            {"name": "search_meter_kb", "ok": True, "latency_ms": 50},
            {"name": "search_meter_kb", "ok": False, "latency_ms": 30},
        ],
        latency_ms=123.4,
        tokens=456,
        cost=0.0123,
    )
    assert agent_metrics.toolSuccessRate(sample, output) == pytest.approx(0.5)
    assert agent_metrics.trajectorySuccess(sample, output) == 0.0
    assert agent_metrics.toolCallCount(sample, output) == 2.0
    assert agent_metrics.latencyMs(sample, output) == pytest.approx(123.4)
    assert agent_metrics.tokenCount(sample, output) == pytest.approx(456.0)
    assert agent_metrics.cost(sample, output) == pytest.approx(0.0123)


def test_agent_metrics_registered_in_registry():
    for name in (
        "toolCallAccuracy",
        "toolSuccessRate",
        "trajectorySuccess",
        "toolCallCount",
        "latencyMs",
        "tokenCount",
        "cost",
    ):
        assert callable(registry.metric(name))
    assert registry.metric("toolCallAccuracy") is agent_metrics.toolCallAccuracy


# --------------------------------------------------------------------------- #
# agent_target：注册、数据集与脚本化目标
# --------------------------------------------------------------------------- #
def test_agent_target_and_dataset_registered():
    targets = registry.targets()
    assert "agent" in targets
    assert "agent-scripted" in targets
    assert "agent_golden_v1" in registry.datasets()


def test_agent_golden_v1_dataset_loads():
    samples = registry.load_dataset("agent_golden_v1")
    assert len(samples) >= 12
    assert all(isinstance(s, HarnessSample) for s in samples)
    assert any(s.metadata.get("expected_tools") for s in samples)
    assert all(s.id and s.question for s in samples)


def test_agent_scripted_target_returns_tool_calls():
    samples = registry.load_dataset("agent_golden_v1")
    sample = next(
        s for s in samples if s.metadata.get("expected_tools")
    )
    target = registry.build_target("agent-scripted")
    output = target.run(sample)
    assert isinstance(output, TargetOutput)
    assert output.error is None
    assert output.tool_calls
    assert output.answer
    assert {c["name"] for c in output.tool_calls} >= set(
        sample.metadata["expected_tools"]
    )


def test_agent_scripted_experiment_runs_offline():
    result = run_experiment(
        name="agent-scripted 冒烟",
        target_name="agent-scripted",
        dataset_name="agent_golden_v1",
        metric_names=["toolCallAccuracy", "toolSuccessRate", "trajectorySuccess"],
        concurrency=2,
    )
    assert len(result.samples) >= 12
    assert result.metrics["toolCallAccuracy"] == 1.0
    assert result.metrics["toolSuccessRate"] == 1.0
    assert result.metrics["trajectorySuccess"] == 1.0
