"""回归：TTFT 埋点（kb_ttft_ms）必须是可调用的真实入口。

历史问题：`observe_ttft` 已实现但全仓无调用点，指标恒为 0（死指标）。
本测试验证：即使未安装 prometheus_client，调用也不会抛异常（埋点异常绝不影响业务）。
"""

from __future__ import annotations


def test_observe_ttft_does_not_raise_without_prometheus():
    from meter_kb.observability import observe_ttft

    # 未安装 prometheus_client 时内部应静默降级，不抛异常
    observe_ttft(123.4, model="unit-test-model")
    observe_ttft(0, model="")
    observe_ttft(-1.0)


def test_ttft_in_public_api():
    from meter_kb import observability

    assert "observe_ttft" in observability.__all__
