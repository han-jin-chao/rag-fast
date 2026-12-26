"""测试 meter_kb.context_compressor 的预算收口（L0 分支曾完全忽略 budget）。

覆盖：
  · L0 分支必须同时满足 original <= budget；
  · 任意 budget >= 0 时 len(result.text) <= budget；budget == 0 返回空串；
  · 默认预算下短文本仍走 L0_RAW（不破坏原行为）；
  · budget 足够时含 Markdown 表格的输入仍保留表格行（不误伤 L2）。

所有落盘写入通过 monkeypatch CACHE_DIR 到 tmp_path 隔离，不污染真实 data/ 目录。
"""

from __future__ import annotations

import pytest

cc = pytest.importorskip("meter_kb.context_compressor")

from meter_kb.context_compressor import (  # noqa: E402
    CompressionLevel,
    compress_tool_output,
)


@pytest.fixture(autouse=True)
def _isolate_cache(tmp_path, monkeypatch):
    """把缓存目录指向 tmp_path，隔离所有落盘写入。"""
    monkeypatch.setattr(cc, "CACHE_DIR", str(tmp_path / "tool_cache"))


def test_l0_respects_small_budget():
    """用例 1：超长输入 + 小预算，返回长度必须 <= budget。"""
    res = compress_tool_output("x" * 10000, budget=100)
    assert len(res.text) <= 100


def test_budget_zero_returns_empty():
    """用例 2：budget=0 必须返回空串且 within_budget 为 True。"""
    res = compress_tool_output("x" * 5000, budget=0)
    assert res.text == ""
    assert res.within_budget is True


def test_short_text_small_budget():
    """用例 3：短文本但预算很小，返回长度必须 <= budget。"""
    res = compress_tool_output("hello world " * 100, budget=20)
    assert len(res.text) <= 20


def test_default_budget_short_text_stays_l0():
    """用例 4：默认预算下短文本仍走 L0_RAW，原行为不被破坏。"""
    res = compress_tool_output("短文本")
    assert res.level is CompressionLevel.L0_RAW
    assert res.text == "短文本"
    assert res.within_budget is True


def test_markdown_table_survives_with_enough_budget():
    """用例 5：budget 足够时，含 Markdown 表格的输入仍保留表格行（不误伤 L2）。"""
    md = (
        "# 电能表检定报告\n\n"
        "| 表号 | 误差 | 结论 |\n| --- | --- | --- |\n| A001 | 0.2% | 合格 |\n\n"
        + "检定说明段落内容。" * 400
    )
    res = compress_tool_output(md, kind="md", budget=2000, allow_cache=False)
    assert res.level is CompressionLevel.L2_STRUCTURED
    assert "表号" in res.text
    assert "误差" in res.text
    assert len(res.text) <= 2000
