"""ecom_kb.observability 离线测试（不依赖 prometheus_client / OTLP 端点）。

覆盖：
  · no-op 降级：prometheus_client 缺失时 observe_* / get_metrics / metrics_summary 不抛异常；
  · 直方图数学：_histogram_quantile 线性插值与边界、_merge_histograms 合并；
  · instrument_tool 装饰器：成功计数、异常计数并原样抛出、保留函数元信息；
  · tracing 降级：未初始化时 get_tracer / trace_span 走 no-op 实现；
  · install_metrics_middleware：starlette 缺失时原样返回 app。

不连接任何外部服务，不写真实指标端点。
"""

from __future__ import annotations

import pytest

import ecom_kb.observability as obs


@pytest.fixture
def no_prometheus(monkeypatch):
    """把指标字典置为 no-op（{}），模拟 prometheus_client 不可用。"""
    monkeypatch.setattr(obs, "_METRICS", {})
    monkeypatch.setattr(obs, "_PROM_READY", False)


# ---------------------------- no-op 降级 ---------------------------- #
def test_observe_functions_are_noop_without_prometheus(no_prometheus):
    obs.observe_retrieval("fast", 0.01, 5)
    obs.observe_llm_call("m", 1.2, 10, 20)
    obs.observe_ttft(0.3)
    obs.observe_tool_call("query_product")
    obs.observe_tool_failure("query_product")
    obs.observe_http_request("/api/x", 200)
    obs.observe_http_request("/api/x", 500)
    obs.observe_catalog(products=3, materials=2)
    assert obs.get_metrics().startswith(b"# observability")


def test_metrics_summary_without_prometheus(no_prometheus):
    summary = obs.metrics_summary()
    assert summary["prometheusAvailable"] is False
    assert summary["prometheus_available"] is False
    assert summary["requests"] == {"total": 0, "errors": 0, "errorRate": 0.0}
    assert summary["ttft"]["count"] == 0
    assert summary["uptimeSeconds"] >= 0


def test_observe_http_request_ignores_bad_status(no_prometheus):
    # 非数字 status 不应抛异常（走 int() 失败分支）
    obs.observe_http_request("/api/x", "abc")


def test_sum_samples_without_metrics(no_prometheus):
    assert obs._sum_samples("http_requests", "_total") == 0.0


# ---------------------------- 直方图数学 ---------------------------- #
def test_histogram_quantile_linear_interpolation():
    buckets = [{"le": 1.0, "count": 5}, {"le": 2.0, "count": 10}, {"le": None, "count": 10}]
    # rank = 0.5 * 10 = 5 → 落在第一个桶，插值到 1.0
    assert obs._histogram_quantile(buckets, 0.5) == pytest.approx(1.0)
    # rank = 0.9 * 10 = 9 → 落在第二个桶
    assert obs._histogram_quantile(buckets, 0.9) == pytest.approx(1.8)


def test_histogram_quantile_edges():
    assert obs._histogram_quantile([], 0.5) == 0.0
    assert obs._histogram_quantile([{"le": 1.0, "count": 0}], 0.5) == 0.0
    # 全部落在 +Inf 桶：返回上一个有限 le
    assert obs._histogram_quantile([{"le": 1.0, "count": 0}, {"le": None, "count": 4}], 0.5) == 1.0
    # rank 落在与前一桶计数相同的桶：直接返回该 le（避免除零）
    assert obs._histogram_quantile([{"le": 2.0, "count": 1}, {"le": 3.0, "count": 3}], 1.0) == 3.0
    # rank 落在两桶之间：线性插值
    assert obs._histogram_quantile([{"le": 2.0, "count": 1}, {"le": 3.0, "count": 3}], 0.5) == 2.25


def test_merge_histograms():
    merged = obs._merge_histograms({
        "a": {"count": 2, "sum": 4.0, "buckets": [{"le": 1.0, "count": 1}, {"le": None, "count": 2}]},
        "b": {"count": 2, "sum": 6.0, "buckets": [{"le": 1.0, "count": 2}, {"le": None, "count": 2}]},
    })
    assert merged["count"] == 4
    assert merged["sum"] == 10.0
    assert merged["avg"] == 2.5
    assert merged["p50"] >= 0.0
    assert obs._merge_histograms({})["count"] == 0


def test_parse_histogram_from_fake_metric():
    class _Sample:
        def __init__(self, name, labels, value):
            self.name, self.labels, self.value = name, labels, value

    class _Family:
        def __init__(self, samples):
            self.samples = samples

    class _Metric:
        def collect(self):
            return [
                _Family([
                    _Sample("h_bucket", {"mode": "fast", "le": "1.0"}, 2),
                    _Sample("h_bucket", {"mode": "fast", "le": "+Inf"}, 3),
                    _Sample("h_count", {"mode": "fast"}, 3),
                    _Sample("h_sum", {"mode": "fast"}, 1.5),
                ])
            ]

    groups = obs._parse_histogram(_Metric())
    g = groups["mode=fast"]
    assert g["count"] == 3
    assert g["sum"] == 1.5
    assert g["avg"] == 0.5
    assert g["buckets"][-1]["le"] is None
    assert g["buckets"][-1]["leLabel"] == "+Inf"


# ---------------------------- instrument_tool ---------------------------- #
def test_instrument_tool_success_and_failure(no_prometheus):
    @obs.instrument_tool("demo")
    def ok(x):
        """文档串。"""
        return x * 2

    @obs.instrument_tool("demo")
    def bad():
        raise ValueError("boom")

    assert ok(3) == 6
    assert ok.__name__ == "ok" and ok.__doc__ == "文档串。"
    with pytest.raises(ValueError):
        bad()


# ---------------------------- tracing 降级 ---------------------------- #
def test_get_tracer_noop_when_not_initialized(monkeypatch):
    monkeypatch.setattr(obs, "_TRACER_PROVIDER", None)
    tracer = obs.get_tracer()
    assert isinstance(tracer, obs._NoopTracer)
    span = tracer.start_as_current_span("x")
    assert span.set_attribute("k", "v") is span
    assert span.add_event("e") is None


def test_trace_span_noop_context(monkeypatch):
    monkeypatch.setattr(obs, "_TRACER_PROVIDER", None)
    with obs.trace_span("retrieve", mode="fast") as span:
        assert isinstance(span, obs._NoopSpan)


def test_noop_span_exit_returns_false():
    assert obs._NoopSpan().__exit__(None, None, None) is False
    assert obs._NoopSpan().set_status("ok") is None


# ---------------------------- 中间件降级 ---------------------------- #
def test_install_metrics_middleware_returns_app_when_starlette_missing(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name.startswith("starlette"):
            raise ImportError("no starlette")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    sentinel = object()
    assert obs.install_metrics_middleware(sentinel) is sentinel


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-v"]))