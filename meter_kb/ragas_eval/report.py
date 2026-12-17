"""RAG 评测报告生成：把评测引擎产出的 run dict 渲染为 Markdown / HTML / JSON。

输入契约为 camelCase 的 run dict（由评测引擎生成、store 存取），字段包括
runId / dataset / mode / k / ragasVersion / createdAt / durationMs / summary /
gate / cases，详见各渲染函数。

只用标准库，不引入第三方依赖；配置从 meter_kb.config 读取并对 EVAL_* 缺失兜底。
"""

import html
import json
from datetime import datetime
from pathlib import Path

from .. import config

# config.py 可能尚未定义 EVAL_DIR， getattr 兜底保证模块随时可 import
EVAL_DIR = getattr(config, "EVAL_DIR", "data/eval")

# 指标名 → 中文标签；未收录的原样返回
METRIC_LABELS = {
    "faithfulness": "忠实度",
    "answer_relevancy": "答案相关性",
    "context_precision": "上下文精确率",
    "context_recall": "上下文召回率",
    "answer_correctness": "答案正确性",
    "citationAccuracy": "引用准确率",
    "hallucinationRate": "幻觉率",
    "bleu": "BLEU",
    "rougeL": "ROUGE-L",
}


# --------------------------------------------------------------------------- #
# 格式化工具
# --------------------------------------------------------------------------- #
def _fmt(value, digits: int = 4) -> str:
    """数值格式化：None 显示 —，浮点保留 digits 位。"""
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def _pct(value) -> str:
    """比率转百分比；None 显示 —。"""
    if value is None:
        return "—"
    try:
        return f"{float(value) * 100:.2f}%"
    except (TypeError, ValueError):
        return "—"


def _fmt_duration(ms) -> str:
    """耗时格式化：毫秒 / 秒 / 分钟。"""
    if ms is None:
        return "—"
    try:
        ms = int(ms)
    except (TypeError, ValueError):
        return str(ms)
    if ms >= 60000:
        return f"{ms / 60000:.2f} 分钟"
    if ms >= 1000:
        return f"{ms / 1000:.2f} 秒"
    return f"{ms} 毫秒"


def _short_time(value) -> str:
    """ISO 时间截取到秒，便于表格展示。"""
    s = str(value or "").strip()
    return s[:19].replace("T", " ") if s else "—"


def _e(value) -> str:
    """HTML 转义，杜绝 XSS。"""
    return html.escape("" if value is None else str(value))


# --------------------------------------------------------------------------- #
# 指标标签与评级
# --------------------------------------------------------------------------- #
def metric_label(name: str) -> str:
    """指标名映射为中文标签，未知原样返回。"""
    return METRIC_LABELS.get(name, name)


def metric_badge(name: str, value: float | None) -> str:
    """按 0.9 / 0.7 / 0.5 分档给评级：优 / 良 / 中 / 差；空值显示 —。"""
    if value is None:
        return "—"
    if value >= 0.9:
        return "优"
    if value >= 0.7:
        return "良"
    if value >= 0.5:
        return "中"
    return "差"


_BADGE_CLASS = {
    "优": "excellent",
    "良": "good",
    "中": "fair",
    "差": "poor",
    "—": "none",
}


def _badge_class(name: str, value: float | None) -> str:
    return _BADGE_CLASS[metric_badge(name, value)]


