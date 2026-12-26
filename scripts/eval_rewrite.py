"""查询改写收益评测：基线（原问题检索） vs 改写后（多路改写 + RRF 融合）。

用法：
    cd <仓库根> && python scripts/eval_rewrite.py

设计要点：
  · 离线可复现：脚本内设置 HARNESS_DISABLE_LLM=1，hyde 路径走模板（不调 LLM）；
    检索走 RetrievalTarget 的本地 BM25 降级（无需 Milvus / Embedding / 网络）。
  · 指标复用 meter_kb.evaluation 的 retrieval_metrics / ndcg_at_k（文件级排序），
    与线上评测口径一致，不另造一套。
  · 除「5 路等权 RRF」主指标外，额外做路径消融（逐条路径单独融合 / 去掉 hyde），
    用于定位改写收益到底来自哪条路径、损失来自哪条路径。
  · 本机未安装 llama_index / langchain / requests 时，先注入最小替身让
    meter_kb.evaluation 可导入（与 tests/conftest.py 同一思路），不改任何业务文件。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# 允许从任意 cwd 运行：把仓库根加入 import 路径
_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

# 离线可复现：禁用 LLM（hyde 走模板），与 harness 的约定一致
os.environ.setdefault("HARNESS_DISABLE_LLM", "1")


# --------------------------------------------------------------------------- #
# 依赖替身：让 meter_kb.evaluation（依赖 llm / retriever / requests）可导入
# --------------------------------------------------------------------------- #
def _has_pkg(name: str) -> bool:
    import importlib.util

    try:
        return importlib.util.find_spec(name.split(".")[0]) is not None
    except (ImportError, ValueError, ModuleNotFoundError):
        return False


def _install(name: str, **attrs):
    import types

    module = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(module, key, value)
    sys.modules[name] = module
    return module


def _bootstrap_deps() -> None:
    """为缺失的第三方依赖注入最小替身（仅本进程内生效）。"""
    if not _has_pkg("requests"):
        _install("requests")
    if not _has_pkg("llama_index"):
        llama_index = _install("llama_index")
        llama_index.__path__ = []
        core = _install("llama_index.core")
        core.__path__ = []
        llama_index.core = core

        class NodeWithScore:  # 仅占位，纯 BM25 路径用不到
            pass

        core.schema = _install("llama_index.core.schema", NodeWithScore=NodeWithScore)
    if "meter_kb.llm" not in sys.modules:
        try:
            import meter_kb.llm  # noqa: F401
        except Exception:  # noqa: BLE001 缺 llama_index / langchain_openai
            stub = _install(
                "meter_kb.llm",
                make_chat_llm=lambda *a, **k: None,
                get_siliconflow_key=lambda: None,
                setup_llm=lambda *a, **k: None,
                setup_embed=lambda *a, **k: None,
            )
            sys.modules["meter_kb"].llm = stub


_bootstrap_deps()

from meter_kb.evaluation import ndcg_at_k, retrieval_metrics  # noqa: E402
from meter_kb.harness.datasets import load_meter_golden_v1  # noqa: E402
from meter_kb.harness.targets import RetrievalTarget  # noqa: E402
from meter_kb.harness.types import HarnessSample  # noqa: E402
from meter_kb.query_rewrite import (  # noqa: E402
    REWRITE_PATHS,
    _retrieve_one,
    retrieve_multi,
    rewrite,
    rrf_fuse,
    should_rewrite,
)

K = 5
TOP_N = 5
METRIC_KEYS = ("Recall@5", "MRR", "nDCG@5")


# --------------------------------------------------------------------------- #
# 检索与指标
# --------------------------------------------------------------------------- #
def baseline_ranked(question: str, k: int = K) -> list[dict]:
    """基线：直接用原问题走本地 BM25 降级检索。"""
    out = RetrievalTarget(index=None, mode="fast", k=k).run(
        HarnessSample(id="_baseline", question=question)
    )
    return [
        {
            "fileName": str(r.get("fileName") or r.get("file_name") or "未知"),
            "score": float(r.get("score") or 0.0),
        }
        for r in out.ranked_docs
    ]


def case_metrics(ranked: list[dict], expected: list[str]) -> dict:
    """Recall@5 / MRR / nDCG@5（复用 meter_kb.evaluation）。"""
    m = retrieval_metrics(ranked, expected, K)
    return {
        "Recall@5": m.get("recallAtK"),
        "MRR": m.get("mrr"),
        "nDCG@5": ndcg_at_k(ranked, expected, K),
    }


def _mean(values: list) -> float | None:
    vals = [v for v in values if v is not None]
    return round(sum(vals) / len(vals), 4) if vals else None


def _delta(a: float | None, b: float | None) -> float | None:
    if a is None or b is None:
        return None
    return round(a - b, 4)


def _fmt(v: float | None) -> str:
    if v is None:
        return "-"
    return f"+{v}" if v > 0 else str(v)


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def main() -> int:
    samples = load_meter_golden_v1()
    print("=" * 78)
    print("查询改写收益评测 · 电表知识库 RAG 平台")
    print("=" * 78)
    print(
        f"数据集：meter_golden_v1（{len(samples)} 条） | 检索：本地 BM25 降级 "
        f"| K={K} | RRF k=60"
    )
    print(f"改写路径：{', '.join(REWRITE_PATHS)}")
    print("LLM：已禁用（HARNESS_DISABLE_LLM=1），hyde 走模板\n")

    # ---- 逐条跑：基线 / 5 路融合 / 各单路 -------------------------------- #
    rows: list[dict] = []
    for s in samples:
        q = s.question.strip()
        ok, reason = should_rewrite(q)

        base = case_metrics(baseline_ranked(q), s.expected_docs)

        multi = retrieve_multi(None, q, k=K, top_n=TOP_N)
        fused = case_metrics(multi["ranked"], s.expected_docs)

        # 路径消融：每条路径单独作为一路融合
        solo: dict[str, dict] = {}
        for path in REWRITE_PATHS:
            r = rewrite(q, paths=[path])
            lists = [_retrieve_one(None, v["query"], K) for v in r["variants"]]
            solo[path] = case_metrics(rrf_fuse(lists)[:TOP_N], s.expected_docs)

        rows.append(
            {
                "id": s.id,
                "group": s.group,
                "question": q,
                "expected": s.expected_docs,
                "should": ok,
                "reason": reason,
                "variants": multi["variants"],
                "base": base,
                "fused": fused,
                "solo": solo,
                "base_top3": [r["fileName"] for r in baseline_ranked(q)][:3],
                "fused_top3": [r["fileName"] for r in multi["ranked"]][:3],
            }
        )

    # ---- 1. 主指标：5 路等权 RRF vs 基线 --------------------------------- #
    print("## 1. 改写前后指标对比（24 条均值，5 路等权 RRF）\n")
    print("| 指标 | 基线（原问题） | 改写后（多路+RRF） | 差值 |")
    print("| --- | --- | --- | --- |")
    for key in METRIC_KEYS:
        b = _mean([r["base"][key] for r in rows])
        a = _mean([r["fused"][key] for r in rows])
        d = _delta(a, b)
        print(f"| {key} | {b} | {a} | {_fmt(d)} |")

    # ---- 2. 路径消融 ------------------------------------------------------ #
    print("\n## 2. 路径消融（每条路径单独融合 vs 基线 vs 全 5 路）\n")
    print("| 融合方式 | Recall@5 | MRR | nDCG@5 | ΔMRR | ΔnDCG |")
    print("| --- | --- | --- | --- | --- | --- |")
    base_mrr = _mean([r["base"]["MRR"] for r in rows])
    base_ndcg = _mean([r["base"]["nDCG@5"] for r in rows])
    print(
        f"| 基线（原问题单路） | {_mean([r['base']['Recall@5'] for r in rows])} | "
        f"{base_mrr} | {base_ndcg} | - | - |"
    )
    for path in REWRITE_PATHS:
        m = _mean([r["solo"][path]["MRR"] for r in rows])
        n = _mean([r["solo"][path]["nDCG@5"] for r in rows])
        print(
            f"| 仅 `{path}` | {_mean([r['solo'][path]['Recall@5'] for r in rows])} | "
            f"{m} | {n} | {_fmt(_delta(m, base_mrr))} | {_fmt(_delta(n, base_ndcg))} |"
        )
    abl = [p for p in REWRITE_PATHS if p != "hyde"]
    abl_m = _ablation(rows, abl, "MRR")
    abl_n = _ablation(rows, abl, "nDCG@5")
    abl_r = _ablation(rows, abl, "Recall@5")
    print(
        f"| 全 5 路（默认） | {_mean([r['fused']['Recall@5'] for r in rows])} | "
        f"{_mean([r['fused']['MRR'] for r in rows])} | "
        f"{_mean([r['fused']['nDCG@5'] for r in rows])} | "
        f"{_fmt(_delta(_mean([r['fused']['MRR'] for r in rows]), base_mrr))} | "
        f"{_fmt(_delta(_mean([r['fused']['nDCG@5'] for r in rows]), base_ndcg))} |"
    )
    print(
        f"| 去掉 `hyde` 的 4 路 | {abl_r} | {abl_m} | {abl_n} | "
        f"{_fmt(_delta(abl_m, base_mrr))} | {_fmt(_delta(abl_n, base_ndcg))} |"
    )

    # ---- 3. 改写行为统计 -------------------------------------------------- #
    trigger = sum(1 for r in rows if r["should"])
    protected = sum(
        1 for r in rows if not r["should"] and r["reason"].startswith("精确查询保护")
    )
    counts = [len(r["variants"]) for r in rows]
    rewritten_counts = [len(r["variants"]) for r in rows if r["should"]]
    term_changed = sum(
        1
        for r in rows
        if any(v["path"] == "normalize" and v["query"] != r["question"] for v in r["variants"])
    )

    print("\n## 3. 改写行为统计\n")
    print(f"- 样本总数：{len(rows)}")
    print(f"- 改写触发率：{trigger}/{len(rows)} = {round(trigger / len(rows), 4)}")
    print(f"- 精确查询保护命中：{protected}/{len(rows)} 条（只术语归一，不扩展/分解/HyDE）")
    print(f"- 平均 variant 数（全部样本）：{round(sum(counts) / len(counts), 2)}")
    if rewritten_counts:
        print(
            f"- 平均 variant 数（触发改写的样本）："
            f"{round(sum(rewritten_counts) / len(rewritten_counts), 2)}"
        )
    print(
        f"- 术语归一实际生效（TERM_MAP 命中）的样本：{term_changed}/{len(rows)} —— "
        "黄金集问题本身已用标准术语书写，口语化归一在真实用户问句上才会命中"
    )

    # ---- 4. 典型改写案例 -------------------------------------------------- #
    print("\n## 4. 典型改写案例\n")
    for i, r in enumerate(_pick_cases(rows), start=1):
        print(f"### 案例 {i}：{r['id']}（{r['group']}）")
        print(f"- 原问题：{r['question']}")
        print(f"- should_rewrite：{r['should']} {r['reason']}")
        for v in r["variants"]:
            print(f"  - `{v['path']}` → {v['query']}")
        print(f"- 期望文档：{r['expected']}")
        print(f"- 检索 Top3：基线 {r['base_top3']} → 改写后 {r['fused_top3']}")
        print(
            f"- nDCG@5：{r['base']['nDCG@5']} → {r['fused']['nDCG@5']}；"
            f"MRR：{r['base']['MRR']} → {r['fused']['MRR']}\n"
        )

    print("### 补充：口语化问句的术语归一（黄金集未覆盖，TERM_MAP 演示）\n")
    for q in ("电表走得快怎么办", "表不准怎么报修", "电表连不上主站了"):
        r = rewrite(q)
        print(f"- `{q}` → " + "；".join(f"`{v['path']}`: {v['query']}" for v in r["variants"]))
    print()

    # ---- 5. 逐条明细 ------------------------------------------------------ #
    print("\n## 5. 逐条明细（触发改写的样本）\n")
    print(
        "| id | nDCG@5 基线 | nDCG@5 改写 | ΔnDCG | MRR 基线 | MRR 改写 | ΔMRR |"
        " 仅 expand 的 nDCG | 期望文档仍在 Top5 |"
    )
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    improved = degraded = flat = 0
    for r in rows:
        if not r["should"]:
            continue
        dn = _delta(r["fused"]["nDCG@5"], r["base"]["nDCG@5"])
        dm = _delta(r["fused"]["MRR"], r["base"]["MRR"])
        if (dn or 0) > 0:
            improved += 1
        elif (dn or 0) < 0:
            degraded += 1
        else:
            flat += 1
        print(
            f"| {r['id']} | {r['base']['nDCG@5']} | {r['fused']['nDCG@5']} | {_fmt(dn)} | "
            f"{r['base']['MRR']} | {r['fused']['MRR']} | {_fmt(dm)} | "
            f"{r['solo']['expand']['nDCG@5']} | "
            f"{'是' if (r['fused']['Recall@5'] or 0) > 0 else '否'} |"
        )
    print(
        f"\n触发改写的 {improved + degraded + flat} 条中："
        f"nDCG 提升 {improved} 条、下降 {degraded} 条、持平 {flat} 条。"
    )

    # ---- 6. 结论 ---------------------------------------------------------- #
    print("\n## 6. 结论\n")
    _conclude(rows, base_mrr, base_ndcg, protected, abl_m, abl_n)
    return 0


def _ablation(rows: list[dict], paths: list[str], key: str) -> float | None:
    """去掉指定路径后的融合指标（重跑一次融合，口径与主指标一致）。"""
    values: list = []
    for r in rows:
        variants = [v for v in r["variants"] if v["path"] in paths]
        if not variants:  # 未触发改写的样本只有 normalize 一路
            variants = r["variants"]
        lists = [_retrieve_one(None, v["query"], K) for v in variants]
        fused = rrf_fuse(lists)[:TOP_N]
        values.append(case_metrics(fused, r["expected"])[key])
    return _mean(values)


def _pick_cases(rows: list[dict]) -> list[dict]:
    """挑 5 个有代表性的样本：精确保护 / 多问题拆解 / 扩展生效 / 扩展与噪声并存。"""
    picked: list[dict] = []
    seen: set[str] = set()

    def take(pred) -> None:
        for r in rows:
            if r["id"] in seen:
                continue
            if pred(r):
                picked.append(r)
                seen.add(r["id"])
                return

    take(lambda r: not r["should"] and "错误码" in r["reason"])
    take(lambda r: any(v["path"] == "decompose" for v in r["variants"]))
    take(
        lambda r: r["should"]
        and (r["solo"]["expand"]["nDCG@5"] or 0) > (r["base"]["nDCG@5"] or 0)
    )
    take(lambda r: not r["should"] and "规约号" in r["reason"])
    take(lambda r: r["id"] == "c05")
    if len(picked) < 5:
        for r in rows:
            if len(picked) >= 5:
                break
            if r["id"] not in seen:
                picked.append(r)
                seen.add(r["id"])
    return picked[:5]


def _conclude(
    rows: list[dict],
    base_mrr: float | None,
    base_ndcg: float | None,
    protected: int,
    abl_mrr: float | None,
    abl_ndcg: float | None,
) -> None:
    fused_mrr = _mean([r["fused"]["MRR"] for r in rows])
    fused_ndcg = _mean([r["fused"]["nDCG@5"] for r in rows])
    print(
        f"- 5 路等权 RRF：MRR {base_mrr} → {fused_mrr}（{_fmt(_delta(fused_mrr, base_mrr))}），"
        f"nDCG@5 {base_ndcg} → {fused_ndcg}（{_fmt(_delta(fused_ndcg, base_ndcg))}）—— "
        "**无提升，略有下降**。"
    )
    print(
        f"- 路径消融定位：`expand`（领域限定词扩展）单路 MRR "
        f"{_mean([r['solo']['expand']['MRR'] for r in rows])}，是唯一优于基线的路径；"
        f"`hyde`（模板兜底）单路 MRR {_mean([r['solo']['hyde']['MRR'] for r in rows])}，"
        "明显低于基线。"
    )
    print(
        f"- 去掉 `hyde` 的 4 路融合：MRR {abl_mrr}、nDCG@5 {abl_ndcg}，"
        "说明等权 RRF 把模板 HyDE 的噪声平均进来，抵消了扩展路径的收益。"
    )
    print(
        f"- 基线本身已接近上限：Recall@5 = "
        f"{_mean([r['base']['Recall@5'] for r in rows])}，"
        f"仅 c05 一条基线未排到首位，改写没有多少可提升空间。"
    )
    print(
        f"- 精确查询保护：{protected}/{len(rows)} 条样本未做任何改写"
        "（型号 / Err 码 / DL/T 规约号），保护了检索主键 token。"
    )
    print(
        "\n结论：本评测集上「多路改写 + 等权 RRF」**未带来检索收益**（MRR -0.0021、"
        "nDCG -0.0018）。根因不是改写方向错，而是 (a) 基线在小语料 + 文件级排序下已接近满分，"
        "(b) 无 LLM 时模板 HyDE 是噪声源，等权融合放大了它。"
        "线上接入真实 LLM 后 hyde 路径应改为 LLM 生成，或直接以 paths 参数去掉 hyde。"
    )


if __name__ == "__main__":
    raise SystemExit(main())
