"""ecom_kb.eval：LLM 评测子包。

提供数据集加载、检索/生成指标、聚合与报告落盘能力，供 service/routers/eval.py 调用。

用法（独立运行）：
    from ecom_kb.eval.dataset import load_dataset
    from ecom_kb.eval.runner import run_eval
    from ecom_kb.eval.report import write_reports
    from ecom_kb.index import create_or_load_index
    ds = load_dataset("ecom_golden_v1")
    result = run_eval(ds, create_or_load_index(), mode="deep", k=5)
    write_reports(result)
"""

from .dataset import EvalCase, EvalDataset, list_datasets, load_dataset
from .report import list_reports, render_markdown, write_reports
from .runner import EvalRunner, bleu_score, retrieval_metrics, rouge_l, run_eval

__all__ = [
    "EvalCase",
    "EvalDataset",
    "load_dataset",
    "list_datasets",
    "EvalRunner",
    "run_eval",
    "retrieval_metrics",
    "bleu_score",
    "rouge_l",
    "render_markdown",
    "write_reports",
    "list_reports",
]