# --------------------------------------------------------------------------- #
# Markdown
# --------------------------------------------------------------------------- #
def render_markdown(run: dict) -> str:
    """生成完整 Markdown 报告：概览 / 指标均值 / 分组 / 门禁 / 失败用例。"""
    ds = run.get("dataset") or {}
    summary = run.get("summary") or {}
    gate = run.get("gate") or {}
    cases = run.get("cases") or []
    run_id = run.get("runId") or "—"
    dataset_name = ds.get("name") or "未命名数据集"
    dataset_version = ds.get("version") or "—"

    lines: list[str] = []
    lines.append(f"# RAG 评测报告：{dataset_name} v{dataset_version}")
    lines.append("")
    lines.append(f"- runId：`{run_id}`")
    lines.append(
        f"- 数据集：{dataset_name}（版本 {dataset_version}，"
        f"共 {_fmt(ds.get('caseCount', summary.get('total')))} 条）"
    )
    lines.append(
        f"- 模式：{_fmt(run.get('mode'))}（top_k={_fmt(run.get('k'))}），"
        f"ragas {_fmt(run.get('ragasVersion'))}"
    )
    lines.append(f"- 创建时间：{_fmt(run.get('createdAt'))}，耗时 {_fmt_duration(run.get('durationMs'))}")
    lines.append("")

    # ---- 概览 ----
    gate_passed = gate.get("passed")
    gate_text = "通过" if gate_passed else ("未通过" if gate_passed is not None else "—")
    lines.append("## 概览")
    lines.append("")
    lines.append("| 总量 | 通过数 | 通过率 | 耗时 | 门禁结论 |")
    lines.append("| --- | --- | --- | --- | --- |")
    lines.append(
        f"| {_fmt(summary.get('total'))} | {_fmt(summary.get('passed'))} "
        f"| {_pct(summary.get('passRate'))} | {_fmt_duration(run.get('durationMs'))} | {gate_text} |"
    )
    lines.append("")

    # ---- 指标均值 ----
    avg = summary.get("avg") or {}
    lines.append("## 指标均值")
    lines.append("")
    lines.append("| 指标 | 中文标签 | 均值 | 评级 |")
    lines.append("| --- | --- | --- | --- |")
    for name, value in avg.items():
        lines.append(f"| {name} | {metric_label(name)} | {_fmt(value)} | {metric_badge(name, value)} |")
    if not avg:
        lines.append("| — | — | — | — |")
    lines.append("")

    # ---- 分组统计 ----
    by_group = summary.get("byGroup") or {}
    lines.append("## 分组统计")
    lines.append("")
    lines.append("| 分组 | 总量 | 通过 | 通过率 | 平均召回 | 平均幻觉率 |")
    lines.append("| --- | --- | --- | --- | --- | --- |")
    for g, stat in by_group.items():
        lines.append(
            f"| {g} | {_fmt(stat.get('total'))} | {_fmt(stat.get('passed'))} "
            f"| {_pct(stat.get('passRate'))} | {_fmt(stat.get('avgRecall'))} "
            f"| {_fmt(stat.get('avgHallucination'))} |"
        )
    if not by_group:
        lines.append("| — | — | — | — | — | — |")
    lines.append("")

    # ---- 门禁明细 ----
    details = gate.get("details") or []
    violations = gate.get("violations") or []
    lines.append("## 门禁明细")
    lines.append("")
    if violations:
        lines.append(f"违规项 {len(violations)} 条：")
        lines.append("")
        for v in violations:
            lines.append(
                f"- {v.get('metric', '—')} 实际 {_fmt(v.get('actual'))}，"
                f"要求 {v.get('op')} {_fmt(v.get('threshold'))}（权重 {_fmt(v.get('weight'), 2)}）"
            )
        lines.append("")
    lines.append("| 指标 | 判定 | 阈值 | 实际 | 权重 | 结果 |")
    lines.append("| --- | --- | --- | --- | --- | --- |")
    for d in details:
        passed = d.get("passed")
        result = "通过" if passed else ("不通过" if passed is not None else "—")
        lines.append(
            f"| {d.get('metric', '—')} | {_fmt(d.get('op'))} | {_fmt(d.get('threshold'))} "
            f"| {_fmt(d.get('actual'))} | {_fmt(d.get('weight'), 2)} | {result} |"
        )
    if not details:
        lines.append("| — | — | — | — | — | — |")
    lines.append("")

    # ---- 失败用例 ----
    failed = [c for c in cases if not c.get("passed")]
    lines.append(f"## 失败用例（{len(failed)} / {len(cases)}）")
    lines.append("")
    lines.append("| # | 分组 | 问题 | 失败原因 | 错误 |")
    lines.append("| --- | --- | --- | --- | --- |")
    for i, c in enumerate(failed, start=1):
        lines.append(
            f"| {i} | {_fmt(c.get('group'))} | {_fmt(c.get('question'))} "
            f"| {_fmt(c.get('failReason'))} | {_fmt(c.get('errorMsg'))} |"
        )
    if not failed:
        lines.append("| — | — | — | — | — |")
    lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# HTML
