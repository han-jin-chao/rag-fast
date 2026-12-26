"""评测 Harness 命令行入口。

用法示例：
  python -m meter_kb.harness.cli run --target retrieval --dataset meter_golden_v1 \
      --metrics recallAtK,mrr --concurrency 4 --mode fast --k 5
  python -m meter_kb.harness.cli run --config harness.example.yaml
  python -m meter_kb.harness.cli list
  python -m meter_kb.harness.cli metrics
  python -m meter_kb.harness.cli targets
  python -m meter_kb.harness.cli datasets
  python -m meter_kb.harness.cli compare --ids a,b
  python -m meter_kb.harness.cli gate --run X --baseline Y [--rules '{...}']
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
from pathlib import Path
from typing import Any

from . import datasets as _datasets  # noqa: F401 触发内置数据集注册
from . import metrics as _metrics  # noqa: F401 触发内置指标注册
from . import report as _report
from . import runner as _runner
from . import targets as _targets  # noqa: F401 触发内置目标注册
from .gate import evaluate_regression
from .registry import registry
from . import attribution as _attribution

# 未显式指定 --rules 时的默认门禁：召回下限 0.5，且相对基线下降不超过 0.05
DEFAULT_GATE_RULES: dict[str, Any] = {
    "min": {"recallAtK": 0.5},
    "max_drop": {"recallAtK": 0.05, "mrr": 0.05},
}


# --------------------------------------------------------------------------- #
# 扩展模块加载
# --------------------------------------------------------------------------- #
def _ensure_imports() -> None:
    """导入核心模块后尝试加载可选的 agent 扩展（另一 agent 维护，可能暂不存在）。"""
    for mod_name in ("meter_kb.harness.agent_target", "meter_kb.harness.agent_metrics"):
        try:
            importlib.import_module(mod_name)
        except ImportError:
            pass  # 扩展尚未就绪，忽略
        except Exception as exc:  # noqa: BLE001 扩展导入失败不应阻断 CLI
            print(f"[提示] 可选扩展 {mod_name} 加载失败，已忽略：{exc}", file=sys.stderr)


def _reconfigure_stdout() -> None:
    """Windows 控制台默认编码可能不是 UTF-8，统一输出编码避免中文乱码。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001,S110
            pass


# --------------------------------------------------------------------------- #
# 工具
# --------------------------------------------------------------------------- #
def _parse_csv(value: str | None) -> list[str] | None:
    if value is None:
        return None
    items = [x.strip() for x in str(value).split(",") if x.strip()]
    return items or None


def _load_yaml_file(path: str) -> dict[str, Any] | None:
    try:
        import yaml
    except ImportError:
        print(
            "未安装 PyYAML，无法读取 --config 配置文件；"
            "请改用命令行参数（--target / --dataset / --metrics / --mode / --k 等）。",
            file=sys.stderr,
        )
        return None
    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"读取配置文件失败：{path}：{exc}", file=sys.stderr)
        return None
    if not isinstance(data, dict):
        print(f"配置文件格式非法（顶层应为映射）：{path}", file=sys.stderr)
        return None
    return data


def _filter_target_kwargs(target_name: str, kwargs: dict[str, Any]) -> dict[str, Any]:
    """按目标工厂签名过滤 kwargs，避免把 mode/k 传给不接受它们的自定义目标。"""
    params = registry.target_params(target_name)
    if params is None:
        return dict(kwargs)
    return {k: v for k, v in kwargs.items() if k in params}


def _run_and_report(
    name: str,
    target: str,
    dataset: str,
    metric_names: list[str] | None,
    target_kwargs: dict[str, Any],
    dataset_kwargs: dict[str, Any],
    concurrency: int,
    config: dict[str, Any],
    save: bool,
    out_dir: str | None,
) -> Any:
    result = _runner.run_experiment(
        name=name,
        target_name=target,
        dataset_name=dataset,
        metric_names=metric_names,
        target_kwargs=_filter_target_kwargs(target, target_kwargs),
        dataset_kwargs=dataset_kwargs,
        concurrency=concurrency,
        config=config,
    )
    print(_report.render_markdown(result))
    if save:
        path = _runner.save_result(result, dir=out_dir)
        print(f"结果已保存：{path}")
    return result


