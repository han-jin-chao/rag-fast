"""参数微调基准：扫描可调参数对结果的影响，输出可复现的表格 / CSV / JSON。

不依赖 Milvus / LLM / Redis，全部走真实代码路径。用途：

  · 压缩预算 budget 给多少，既守住上下文又不丢关键信息；
  · 检索节点 token 预算给多少，能保留几个块；
  · RPM / TPM 给多少，20 个请求能过几个；
  · 循环守卫 max_steps 给多少，重复动作第几步被拦。

用法：

  python benchmark/tune_params.py                 # 控制台表格 + 写 benchmark/results
  python benchmark/tune_params.py --no-write      # 只打印
  python benchmark/tune_params.py --sections quota_rpm,loop_guard

退出码：0 成功；1 参数或执行异常。
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
if not (ROOT / "meter_kb").exists():
    ROOT = Path("/app")
sys.path.insert(0, str(ROOT))

from meter_kb.context_compressor import compress_tool_output  # noqa: E402
from meter_kb.loop_guard import LoopGuard  # noqa: E402
from meter_kb.quotas.policy import QuotaPolicy  # noqa: E402
from meter_kb.quotas.window import SlidingWindowCounter  # noqa: E402
from meter_kb.token_meter.trim import trim_nodes  # noqa: E402

SAMPLE_RAW = "\n".join(
    [
        "# 电表误差检定记录",
        "",
        "| 表号 | 准确度等级 | 误差(%) |",
        "| --- | --- | --- |",
        *[f"| DDS{i:04d} | 1.0 | {0.01 * i:.2f} |" for i in range(30)],
        "",
        "检定结论：被检表在参比条件下基本误差符合规程要求，接线正确，脉冲常数与铭牌一致。" * 12,
    ]
)


def scan_compressor() -> list[dict]:
    rows = []
    for budget in (0, 200, 500, 1000, 2000, 4000):
        result = compress_tool_output(SAMPLE_RAW, budget=budget, allow_cache=False)
        rows.append(
            {
                "section": "compressor",
                "param": f"budget={budget}",
                "budget": budget,
                "level": result.level.name,
                "chars": result.compressed_chars,
                "ratio": round(result.ratio, 3),
                "within_budget": result.within_budget,
            }
        )
    return rows


def scan_trim() -> list[dict]:
    nodes = [SimpleNamespace(text=f"检索块{i}：" + "电表接线与误差分析。" * 40) for i in range(10)]
    rows = []
    for budget in (0, 50, 100, 500, 1000, 2000):
        result = trim_nodes(nodes, budget=budget)
        rows.append(
            {
                "section": "trim",
                "param": f"budget={budget}",
                "budget": budget,
                "kept": result["kept"],
                "dropped": result["dropped"],
                "tokens": result["tokens"],
            }
        )
    return rows


def _policy(**overrides) -> QuotaPolicy:
    kwargs = dict(
        rpm_per_user=10**9,
        tpm_per_user=10**9,
        concurrency_per_user=10**9,
        alert_ratio=0.8,
        over_quota_action="reject",
        degrade_model="",
        window_s=60.0,
        counter=SlidingWindowCounter(),
        period_usage=None,
    )
    kwargs.update(overrides)
    return QuotaPolicy(**kwargs)


def scan_quota_rpm() -> list[dict]:
    rows = []
    for limit in (1, 2, 5, 10):
        policy = _policy(rpm_per_user=limit)
        allowed = rejected = 0
        for _ in range(20):
            decision = policy.evaluate(user_id="u1", est_tokens=10, model="", in_flight=0)
            if decision.action == "reject":
                rejected += 1
            else:
                allowed += 1
        rows.append(
            {
                "section": "quota_rpm",
                "param": f"rpm_per_user={limit}",
                "limit": limit,
                "requests": 20,
                "allowed": allowed,
                "rejected": rejected,
                "pass_rate": round(allowed / 20, 3),
            }
        )
    return rows


def scan_quota_tpm() -> list[dict]:
    rows = []
    for limit in (100, 300, 1000, 3000):
        policy = _policy(tpm_per_user=limit)
        allowed = rejected = 0
        for _ in range(10):
            decision = policy.evaluate(user_id="u1", est_tokens=300, model="", in_flight=0)
            if decision.action == "reject":
                rejected += 1
            else:
                allowed += 1
        rows.append(
            {
                "section": "quota_tpm",
                "param": f"tpm_per_user={limit}",
                "limit": limit,
                "requests": 10,
                "est_tokens": 300,
                "allowed": allowed,
                "rejected": rejected,
                "pass_rate": round(allowed / 10, 3),
            }
        )
    return rows


def scan_loop_guard() -> list[dict]:
    rows = []
    for max_steps in (2, 4, 8):
        guard = LoopGuard(
            max_steps=max_steps,
            max_same_tool=99,
            max_same_args=99,
            timeout_s=9999,
        )
        guard.start()
        first = None
        for step in range(1, 21):
            signal = guard.observe(
                step,
                tool=f"tool_{step}",
                args={"step": step},
                output_text=f"output-{step}",
            )
            if signal is not None and first is None:
                first = signal
        rows.append(
            {
                "section": "loop_guard",
                "param": f"max_steps={max_steps}",
                "max_steps": max_steps,
                "first_signal_step": getattr(first, "step", None),
                "first_signal_kind": getattr(first, "kind", None),
                "should_abort": guard.should_abort(first) if first is not None else False,
            }
        )
    return rows


SCANS = {
    "compressor": scan_compressor,
    "trim": scan_trim,
    "quota_rpm": scan_quota_rpm,
    "quota_tpm": scan_quota_tpm,
    "loop_guard": scan_loop_guard,
}


def _render(rows: list[dict]) -> str:
    lines = []
    for section in SCANS:
        subset = [r for r in rows if r["section"] == section]
        if not subset:
            continue
        keys = [k for k in subset[0] if k not in ("section", "param")]
        lines.append(f"\n### {section}\n")
        lines.append("| " + " | ".join(keys) + " |")
        lines.append("|" + "|".join(["---"] * len(keys)) + "|")
        for row in subset:
            lines.append("| " + " | ".join(str(row.get(k, "")) for k in keys) + " |")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="参数微调基准")
    parser.add_argument(
        "--sections",
        default=",".join(SCANS),
        help=f"要跑的扫描项，逗号分隔，可选：{', '.join(SCANS)}",
    )
    parser.add_argument("--out-dir", default=str(ROOT / "benchmark" / "results"))
    parser.add_argument("--no-write", action="store_true", help="只打印，不落盘")
    args = parser.parse_args(argv)

    selected = [s.strip() for s in args.sections.split(",") if s.strip()]
    unknown = [s for s in selected if s not in SCANS]
    if unknown:
        print(f"未知扫描项：{', '.join(unknown)}；可选：{', '.join(SCANS)}", file=sys.stderr)
        return 1

    rows: list[dict] = []
    for name in selected:
        rows.extend(SCANS[name]())

    print(_render(rows))

    if args.no_write:
        return 0

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    csv_path = out_dir / f"tune_params_{stamp}.csv"
    json_path = out_dir / f"tune_params_{stamp}.json"

    fieldnames = []
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    json_path.write_text(
        json.dumps(
            {"generated_at": stamp, "sections": selected, "rows": rows},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"\nCSV: {csv_path}")
    print(f"JSON: {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
