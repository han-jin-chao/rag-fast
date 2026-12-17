"""RAGAS 评测外围模块：数据集 / 历史存储 / 质量门禁。

只用标准库实现，配置统一来自 meter_kb.config（EVAL_* 与 RAGAS 段），
config 尚未补充配置时按 getattr 兜底，保证模块随时可导入。
"""

from . import dataset, gate, store
from .dataset import (
    EvalCase,
    EvalDataset,
    cases_from_dataset,
    dataset_from_cases,
    list_datasets,
    load_dataset,
    load_dataset_by_id,
    save_dataset,
    slugify,
    to_ragas_samples,
)
from .gate import DEFAULT_RULES, evaluate_gate, resolve_rules
from .store import (
    compare_runs,
    get_run,
    latest_run,
    list_runs,
    prune_runs,
    save_run,
    upsert_dataset_meta,
)

__all__ = [
    "dataset",
    "store",
    "gate",
    "EvalCase",
    "EvalDataset",
    "load_dataset",
    "save_dataset",
    "list_datasets",
    "load_dataset_by_id",
    "dataset_from_cases",
    "cases_from_dataset",
    "to_ragas_samples",
    "slugify",
    "DEFAULT_RULES",
    "resolve_rules",
    "evaluate_gate",
    "save_run",
    "list_runs",
    "get_run",
    "latest_run",
    "compare_runs",
    "upsert_dataset_meta",
    "prune_runs",
]
