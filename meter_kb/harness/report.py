"""评测报告渲染：Markdown（指标表 + 分组表）、JSON、多实验对比表。

所有渲染函数都接受 ExperimentResult 或其 to_dict() 字典，方便 CLI / API 复用。
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any

from .types import ExperimentResult


def _as_dict(result: ExperimentResult | dict[str, Any]) -> dict[str, Any]:
    if isinstance(result, ExperimentResult):
        return result.to_dict()
    return dict(result or {})


def _fmt(value: Any) -> str:
    """指标值格式化：None 显示 '-'，float 保留 4 位小数。"""
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "是" if value else "否"
    try:
        return f"{float(value):.4f}"
    except (TypeError, ValueError):
        return str(value)


def _group_metrics(entry: Any) -> tuple[int | None, dict[str, Any]]:
    """兼容 by_group 两种形态：{"count", "metrics": {...}} 或直接 {metric: value}。"""
    if not isinstance(entry, dict):
        return None, {}
    if isinstance(entry.get("metrics"), dict):
        count = entry.get("count")
        return (int(count) if count is not None else None), entry["metrics"]
    return None, entry


def render_markdown(result: ExperimentResult | dict[str, Any]) -> str:
    """渲染单次实验报告：概览 + 指标表 + 分组表。"""
    data = _as_dict(result)
    lines: list[str] = []
    name = data.get("name") or "(未命名实验)"
    lines.append(f"# 评测实验：{name}")
    lines.append("")
    lines.append(f"- 实验 ID：`{data.get('experiment_id') or '-'}`")
    lines.append(f"- 目标：`{data.get('target') or '-'}`")
    dataset = data.get("dataset") or "-"
    version = data.get("dataset_version") or ""
    lines.append(f"- 数据集：`{dataset}`" + (f" (v{version})" if version else ""))
    lines.append(f"- 样本数：{len(data.get('samples') or [])}")
    lines.append(f"- 耗时：{data.get('duration_ms') or 0} ms")
    lines.append(f"- 开始时间：{data.get('started_at') or '-'}")
    passed = data.get("passed")
    lines.append(f"- 门禁：{'通过' if passed is True else ('未通过' if passed is False else '未判定')}")
    lines.append("")

    metrics = data.get("metrics") or {}
    lines.append("## 指标")
    lines.append("")
    if metrics:
        lines.append("| 指标 | 均值 |")
        lines.append("| --- | --- |")
        for k, v in metrics.items():
            lines.append(f"| {k} | {_fmt(v)} |")
    else:
        lines.append("（无指标）")
    lines.append("")

    by_group = data.get("by_group") or {}
    lines.append("## 分组指标")
    lines.append("")
    if by_group:
        metric_names: list[str] = []
        for entry in by_group.values():
            _, gm = _group_metrics(entry)
            for k in gm:
                if k not in metric_names:
                    metric_names.append(k)
        if not metric_names:
            metric_names = list(metrics.keys())
        header = ["分组", "样本数"] + metric_names
        lines.append("| " + " | ".join(header) + " |")
        lines.append("| " + " | ".join(["---"] * len(header)) + " |")
        for g, entry in by_group.items():
            count, gm = _group_metrics(entry)
            row = [str(g), str(count if count is not None else "-")]
            row.extend(_fmt(gm.get(m)) for m in metric_names)
            lines.append("| " + " | ".join(row) + " |")
    else:
        lines.append("（无分组数据）")
    lines.append("")
    return "\n".join(lines)


def render_json(result: ExperimentResult | dict[str, Any]) -> str:
    """渲染实验结果为 JSON 字符串。"""
    return json.dumps(_as_dict(result), ensure_ascii=False, indent=2)


def compare(results: Iterable[ExperimentResult | dict[str, Any]]) -> str:
    """多实验指标对比表（Markdown）。"""
    items = [_as_dict(r) for r in results]
    if not items:
        return "（无可对比的实验）\n"

    labels: list[str] = []
    for d in items:
        name = d.get("name") or "(未命名)"
        exp_id = d.get("experiment_id") or "-"
        labels.append(f"{name} (`{exp_id}`)")

    metric_names: list[str] = []
    for d in items:
        for k in (d.get("metrics") or {}):
            if k not in metric_names:
                metric_names.append(k)

    lines: list[str] = ["# 实验对比", ""]
    header = ["项目"] + labels
    lines.append("| " + " | ".join(header) + " |")
    lines.append("| " + " | ".join(["---"] * len(header)) + " |")

    def _row(label: str, getter) -> str:
        cells = [label] + [str(getter(d)) for d in items]
        return "| " + " | ".join(cells) + " |"

    lines.append(_row("目标", lambda d: d.get("target") or "-"))
    lines.append(_row("数据集", lambda d: d.get("dataset") or "-"))
    lines.append(_row("样本数", lambda d: len(d.get("samples") or [])))
    lines.append(_row("耗时(ms)", lambda d: d.get("duration_ms") or 0))
    for m in metric_names:
        lines.append(
            _row(m, lambda d, _m=m: _fmt((d.get("metrics") or {}).get(_m)))
        )
    lines.append("")
    return "\n".join(lines)
