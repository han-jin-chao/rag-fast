"""评测 Harness 核心包：插件化 + 声明式 + 可回归的标准化评测框架。

只依赖标准库；agent 扩展（agent_target / agent_metrics）由其他模块提供，
本包不主动导入，避免对未就绪模块产生硬依赖。

快捷用法：
    from meter_kb.harness import registry, run_experiment, HarnessSample
"""

from __future__ import annotations

from . import datasets, metrics, report, runner, targets
from .gate import evaluate_regression

# 越权防护 / 死循环检测评测扩展（guard / loop 目标与指标）：导入即自动注册。
# 依赖 meter_kb.guardrails 与 meter_kb.loop_guard（均纯标准库），导入失败不阻断核心包。
try:  # pragma: no cover - 可选扩展
    from . import guard_metrics, guard_targets  # noqa: F401
except Exception:  # noqa: BLE001
    pass
from .registry import Registry, registry
from .report import compare, render_json, render_markdown
from .runner import list_results, load_result, run_experiment, save_result
from .types import ExperimentResult, HarnessSample, SampleResult, TargetOutput

__all__ = [
    "ExperimentResult",
    # 数据契约
    "HarnessSample",
    "Registry",
    "SampleResult",
    "TargetOutput",
    "compare",
    "datasets",
    "evaluate_regression",
    "list_results",
    "load_result",
    # 子模块
    "metrics",
    # 注册表
    "registry",
    "render_json",
    # 报告与门禁
    "render_markdown",
    "report",
    # 执行与持久化
    "run_experiment",
    "runner",
    "save_result",
    "targets",
]
