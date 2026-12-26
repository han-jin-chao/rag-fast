"""评测 Harness（项目B ecommerce-ai）：插件化指标 + 目标 + 数据集 + 门禁 + 报告 + CLI。

只依赖标准库；导入本包即完成全部内置指标与目标注册。

快捷用法：
    from ecom_kb.harness import run, evaluate_regression, list_metrics, list_targets
"""

from __future__ import annotations

from . import datasets, metrics, report, runner, targets
from .datasets import load_dataset
from .gate import evaluate_regression
from .registry import (
    MetricRegistry,
    get_metric,
    list_metrics,
    register_metric,
    registry,
)
from .report import render_markdown, write_markdown
from .runner import run
from .targets import TARGETS, Target, get_target, list_targets, register_target
from .types import EvalCase, EvalResult, MetricSpec

__all__ = [
    "TARGETS",
    "MetricRegistry",
    "MetricSpec",
    "EvalCase",
    "EvalResult",
    "Target",
    "datasets",
    "evaluate_regression",
    "get_metric",
    "get_target",
    "list_metrics",
    "list_targets",
    "load_dataset",
    "metrics",
    "register_metric",
    "register_target",
    "registry",
    "render_markdown",
    "report",
    "run",
    "runner",
    "targets",
    "write_markdown",
]