# --------------------------------------------------------------------------- #
# 子命令
# --------------------------------------------------------------------------- #
def _cmd_run(args: argparse.Namespace) -> int:
    _ensure_imports()

    if args.config:
        cfg = _load_yaml_file(args.config)
        if cfg is None:
            return 1
        experiments = cfg.get("experiments") or []
        if not isinstance(experiments, list) or not experiments:
            print("配置文件中没有 experiments 列表。", file=sys.stderr)
            return 1
        ran = 0
        for exp in experiments:
            if not isinstance(exp, dict):
                continue
            if args.name and exp.get("name") != args.name:
                continue
            target = args.target or exp.get("target")
            dataset = args.dataset or exp.get("dataset")
            if not target or not dataset:
                print(f"[跳过] 实验缺少 target/dataset：{exp}", file=sys.stderr)
                continue
            name = exp.get("name") or f"{target}-{dataset}"
            metric_names = _parse_csv(args.metrics) or exp.get("metrics")
            if isinstance(metric_names, str):
                metric_names = _parse_csv(metric_names)
            concurrency = (
                args.concurrency
                if args.concurrency is not None
                else int(exp.get("concurrency") or 4)
            )
            target_kwargs: dict[str, Any] = {"mode": "fast", "k": 5}
            target_kwargs.update(exp.get("target_kwargs") or {})
            if args.mode is not None:
                target_kwargs["mode"] = args.mode
            if args.k is not None:
                target_kwargs["k"] = args.k
            dataset_kwargs = dict(exp.get("dataset_kwargs") or {})
            if args.k is not None:
                dataset_kwargs.setdefault("k", args.k)
            try:
                _run_and_report(
                    name=name,
                    target=target,
                    dataset=dataset,
                    metric_names=metric_names,
                    target_kwargs=target_kwargs,
                    dataset_kwargs=dataset_kwargs,
                    concurrency=concurrency,
                    config={"source": "config", "config_path": str(args.config)},
                    save=not args.no_save,
                    out_dir=args.dir,
                )
            except Exception as exc:  # noqa: BLE001 单个实验失败继续其余实验
                print(f"[失败] 实验 {name}：{type(exc).__name__}: {exc}", file=sys.stderr)
                continue
            ran += 1
        if ran == 0:
            print("没有可运行的实验。", file=sys.stderr)
            return 1
        return 0

    # 单实验模式（命令行参数）
    if not args.target or not args.dataset:
        print("run 需要 --target 与 --dataset（或使用 --config 指定配置文件）。", file=sys.stderr)
        return 1
    target_kwargs: dict[str, Any] = {
        "mode": args.mode if args.mode is not None else "fast",
        "k": args.k if args.k is not None else 5,
    }
    dataset_kwargs: dict[str, Any] = {}
    if args.k is not None:
        dataset_kwargs["k"] = args.k
    name = args.name or f"{args.target}-{args.dataset}"
    try:
        _run_and_report(
            name=name,
            target=args.target,
            dataset=args.dataset,
            metric_names=_parse_csv(args.metrics),
            target_kwargs=target_kwargs,
            dataset_kwargs=dataset_kwargs,
            concurrency=args.concurrency if args.concurrency is not None else 4,
            config={"source": "cli"},
            save=not args.no_save,
            out_dir=args.dir,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"运行失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


def _cmd_list(args: argparse.Namespace) -> int:
    _ensure_imports()
    items = _runner.list_results(dir=args.dir)
    if not items:
        print(f"暂无实验记录（目录：{_runner.runs_dir(args.dir)}）")
        return 0
    print(f"{'experiment_id':<14} {'name':<28} {'target':<10} {'dataset':<18} {'样本':>4} {'耗时ms':>7}  关键指标")
    for it in items:
        metrics = it.get("metrics") or {}
        brief = ", ".join(
            f"{k}={v}" for k, v in metrics.items() if v is not None and k in ("recallAtK", "mrr", "bleu", "rougeL")
        )
        print(
            f"{it['experiment_id']:<14} {it['name'][:28]:<28} {it['target']:<10} "
            f"{it['dataset'][:18]:<18} {it['sample_count']:>4} {it['duration_ms']:>7}  {brief}"
        )
    return 0


def _cmd_metrics(args: argparse.Namespace) -> int:
    _ensure_imports()
    items = registry.metrics()
    if not items:
        print("暂无已注册指标。")
        return 0
    for name, spec in items.items():
        print(f"{name:<20} {spec.get('description') or ''}")
    return 0


def _cmd_targets(args: argparse.Namespace) -> int:
    _ensure_imports()
    items = registry.targets()
    if not items:
        print("暂无已注册目标。")
        return 0
    for name, spec in items.items():
        print(f"{name:<20} {spec.get('description') or ''}")
    return 0


def _cmd_datasets(args: argparse.Namespace) -> int:
    _ensure_imports()
    items = registry.datasets()
    if not items:
        print("暂无已注册数据集。")
        return 0
    for name, spec in items.items():
        print(f"{name:<20} {spec.get('description') or ''}")
    return 0


def _cmd_compare(args: argparse.Namespace) -> int:
    _ensure_imports()
    ids = _parse_csv(args.ids) or []
    if len(ids) < 2:
        print("compare 需要至少两个实验 ID：--ids a,b[,c...]", file=sys.stderr)
        return 1
    results = []
    for exp_id in ids:
        try:
            results.append(_runner.load_result(exp_id, dir=args.dir))
        except FileNotFoundError as exc:
            print(str(exc), file=sys.stderr)
            return 1
    print(_report.compare(results))
    return 0


def _parse_rules(raw: str | None) -> dict[str, Any]:
    if not raw:
        return dict(DEFAULT_GATE_RULES)
    p = Path(raw)
    text = p.read_text(encoding="utf-8") if p.exists() and p.is_file() else raw
    try:
        data = json.loads(text)
    except ValueError:
        try:
            import yaml

            data = yaml.safe_load(text)
        except Exception as exc:
            raise ValueError(f"无法解析门禁规则：{raw}：{exc}") from exc
    if not isinstance(data, dict):
        raise TypeError("门禁规则必须是 JSON/YAML 对象，如 {\"min\": {\"recallAtK\": 0.9}}")
    return data


def _cmd_gate(args: argparse.Namespace) -> int:
    _ensure_imports()
    try:
        current = _runner.load_result(args.run, dir=args.dir)
        baseline = _runner.load_result(args.baseline, dir=args.dir)
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    try:
        rules = _parse_rules(args.rules)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    outcome = evaluate_regression(current, baseline, rules)
    print(json.dumps(outcome, ensure_ascii=False, indent=2))
    return 0 if outcome.get("passed") else 1


def _cmd_attribution(args: argparse.Namespace) -> int:
    """失败归因：复用 attribution 模块的 CLI 参数解析。"""
    argv = ["--run", args.run] if args.run else ["--all"]
    if args.dir:
        argv += ["--dir", args.dir]
    if args.out:
        argv += ["--out", args.out]
    if args.json_out:
        argv += ["--json-out", args.json_out]
    return _attribution.main(argv)


# --------------------------------------------------------------------------- #
# 解析与入口
# --------------------------------------------------------------------------- #
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m meter_kb.harness.cli",
        description="电表知识库 RAG 平台标准化评测 Harness CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="运行一次评测实验")
    p_run.add_argument("--name", default=None, help="实验名称（默认 {target}-{dataset}）")
    p_run.add_argument("--target", default=None, help="目标名（如 retrieval / rag）")
    p_run.add_argument("--dataset", default=None, help="数据集名（如 meter_golden_v1）")
    p_run.add_argument("--metrics", default=None, help="逗号分隔的指标名列表，默认全部已注册指标")
    p_run.add_argument("--concurrency", type=int, default=None, help="并发线程数（默认 4）")
    p_run.add_argument("--mode", default=None, help="检索模式（fast / deep，默认 fast）")
    p_run.add_argument("--k", type=int, default=None, help="评测 top-k（默认 5）")
    p_run.add_argument("--config", default=None, help="声明式实验配置文件（如 harness.example.yaml）")
    p_run.add_argument("--dir", default=None, help="结果保存目录（默认 data/harness/runs）")
    p_run.add_argument("--no-save", action="store_true", help="不保存结果到磁盘")
    p_run.set_defaults(func=_cmd_run)

    p_list = sub.add_parser("list", help="列出历史实验结果")
    p_list.add_argument("--dir", default=None, help="结果目录")
    p_list.set_defaults(func=_cmd_list)

    p_metrics = sub.add_parser("metrics", help="列出已注册指标")
    p_metrics.set_defaults(func=_cmd_metrics)

    p_targets = sub.add_parser("targets", help="列出已注册目标")
    p_targets.set_defaults(func=_cmd_targets)

    p_datasets = sub.add_parser("datasets", help="列出已注册数据集")
    p_datasets.set_defaults(func=_cmd_datasets)

    p_compare = sub.add_parser("compare", help="对比多个实验")
    p_compare.add_argument("--ids", required=True, help="逗号分隔的实验 ID")
    p_compare.add_argument("--dir", default=None, help="结果目录")
    p_compare.set_defaults(func=_cmd_compare)

    p_gate = sub.add_parser("gate", help="回归门禁：当前实验 vs 基线实验")
    p_gate.add_argument("--run", required=True, help="当前实验 ID")
    p_gate.add_argument("--baseline", required=True, help="基线实验 ID")
    p_gate.add_argument(
        "--rules",
        default=None,
        help="门禁规则 JSON 字符串或文件路径；缺省为 {min:{recallAtK:0.5}, max_drop:{recallAtK:0.05, mrr:0.05}}",
    )
    p_gate.add_argument("--dir", default=None, help="结果目录")
    p_gate.set_defaults(func=_cmd_gate)

    p_attr = sub.add_parser("attribution", help="失败归因：定位不达标样本的链路阶段")
    attr_group = p_attr.add_mutually_exclusive_group(required=True)
    attr_group.add_argument("--run", help="单个实验 ID")
    attr_group.add_argument("--all", action="store_true", help="目录下全部实验")
    p_attr.add_argument("--dir", default=None, help="结果目录（默认 data/harness/runs）")
    p_attr.add_argument("--out", default=None, help="Markdown 报告输出路径")
    p_attr.add_argument("--json-out", default=None, help="JSON 汇总输出路径")
    p_attr.set_defaults(func=_cmd_attribution)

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
