"""评测 Harness 命令行入口（项目B ecommerce-ai）。

用法：
    python -m ecom_kb.harness.cli list-metrics
    python -m ecom_kb.harness.cli list-targets
    python -m ecom_kb.harness.cli run --dataset data/eval/datasets/ecom_golden_v1.v1.0.json \
        --target retrieval --metrics recall_at_k,mrr --concurrency 4 --save run.json
    python -m ecom_kb.harness.cli gate --metrics run.json --rules rules.json [--baseline base.json]
    python -m ecom_kb.harness.cli compare --a run_a.json --b run_b.json

退出码：0 成功 / 1 业务失败（门禁未通过、文件缺失、解析失败）/ 2 参数错误。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from . import metrics as _metrics  # noqa: F401 触发内置指标注册
from . import targets as _targets  # noqa: F401 触发内置目标注册
from .gate import evaluate_regression
from .registry import list_metrics
from .report import render_markdown
from .runner import run as run_experiment
from .targets import list_targets


def _reconfigure_stdout() -> None:
    """Windows 控制台默认编码可能不是 UTF-8，统一输出编码避免中文乱码。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001,S110
            pass


def _parse_csv(value: str | None) -> list[str] | None:
    if not value:
        return None
    items = [x.strip() for x in str(value).split(",") if x.strip()]
    return items or None


def _parse_json_arg(raw: str, label: str) -> Any:
    """解析 JSON 参数：优先按文件路径读取，否则按内联 JSON 字符串解析。"""
    text = raw
    candidate = Path(raw)
    try:
        if candidate.is_file():
            text = candidate.read_text(encoding="utf-8")
    except OSError:
        pass
    try:
        return json.loads(text)
    except ValueError as exc:
        raise ValueError(f"{label} 不是合法 JSON（可传文件路径或 JSON 字符串）：{exc}") from exc


def _load_json_file(path: str, label: str) -> Any:
    file_path = Path(path)
    if not file_path.is_file():
        raise FileNotFoundError(f"{label} 文件不存在：{file_path}")
    return json.loads(file_path.read_text(encoding="utf-8"))


def _compare_markdown(left: dict[str, Any], right: dict[str, Any]) -> str:
    """两次运行结果的指标对比表。"""
    left_metrics = left.get("metrics") or {}
    right_metrics = right.get("metrics") or {}
    names: list[str] = []
    for name in list(left_metrics) + list(right_metrics):
        if name not in names:
            names.append(name)
    lines = [
        "# 评测结果对比",
        "",
        f"- A：`{left.get('target')}` / {left.get('dataset')}",
        f"- B：`{right.get('target')}` / {right.get('dataset')}",
        "",
        "| 指标 | A | B | 差值(B-A) |",
        "| --- | --- | --- | --- |",
    ]
    for name in names:
        a_val = left_metrics.get(name)
        b_val = right_metrics.get(name)
        try:
            diff = f"{float(b_val) - float(a_val):+.4f}"
        except (TypeError, ValueError):
            diff = "-"
        lines.append(
            f"| {name} | {'-' if a_val is None else f'{float(a_val):.4f}'} "
            f"| {'-' if b_val is None else f'{float(b_val):.4f}'} | {diff} |"
        )
    lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# 子命令
# --------------------------------------------------------------------------- #
def _cmd_list_metrics(args: argparse.Namespace) -> int:
    items = list_metrics()
    if not items:
        print("暂无已注册指标。")
        return 0
    for item in items:
        print(f"{item['name']:<20} {item.get('description') or ''}")
    return 0


def _cmd_list_targets(args: argparse.Namespace) -> int:
    items = list_targets()
    if not items:
        print("暂无已注册目标。")
        return 0
    for item in items:
        print(f"{item['name']:<20} {item.get('description') or ''}")
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    try:
        result = run_experiment(
            dataset_path=args.dataset,
            target=args.target,
            metrics=_parse_csv(args.metrics),
            concurrency=args.concurrency,
        )
    except Exception as exc:  # noqa: BLE001 统一转为退出码 1
        print(f"运行失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(render_markdown(result))
    if args.save:
        out = Path(args.save)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"结果已保存：{out.resolve()}")
    return 0


def _cmd_gate(args: argparse.Namespace) -> int:
    try:
        metrics = _parse_json_arg(args.metrics, "metrics")
        rules = _parse_json_arg(args.rules, "rules")
        baseline = _parse_json_arg(args.baseline, "baseline") if args.baseline else None
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    if not isinstance(metrics, dict):
        print("metrics 必须是 JSON 对象（指标名 → 数值）", file=sys.stderr)
        return 1
    if not isinstance(rules, list):
        print("rules 必须是 JSON 数组（规则对象列表）", file=sys.stderr)
        return 1
    outcome = evaluate_regression(metrics, rules, baseline)
    print(json.dumps(outcome, ensure_ascii=False, indent=2))
    return 0 if outcome.get("passed") else 1


def _cmd_compare(args: argparse.Namespace) -> int:
    try:
        left = _load_json_file(args.a, "A 结果")
        right = _load_json_file(args.b, "B 结果")
    except (OSError, ValueError) as exc:
        print(f"读取结果失败：{exc}", file=sys.stderr)
        return 1
    print(_compare_markdown(left, right))
    return 0


# --------------------------------------------------------------------------- #
# 解析与入口
# --------------------------------------------------------------------------- #
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m ecom_kb.harness.cli",
        description="工业品电商 RAG 平台标准化评测 Harness CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="运行一次评测")
    p_run.add_argument("--dataset", required=True, help="数据集文件路径（.json / .jsonl）")
    p_run.add_argument("--target", default="retrieval", help="目标名（retrieval / rag / agent）")
    p_run.add_argument("--metrics", default=None, help="逗号分隔的指标名；缺省为全部已注册指标")
    p_run.add_argument("--concurrency", type=int, default=1, help="并发线程数（默认 1）")
    p_run.add_argument("--save", default=None, help="把结果保存为 JSON 文件")
    p_run.set_defaults(func=_cmd_run)

    p_metrics = sub.add_parser("list-metrics", help="列出已注册指标")
    p_metrics.set_defaults(func=_cmd_list_metrics)

    p_targets = sub.add_parser("list-targets", help="列出已注册目标")
    p_targets.set_defaults(func=_cmd_list_targets)

    p_gate = sub.add_parser("gate", help="回归门禁：当前指标 vs 规则 / 基线")
    p_gate.add_argument("--metrics", required=True, help="当前指标 JSON（文件路径或字符串）")
    p_gate.add_argument("--rules", required=True, help="规则 JSON 数组（文件路径或字符串）")
    p_gate.add_argument("--baseline", default=None, help="基线指标 JSON（文件路径或字符串）")
    p_gate.set_defaults(func=_cmd_gate)

    p_compare = sub.add_parser("compare", help="对比两次运行结果")
    p_compare.add_argument("--a", required=True, help="A 结果 JSON 文件")
    p_compare.add_argument("--b", required=True, help="B 结果 JSON 文件")
    p_compare.set_defaults(func=_cmd_compare)

    return parser


def main(argv: list[str] | None = None) -> int:
    _reconfigure_stdout()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
