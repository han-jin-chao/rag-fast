"""LangGraph Node/Edge 演示的可执行断言（面试题 Q1）。

本地测试环境没有安装 langgraph，用例会整体 skip；容器内（langgraph 1.3.3）可真实执行：
  docker compose exec -T ai-service python -X utf8 meter_kb/multiagent/graph_demo.py
"""

from __future__ import annotations

import pytest

try:  # 其它测试会注入最小 langgraph 替身，这里必须确认是真实实现
    from langgraph.types import Command, RetryPolicy, Send  # noqa: F401
except ImportError:
    pytest.skip("测试环境未安装 langgraph（容器内可真实执行）", allow_module_level=True)

from meter_kb.multiagent import graph_demo  # noqa: E402


def test_three_edges():
    result = graph_demo.demo_three_edges()
    assert result["ok"]
    assert result["fast"]["trace"] == ["plan", "fast"]
    assert result["slow"]["trace"] == ["plan", "slow"]


def test_router_without_fallback_raises():
    result = graph_demo.demo_router_fallback()
    assert result["ok"]
    assert "KeyError" in result["error"]
    assert result["fallback_trace"] == ["plan", "slow"]


def test_command_handoff_loops_back():
    result = graph_demo.demo_command_handoff()
    assert result["ok"]
    assert result["rounds"] == 2


def test_send_fanout_is_parallel():
    result = graph_demo.demo_send_fanout()
    assert result["ok"]
    # 3 个 0.25s 的任务并行，总耗时应接近 0.25s 而不是 0.75s
    assert result["elapsed_s"] < 0.6


def test_reducer_pitfall():
    result = graph_demo.demo_reducer_pitfall()
    assert result["ok"]
    assert result["sequential_len"] == 1  # 无 reducer：后写覆盖先写
    assert result["with_reducer_len"] == 2  # add_messages：两条都保留
    assert "InvalidUpdateError" in result["parallel_error"]  # 并行写直接报错


def test_subgraph_and_retry_policy():
    result = graph_demo.demo_node_forms()
    assert result["ok"]
    assert result["default_retry"]["attempts"] == 1  # 默认只重试连接类错误
    assert result["explicit_retry"]["attempts"] == 3  # retry_on=RuntimeError 才重试
