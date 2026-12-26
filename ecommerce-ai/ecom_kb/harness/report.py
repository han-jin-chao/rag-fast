"""评测报告渲染：Markdown（概览 + 指标表 + 分组表 + 门禁违规明细）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any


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


def render_markdown(result: dict[str, Any]) -> str:
    """渲染评测结果报告（指标表 + 分组表 + 违规明细）。"""
    data = result or {}
    lines: list[str] = []
    lines.append(f"# 评测报告：{data.get('target') or '(未知目标)'}")
    lines.append("")
    lines.append(f"- 数据集：`{data.get('dataset') or '-'}`")
    lines.append(f"- 目标：`{data.get('target') or '-'}`")
    lines.append(f"- 样本数：{data.get('case_count', len(data.get('results') or []))}")
    lines.append(f"- 失败样本：{data.get('error_count', 0)}")
    lines.append(f"- 耗时：{data.get('duration_ms') or 0} ms")
    lines.append(f"- 并发：{data.get('concurrency') or 1}")
    passed = data.get("passed")
    gate_text = "未判定" if passed is None else ("通过" if passed else "未通过")
    lines.append(f"- 门禁：{gate_text}")
    lines.append("")

    metrics = data.get("metrics") or {}
    lines.append("## 指标")
    lines.append("")
    if metrics:
        lines.append("| 指标 | 均值 |")
        lines.append("| --- | --- |")
        for name, value in metrics.items():
            lines.append(f"| {name} | {_fmt(value)} |")
    else:
        lines.append("（无指标）")
    lines.append("")

    by_group = data.get("by_group") or {}
    lines.append("## 分组指标")
    lines.append("")
    if by_group:
        metric_names: list[str] = []
        for entry in by_group.values():
            for key in (entry.get("metrics") or {}) if isinstance(entry, dict) else {}:
                if key not in metric_names:
                    metric_names.append(key)
        header = ["分组", "样本数"] + metric_names
        lines.append("| " + " | ".join(header) + " |")
        lines.append("| " + " | ".join(["---"] * len(header)) + " |")
        for group, entry in by_group.items():
            entry = entry if isinstance(entry, dict) else {}
            row = [str(group), str(entry.get("count", "-"))]
            group_metrics = entry.get("metrics") or {}
            row.extend(_fmt(group_metrics.get(name)) for name in metric_names)
            lines.append("| " + " | ".join(row) + " |")
    else:
        lines.append("（无分组数据）")
    lines.append("")

    violations = data.get("violations") or []
    lines.append("## 门禁违规明细")
    lines.append("")
    if violations:
        lines.append("| 规则 | 指标 | 期望 | 实际 | 基线 | 说明 |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for item in violations:
            lines.append(
                "| "
                + " | ".join(
                    [
                        str(item.get("rule", "")),
                        str(item.get("metric", "")),
                        _fmt(item.get("expected")),
                        _fmt(item.get("actual")),
                        _fmt(item.get("baseline")),
                        str(item.get("message", "")).replace("|", "/"),
                    ]
                )
                + " |"
            )
    else:
        lines.append("（无违规）")
    lines.append("")
    return "\n".join(lines)


def write_markdown(result: dict[str, Any], out_path: str | Path) -> Path:
    """把报告写入 Markdown 文件，返回文件路径。"""
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_markdown(result), encoding="utf-8")
    return path
