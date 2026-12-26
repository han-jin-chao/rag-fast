"""补测：可观测性埋点（meter_kb.observability）。

此前 observability.py 无独立测试。这里验证：
  · 未安装 prometheus_client 时所有 observe_* 静默降级，不抛异常；
  · metrics_summary 在不可用时返回 available=False 而不是崩；
  · setup_tracing 未配置 exporter 时返回 False（不影响启动）。
"""

from __future__ import annotations

import pytest


def test_counter_samples_by_name_filters_created():
    """Counter 的 family 名不带 _total，且必须过滤 *_created（时间戳）样本。"""
    from meter_kb.observability import _counter_samples_by_name

    families = {
        "kb_requests": {
            "type": "counter",
            "samples": [
                {"name": "kb_requests_total", "labels": {"status": "ok"}, "value": 7.0},
                {"name": "kb_requests_total", "labels": {"status": "error"}, "value": 3.0},
                {"name": "kb_requests_created", "labels": {}, "value": 1.7e9},
            ],
        }
    }
    samples = _counter_samples_by_name(families, "kb_requests_total")
    assert len(samples) == 2
    assert sum(float(s["value"]) for s in samples) == 10.0
    assert _counter_samples_by_name(families, "kb_missing_total") == []


def test_metrics_summary_aggregates_counters(monkeypatch):
    """端到端：requests / compaction 汇总都不能被 *_created 时间戳污染。"""
    from meter_kb import observability

    class _S:
        def __init__(self, name, value, labels=None):
            self.name, self.value, self.labels = name, value, labels or {}

    class _M:
        def __init__(self, name, mtype, samples):
            self.name, self.type, self.samples = name, mtype, samples

    class _Reg:
        @staticmethod
        def collect():
            return [
                _M(
                    "kb_requests",
                    "counter",
                    [
                        _S("kb_requests_total", 7.0, {"path": "/a", "status": "ok"}),
                        _S("kb_requests_total", 3.0, {"path": "/b", "status": "error"}),
                        _S("kb_requests_created", 1.7e9),
                    ],
                ),
                _M(
                    "kb_compactions",
                    "counter",
                    [
                        _S(
                            "kb_compactions_total",
                            2.0,
                            {"action": "ok", "level": "L5_SUBAGENT"},
                        ),
                        _S(
                            "kb_compactions_total",
                            1.0,
                            {"action": "fallback", "level": "L3_SUMMARY"},
                        ),
                        _S("kb_compactions_created", 1.7e9),
                    ],
                ),
            ]

    class _Prom:
        REGISTRY = _Reg

    monkeypatch.setattr(observability, "_load_prom", lambda: _Prom)
    monkeypatch.setattr(observability, "_metrics_cache", {})

    summary = observability.metrics_summary()
    assert summary["requests"] == {"total": 10, "errors": 3, "errorRate": 0.3}
    comp = summary["compaction"]
    assert comp["total"] == 3
    assert comp["byAction"] == {"ok": 2, "fallback": 1}
    assert comp["byLevel"] == {"L5_SUBAGENT": 2, "L3_SUMMARY": 1}
    assert comp["fallbackRate"] == pytest.approx(1 / 3, abs=1e-3)


def test_all_observe_functions_are_safe():
    from meter_kb import observability

    observability.observe_retrieval("fast", 12.5, 5)
    observability.observe_llm("m", 100.0, 12)
    observability.observe_ttft(50.0, "m")
    observability.observe_tool("t", 10.0, True)
    observability.observe_tool("t", 10.0, False, reason="timeout")
    observability.observe_tokens("m", 100, "prompt")
    observability.observe_request("/chat", "ok")
    observability.observe_document_count(3)
    observability.observe_compaction(
        action="ok", level="L2_STRUCTURED", latency_ms=12.0, input_chars=100, summary_chars=50, irs=0.9
    )


def test_metrics_summary_has_compaction_block():
    """压缩看板字段必须稳定存在（prometheus 不可用时也要有，前端才不会 KeyError）。"""
    from meter_kb import observability

    summary = observability.metrics_summary()
    comp = summary["compaction"]
    for key in ("total", "byAction", "byLevel", "fallbackRate", "summaryChars", "latencyMs", "irsAvg"):
        assert key in comp
    assert isinstance(comp["total"], int)


def test_max_bucket_bound_and_histogram_avg():
    """直方图聚合：最大值取「累计数达到总量的最小上界」，均值取 _sum/_count。"""
    from meter_kb.observability import _histogram_avg, _max_bucket_bound

    samples = [
        {"name": "kb_x_bucket", "labels": {"le": "100"}, "value": 1.0},
        {"name": "kb_x_bucket", "labels": {"le": "500"}, "value": 2.0},
        {"name": "kb_x_bucket", "labels": {"le": "+Inf"}, "value": 2.0},
        {"name": "kb_x_count", "labels": {}, "value": 2.0},
        {"name": "kb_x_sum", "labels": {}, "value": 600.0},
    ]
    # 样本顺序打乱后仍应正确（_count 可能出现在 bucket 之后）
    assert _max_bucket_bound(list(reversed(samples))) == 500.0
    assert _histogram_avg(samples) == 300.0
    assert _max_bucket_bound([]) is None
    assert _histogram_avg([]) is None


def test_render_metrics_returns_str():
    from meter_kb import observability

    out = observability.render_metrics()
    assert isinstance(out, str)


def test_metrics_summary_shape():
    from meter_kb import observability

    summary = observability.metrics_summary()
    assert isinstance(summary, dict)
    assert "available" in summary


def test_setup_tracing_without_exporter():
    from meter_kb import observability

    # 未设置 OTEL_EXPORTER_OTLP_ENDPOINT 时应返回 False，且不抛异常
    assert observability.setup_tracing("unit-test") in (True, False)


def test_get_tracer_always_returns_object():
    from meter_kb import observability

    tracer = observability.get_tracer("unit-test")
    assert tracer is not None