# --------------------------------------------------------------------------- #
_HTML_STYLE = """
:root { --ink:#1f2937; --muted:#6b7280; --line:#e5e7eb; --bg:#f3f4f6;
        --ok:#16a34a; --bad:#dc2626; --excellent:#16a34a; --good:#2563eb;
        --fair:#d97706; --poor:#dc2626; }
* { box-sizing: border-box; }
body { margin:0; padding:32px; background:var(--bg); color:var(--ink);
       font-family:"Segoe UI","Microsoft YaHei",system-ui,sans-serif; line-height:1.6; }
.container { max-width:1080px; margin:0 auto; }
header { background:#1e3a8a; color:#fff; border-radius:12px; padding:24px 28px; margin-bottom:20px; }
header h1 { margin:0 0 8px; font-size:22px; }
header .meta { font-size:13px; opacity:.85; }
.cards { display:grid; grid-template-columns:repeat(auto-fit,minmax(160px,1fr)); gap:12px; margin-bottom:20px; }
.card { background:#fff; border:1px solid var(--line); border-radius:10px; padding:16px; }
.card .label { font-size:12px; color:var(--muted); }
.card .value { font-size:24px; font-weight:600; margin-top:4px; }
.banner { border-radius:10px; padding:14px 18px; margin-bottom:20px; font-weight:600; }
.banner.ok { background:#dcfce7; color:#166534; border:1px solid #86efac; }
.banner.bad { background:#fee2e2; color:#991b1b; border:1px solid #fca5a5; }
.banner ul { margin:8px 0 0; padding-left:20px; font-weight:400; font-size:13px; }
section { background:#fff; border:1px solid var(--line); border-radius:10px; padding:20px 24px; margin-bottom:20px; }
section h2 { margin:0 0 14px; font-size:17px; border-left:4px solid #1e3a8a; padding-left:10px; }
.metric { display:flex; align-items:center; gap:12px; padding:8px 0; border-bottom:1px dashed var(--line); }
.metric:last-child { border-bottom:none; }
.m-name { width:110px; font-weight:600; }
.m-key { width:170px; color:var(--muted); font-size:12px; }
.bar { flex:1; height:10px; background:#eef0f3; border-radius:6px; overflow:hidden; }
.fill { height:100%; border-radius:6px; }
.fill.excellent { background:var(--excellent); } .fill.good { background:var(--good); }
.fill.fair { background:var(--fair); } .fill.poor { background:var(--poor); }
.fill.none { background:transparent; }
.m-val { width:70px; text-align:right; font-variant-numeric:tabular-nums; }
.badge { width:44px; text-align:center; border-radius:6px; padding:2px 0; font-size:12px; color:#fff; }
.badge.excellent { background:var(--excellent); } .badge.good { background:var(--good); }
.badge.fair { background:var(--fair); } .badge.poor { background:var(--poor); }
.badge.none { background:#9ca3af; }
table { width:100%; border-collapse:collapse; font-size:13px; }
th, td { border:1px solid var(--line); padding:8px 10px; text-align:left; }
th { background:#f8fafc; }
tr:nth-child(even) td { background:#fafbfc; }
details { border:1px solid var(--line); border-radius:8px; margin-bottom:8px; padding:0 12px; }
summary { cursor:pointer; padding:10px 0; font-weight:600; }
summary .tag { font-size:12px; font-weight:400; border-radius:4px; padding:1px 6px; margin-left:8px; }
.tag.ok { background:#dcfce7; color:#166534; } .tag.bad { background:#fee2e2; color:#991b1b; }
.kv { font-size:13px; margin:6px 0; }
.kv .k { color:var(--muted); display:inline-block; min-width:96px; }
footer { text-align:center; color:var(--muted); font-size:12px; }
""".strip()


