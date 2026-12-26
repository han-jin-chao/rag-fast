"""结构化过滤 vs 纯语义召回：改动前后对比基准（项目B）。

问题：向量/关键词检索只按「像不像」排序，价格、库存、资质、参数这些硬约束
只能靠事后检查，于是「语义相近但超预算 / 没资质」的商品会被推荐出去。

本脚本用确定性合成目录（600 个商品 + 40 条带约束的查询）对比两条链路：
  baseline  纯关键词打分，不做结构化过滤（模拟「只靠语义召回」）
  filtered  先按硬约束过滤，再按关键词排序（ecom_kb.products.search_products）

指标：
  · 约束满足率：返回结果中满足全部硬约束的比例（越高越好，1.0 为满分）
  · 覆盖率    ：返回结果覆盖了多少「真正满足约束」的候选（top-k 截断，越高越好）
  · P50 延迟  ：单次查询中位耗时（毫秒）

用法：
  python benchmark/bench_product_filter.py
  python benchmark/bench_product_filter.py --products 2000 --queries 100 --json-out out.json
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

# ecommerce-ai/benchmark/bench_product_filter.py -> parents[1] = ecommerce-ai
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from ecom_kb import products as catalog  # noqa: E402

CATEGORIES = ("三相智能电能表", "三相智能电能表（载波）", "单相智能电能表")
ACCURACY = ("0.2S级", "0.5S级", "1.0级")
COMMS = ("DL/T 645-2007 + 4G", "HPLC 载波 + RS485", "DL/T 645-2007 + 红外")
VOLTAGES = ("3×220/380V", "220V")
CERT_POOL = ("CMC", "CPA", "国网计量中心检测报告")


def build_catalog(count: int, seed: int = 42) -> dict:
    """生成确定性合成目录（同 seed 结果完全一致）。"""
    rng = random.Random(seed)
    items = {}
    for i in range(count):
        model = f"DTZ{i:04d}"
        certs = [c for c in CERT_POOL if rng.random() < 0.6] or ["CMC"]
        product = catalog.Product(
            model=model,
            category=rng.choice(CATEGORIES),
            specs={
                "准确度": rng.choice(ACCURACY),
                "通信": rng.choice(COMMS),
                "电压": rng.choice(VOLTAGES),
            },
            price=float(rng.randrange(100, 3000)),
            stock=rng.randrange(0, 2000),
            lead_time=f"{rng.randrange(3, 30)} 个工作日",
            certs=certs,
        )
        items[model] = product
    return items


def build_queries(count: int, seed: int = 7) -> list[dict]:
    """生成带硬约束的查询（预算 / 库存 / 资质 / 参数各一类 + 组合）。"""
    rng = random.Random(seed)
    queries: list[dict] = []
    for i in range(count):
        kind = i % 4
        q: dict = {"query": "", "filters": {}}
        if kind == 0:
            q["filters"] = {"price_max": float(rng.randrange(300, 2000))}
        elif kind == 1:
            q["filters"] = {"min_stock": rng.randrange(100, 1500)}
        elif kind == 2:
            q["filters"] = {"certs": [rng.choice(CERT_POOL)]}
        else:
            q["filters"] = {
                "price_max": float(rng.randrange(800, 3000)),
                "specs": {"准确度": rng.choice(ACCURACY)},
            }
        queries.append(q)
    return queries


def satisfies(product: catalog.Product, filters: dict) -> bool:
    """判定商品是否满足全部硬约束（与 search_products 的口径一致）。"""
    if "price_max" in filters and product.price > filters["price_max"]:
        return False
    if "min_stock" in filters and product.stock < filters["min_stock"]:
        return False
    for cert in filters.get("certs") or []:
        if not any(cert.lower() in c.lower() for c in product.certs):
            return False
    for key, want in (filters.get("specs") or {}).items():
        if want.lower() not in str(product.specs.get(key, "")).lower():
            return False
    return True


def baseline_search(query: str, filters: dict, k: int) -> list[dict]:
    """基线：纯关键词打分，不做任何结构化过滤（模拟只靠语义召回）。"""
    tokens = [t for t in (query or "").lower().split() if t]
    scored = []
    for product in catalog.PRODUCTS.values():
        hay = " ".join(
            [product.model.lower(), product.category.lower()]
            + [str(v).lower() for v in product.specs.values()]
        )
        score = sum(1 for token in tokens if token in hay)
        if score or not tokens:
            scored.append((score, product.price, product))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [p.to_dict() for _, _, p in scored[:k]]


def evaluate(picker, queries: list[dict], k: int) -> dict:
    """跑一组查询，统计约束满足率 / 覆盖率 / 中位延迟。"""
    satisfied_hits = 0
    returned = 0
    coverage_num = 0.0
    coverage_den = 0
    latencies: list[float] = []
    for item in queries:
        started = time.perf_counter()
        results = picker(item["query"], item["filters"], k)
        latencies.append((time.perf_counter() - started) * 1000)

        truth = {
            model for model, product in catalog.PRODUCTS.items()
            if satisfies(product, item["filters"])
        }
        got = [row["model"] for row in results]
        returned += len(got)
        satisfied_hits += sum(1 for model in got if model in truth)
        # 覆盖率：top-k 里命中的真实候选 / 真实候选在 top-k 下最多可能命中多少
        coverage_num += len([m for m in got if m in truth])
        coverage_den += min(len(truth), k)
    latencies.sort()
    p50 = latencies[len(latencies) // 2] if latencies else 0.0
    return {
        "constraint_satisfaction": round(satisfied_hits / returned, 4) if returned else None,
        "coverage": round(coverage_num / coverage_den, 4) if coverage_den else None,
        "p50_ms": round(p50, 3),
        "returned": returned,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="结构化过滤 vs 纯语义召回对比基准")
    parser.add_argument("--products", type=int, default=600, help="合成商品数（默认 600）")
    parser.add_argument("--queries", type=int, default=40, help="查询数（默认 40）")
    parser.add_argument("--k", type=int, default=5, help="每次返回条数（默认 5）")
    parser.add_argument("--json-out", default="", help="结果写入 JSON 文件")
    args = parser.parse_args()

    catalog.PRODUCTS.clear()
    catalog.PRODUCTS.update(build_catalog(args.products))
    queries = build_queries(args.queries)

    def filtered_search(query: str, filters: dict, k: int) -> list[dict]:
        return catalog.search_products(
            query,
            price_max=filters.get("price_max"),
            min_stock=int(filters.get("min_stock") or 0),
            certs=filters.get("certs"),
            specs=filters.get("specs"),
            limit=k,
        )

    baseline = evaluate(baseline_search, queries, args.k)
    filtered = evaluate(filtered_search, queries, args.k)

    print(f"合成商品 {args.products} 个，查询 {args.queries} 条，top_k={args.k}")
    print(f"{'链路':<12}{'约束满足率':>12}{'覆盖率':>10}{'P50(ms)':>10}")
    for name, row in (("baseline", baseline), ("filtered", filtered)):
        print(
            f"{name:<12}{row['constraint_satisfaction'] or 0:>12.2%}"
            f"{row['coverage'] or 0:>10.2%}{row['p50_ms']:>10.3f}"
        )

    payload = {
        "products": args.products,
        "queries": args.queries,
        "k": args.k,
        "baseline": baseline,
        "filtered": filtered,
    }
    if args.json_out:
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"结果已写入：{out.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())