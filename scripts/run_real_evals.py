"""真实 LLM / 真实索引的 harness 评测入口。

harness CLI 默认不创建索引，retrieval/rag/agent 会降级到 BM25/抽取式；
本脚本先 setup_llm/setup_embed/create_or_load_index，再把 index 注入 target，
确保检索走 Milvus 混合检索、生成走真实 LLM。

用法（容器内，工作目录 /app）：
    python scripts/run_real_evals.py --targets retrieval,rag --datasets meter_golden_v2 \
        --mode deep --k 15 --name-prefix real-v2
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (str(ROOT), "/app"):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from meter_kb import create_or_load_index, setup_embed, setup_llm  # noqa: E402
from meter_kb.harness import registry  # noqa: E402
from meter_kb.harness.report import render_markdown  # noqa: E402
from meter_kb.harness.runner import run_experiment, save_result  # noqa: E402

INDEX_TARGETS = {"retrieval", "rag", "agent"}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--targets", required=True, help="逗号分隔：retrieval,rag,agent,guard,loop")
    parser.add_argument("--datasets", required=True, help="逗号分隔的数据集名")
    parser.add_argument("--mode", default="deep", choices=["fast", "deep"])
    parser.add_argument("--k", type=int, default=15)
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--name-prefix", default="real")
    parser.add_argument("--reports-dir", default="data/harness/reports")
    args = parser.parse_args()

    setup_llm()
    setup_embed()
    index = create_or_load_index()
    for mod_name in ("meter_kb.harness.agent_target", "meter_kb.harness.agent_metrics"):
        try:
            importlib.import_module(mod_name)
        except Exception:  # noqa: BLE001
            pass

    reports_dir = Path(args.reports_dir)
    reports_dir.mkdir(parents=True, exist_ok=True)
    summary: list[dict] = []

    for target in [t.strip() for t in args.targets.split(",") if t.strip()]:
        for dataset in [d.strip() for d in args.datasets.split(",") if d.strip()]:
            name = f"{args.name_prefix}-{target}-{dataset}"
            target_kwargs: dict = {"mode": args.mode, "k": args.k}
            if target in INDEX_TARGETS:
                target_kwargs["index"] = index
            print(f"\n=== 运行 {name} ===", flush=True)
            result = run_experiment(
                name=name,
                target_name=target,
                dataset_name=dataset,
                target_kwargs=target_kwargs,
                concurrency=args.concurrency,
                config={
                    "source": "run_real_evals",
                    "mode": args.mode,
                    "k": args.k,
                    "real_index": True,
                    "real_llm": target in INDEX_TARGETS,
                },
            )
            # 索引对象不可 JSON 序列化：配置快照里只保留类型名
            target_kwargs_snapshot = result.config.get("target_kwargs") or {}
            result.config["target_kwargs"] = {
                k: (v if isinstance(v, (str, int, float, bool, list, dict, type(None))) else type(v).__name__)
                for k, v in target_kwargs_snapshot.items()
            }
            saved = save_result(result)
            md = render_markdown(result)
            exp_id = result.experiment_id
            (reports_dir / f"{exp_id}.md").write_text(md, encoding="utf-8")
            summary.append(
                {
                    "experiment_id": exp_id,
                    "name": name,
                    "target": target,
                    "dataset": dataset,
                    "metrics": result.metrics,
                    "by_group": result.by_group,
                    "duration_ms": result.duration_ms,
                    "json": str(saved),
                    "md": str(reports_dir / f"{exp_id}.md"),
                }
            )
            print(f"结果：{saved}", flush=True)

    summary_path = reports_dir / "summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n汇总：{summary_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