def render_html(run: dict) -> str:
    """生成自包含 HTML 报告（内联 CSS，无外部依赖）。"""
    ds = run.get("dataset") or {}
    summary = run.get("summary") or {}
    gate = run.get("gate") or {}
    cases = run.get("cases") or []
    run_id = run.get("runId") or "—"
    dataset_name = ds.get("name") or "未命名数据集"
    dataset_version = ds.get("version") or "—"
    gate_passed = gate.get("passed")

    parts: list[str] = []
    parts.append("<!DOCTYPE html>")
    parts.append('<html lang="zh-CN">')
    parts.append("<head>")
    parts.append('<meta charset="utf-8">')
    parts.append('<meta name="viewport" content="width=device-width, initial-scale=1">')
    parts.append(f"<title>RAG 评测报告：{_e(dataset_name)} v{_e(dataset_version)}</title>")
    parts.append(f"<style>{_HTML_STYLE}</style>")
    parts.append("</head>")
    parts.append("<body><div class=\"container\">")

    # 顶部标题
    parts.append("<header>")
    parts.append(f"<h1>RAG 评测报告：{_e(dataset_name)} v{_e(dataset_version)}</h1>")
    parts.append(
        f"<div class=\"meta\">runId：{_e(run_id)}　·　模式 {_e(run.get('mode'))}（top_k={_e(run.get('k'))}）"
        f"　·　ragas {_e(run.get('ragasVersion'))}　·　{_e(run.get('createdAt'))}"
        f"　·　耗时 {_e(_fmt_duration(run.get('durationMs')))}</div>"
    )
    parts.append("</header>")

    # 概览卡片
    parts.append("<div class=\"cards\">")
    cards = [
        ("用例总量", _fmt(summary.get("total"))),
        ("通过数", _fmt(summary.get("passed"))),
        ("通过率", _pct(summary.get("passRate"))),
        ("耗时", _fmt_duration(run.get("durationMs"))),
        ("门禁结论", "通过" if gate_passed else ("未通过" if gate_passed is not None else "—")),
    ]
    for label, value in cards:
        parts.append(f'<div class="card"><div class="label">{_e(label)}</div>'
                     f'<div class="value">{_e(value)}</div></div>')
    parts.append("</div>")

    # 门禁横幅
    banner_cls = "ok" if gate_passed else "bad"
    banner_text = "评测门禁通过" if gate_passed else "评测门禁未通过"
    parts.append(f'<div class="banner {banner_cls}">{_e(banner_text)}'
                 f'（门禁得分 {_e(_fmt(gate.get("score"), 2))}）')
    violations = gate.get("violations") or []
    if violations:
        parts.append("<ul>")
        for v in violations:
            parts.append(
                f"<li>{_e(v.get('metric'))}：实际 {_e(_fmt(v.get('actual')))}，"
                f"要求 {_e(v.get('op'))} {_e(_fmt(v.get('threshold')))}"
                f"（权重 {_e(_fmt(v.get('weight'), 2))}）</li>"
            )
        parts.append("</ul>")
    parts.append("</div>")

    # 指标均值（进度条）
    parts.append("<section><h2>指标均值</h2>")
    avg = summary.get("avg") or {}
    for name, value in avg.items():
        pct_width = 0.0 if value is None else min(max(float(value), 0.0), 1.0) * 100
        cls = _badge_class(name, value)
        parts.append(
            f'<div class="metric"><span class="m-name">{_e(metric_label(name))}</span>'
            f'<span class="m-key">{_e(name)}</span>'
            f'<div class="bar"><div class="fill {cls}" style="width:{pct_width:.1f}%"></div></div>'
            f'<span class="m-val">{_e(_fmt(value))}</span>'
            f'<span class="badge {cls}">{_e(metric_badge(name, value))}</span></div>'
        )
    if not avg:
        parts.append("<p>暂无指标数据。</p>")
    parts.append("</section>")

    # 分组表
    parts.append("<section><h2>分组统计</h2>")
    parts.append("<table><thead><tr><th>分组</th><th>总量</th><th>通过</th>"
                 "<th>通过率</th><th>平均召回</th><th>平均幻觉率</th></tr></thead><tbody>")
    by_group = summary.get("byGroup") or {}
    for g, stat in by_group.items():
        parts.append(
            f"<tr><td>{_e(g)}</td><td>{_e(_fmt(stat.get('total')))}</td>"
            f"<td>{_e(_fmt(stat.get('passed')))}</td><td>{_e(_pct(stat.get('passRate')))}</td>"
            f"<td>{_e(_fmt(stat.get('avgRecall')))}</td>"
            f"<td>{_e(_fmt(stat.get('avgHallucination')))}</td></tr>"
        )
    if not by_group:
        parts.append("<tr><td colspan=\"6\">暂无分组数据。</td></tr>")
    parts.append("</tbody></table></section>")

    # 门禁明细表
    parts.append("<section><h2>门禁明细</h2>")
    parts.append("<table><thead><tr><th>指标</th><th>判定</th><th>阈值</th><th>实际</th>"
                 "<th>权重</th><th>结果</th></tr></thead><tbody>")
    details = gate.get("details") or []
    for d in details:
        passed = d.get("passed")
        result = "通过" if passed else ("不通过" if passed is not None else "—")
        parts.append(
            f"<tr><td>{_e(d.get('metric'))}</td><td>{_e(d.get('op'))}</td>"
            f"<td>{_e(_fmt(d.get('threshold')))}</td><td>{_e(_fmt(d.get('actual')))}</td>"
            f"<td>{_e(_fmt(d.get('weight'), 2))}</td><td>{_e(result)}</td></tr>"
        )
    if not details:
        parts.append("<tr><td colspan=\"6\">暂无门禁明细。</td></tr>")
    parts.append("</tbody></table></section>")

    # 用例明细（可折叠）
    parts.append(f"<section><h2>用例明细（{len(cases)} 条）</h2>")
    for c in cases:
        passed = c.get("passed")
        tag_cls = "ok" if passed else "bad"
        tag_text = "通过" if passed else "未通过"
        scores = c.get("scores") or {}
        score_text = "　".join(
            f"{metric_label(k)} {_fmt(v)}" for k, v in scores.items()
        ) or "—"
        parts.append("<details><summary>"
                     f"{_e(c.get('id'))}　{_e(c.get('question'))}"
                     f"<span class=\"tag {tag_cls}\">{tag_text}</span></summary>")
        parts.append(f'<div class="kv"><span class="k">分组</span>{_e(c.get("group"))}</div>')
        parts.append(f'<div class="kv"><span class="k">期望答案</span>{_e(c.get("expectedAnswer"))}</div>')
        parts.append(f'<div class="kv"><span class="k">实际答案</span>{_e(c.get("answer"))}</div>')
        parts.append(f'<div class="kv"><span class="k">检索文档</span>{_e("、".join(c.get("rankedDocs") or []) or "—")}</div>')
        parts.append(f'<div class="kv"><span class="k">指标</span>{_e(score_text)}</div>')
        if c.get("failReason"):
            parts.append(f'<div class="kv"><span class="k">失败原因</span>{_e(c.get("failReason"))}</div>')
        if c.get("errorMsg"):
            parts.append(f'<div class="kv"><span class="k">错误</span>{_e(c.get("errorMsg"))}</div>')
        parts.append("</details>")
    if not cases:
        parts.append("<p>暂无用例数据。</p>")
    parts.append("</section>")

    parts.append(f"<footer>生成时间 {_e(datetime.now().strftime('%Y-%m-%d %H:%M:%S'))}　·　ragas {_e(run.get('ragasVersion'))}</footer>")
    parts.append("</div></body></html>")
    return "\n".join(parts)


# --------------------------------------------------------------------------- #
# JSON / 落盘
# --------------------------------------------------------------------------- #
def render_json(run: dict) -> dict:
    """返回结构化结果（浅拷贝，保持原字段不变）。"""
    return dict(run)


def write_report(run: dict, out_dir: str | Path | None = None) -> dict:
    """把 md / html / json 三份报告写到 out_dir（默认 EVAL_DIR/reports/{runId}/）。"""
    run_id = run.get("runId") or "run"
    base = Path(out_dir) if out_dir else Path(EVAL_DIR) / "reports" / run_id
    base.mkdir(parents=True, exist_ok=True)

    md_path = base / f"{run_id}.md"
    html_path = base / f"{run_id}.html"
    json_path = base / f"{run_id}.json"

    md_path.write_text(render_markdown(run), encoding="utf-8")
    html_path.write_text(render_html(run), encoding="utf-8")
    json_path.write_text(
        json.dumps(render_json(run), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return {"markdown": str(md_path), "html": str(html_path), "json": str(json_path)}


# --------------------------------------------------------------------------- #
# 趋势
# --------------------------------------------------------------------------- #
def _delta_mark(cur, prev, pct: bool = False) -> str:
    """与上一行比较，返回 ↑/↓ 与差值；无变化或空值返回空串。"""
    if cur is None or prev is None:
        return ""
    diff = float(cur) - float(prev)
    if abs(diff) < 1e-9:
        return ""
    arrow = "↑" if diff > 0 else "↓"
    if pct:
        return f" {arrow}{diff * 100:+.2f}%"
    return f" {arrow}{diff:+.4f}"


def render_trend(runs: list[dict]) -> str:
    """多个 run（按时间正序）的 Markdown 趋势表，标注相比上一行的升降。"""
    if not runs:
        return "_暂无评测记录_"

    metric_keys: list[str] = []
    for r in runs:
        for key in (r.get("summary") or {}).get("avg") or {}:
            if key not in metric_keys:
                metric_keys.append(key)

    header = ["#", "时间", "数据集", "模式", "通过率"] + metric_keys
    lines = [
        "| " + " | ".join(header) + " |",
        "|" + "|".join([" --- "] * len(header)) + "|",
    ]

    prev_avg: dict | None = None
    prev_pass_rate = None
    for i, r in enumerate(runs, start=1):
        ds = r.get("dataset") or {}
        summary = r.get("summary") or {}
        avg = summary.get("avg") or {}
        pass_rate = summary.get("passRate")

        cells = [
            str(i),
            _short_time(r.get("createdAt")),
            ds.get("name") or "—",
            r.get("mode") or "—",
            _pct(pass_rate) + _delta_mark(pass_rate, prev_pass_rate, pct=True),
        ]
        for key in metric_keys:
            value = avg.get(key)
            prev = prev_avg.get(key) if prev_avg else None
            cells.append(_fmt(value) + _delta_mark(value, prev))

        lines.append("| " + " | ".join(cells) + " |")
        prev_avg = avg
        prev_pass_rate = pass_rate

    return "\n".join(lines)
