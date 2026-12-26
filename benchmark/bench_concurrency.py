"""并发舱壁压测：有/无并发上限的对照实验（ASGI 层，可复现）。

目的
----
回答面试问题「太多人同时访问 Agent 怎么办？多人使用把系统搞崩了怎么办？」时，
不是只讲方案，而是能给出**同一份代码、不同参数下的真实压测数据**：

  · 无保护（off）：所有请求同时进入处理，CPU 型工作被无限放大 → p99 失控；
  · 舱壁（heavy_limit=4/8/16/32）：只放行 N 个，其余排队，排队超时返回 503 + Retry-After；
  · 单用户并发（per_key_limit）：防止一个用户/一个会话占满全部槽位。

被测逻辑
--------
构造一个最小 FastAPI 应用，包含三类接口：

  · POST /chat      —— 重接口：模拟一次多 Agent 调用的耗时（`work_ms` 异步等待
                       + `cpu_ms` 同步 CPU 消耗，模拟分词 / 模板渲染 / JSON 解析）；
  · POST /search    —— 轻接口：短耗时，走 light 池；
  · GET  /health    —— 豁免路径，不占槽位。

通过 `ConcurrencyLimitMiddleware` 的开关与参数，测出「放行数 / 拒绝数 / 延迟分位」的
变化，输出 JSON 到 `benchmark/results/`，供文档与看板引用。

用法
----
    python benchmark/bench_concurrency.py                       # 默认矩阵
    python benchmark/bench_concurrency.py --concurrency 100 --requests 300
    python benchmark/bench_concurrency.py --limits off,4,8,16 --cpu-ms 15

依赖：fastapi + httpx（仅压测脚本需要；服务运行时不依赖它们之外的额外包）。
说明：ASGI 层压测不经过 socket，排除了网络抖动，专门用来观察**服务内部**的排队行为。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import statistics
import sys
import time
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

# 允许从任意 cwd 运行：把仓库根加入 import 路径
_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from meter_kb.concurrency import ConcurrencyLimitMiddleware  # noqa: E402

RESULTS_DIR = Path(__file__).resolve().parent / "results"


def percentile(values: list[float], p: float) -> float:
    """线性插值百分位（与 numpy.percentile 默认行为一致）。"""
    if not values:
        return 0.0
    if len(values) == 1:
        return values[0]
    rank = (len(values) - 1) * (p / 100.0)
    lower, upper = math.floor(rank), math.ceil(rank)
    if lower == upper:
        return values[int(rank)]
    weight = rank - lower
    return values[lower] * (1 - weight) + values[upper] * weight


def _burn_cpu(seconds: float) -> None:
    """同步消耗 CPU（模拟分词 / 模板渲染 / 大 JSON 解析），用于暴露无上限并发的恶化。"""
    if seconds <= 0:
        return
    end = time.perf_counter() + seconds
    x = 0
    while time.perf_counter() < end:
        x += sum(range(256))
    _ = x


def build_app(*, heavy_limit: int = 0, queue_timeout: float = 3.0,
              per_key_limit: int = 0, work_ms: int = 300, cpu_ms: int = 10,
              upstream_limit: int = 8, upstream_wait_ms: int = 500) -> FastAPI:
    """构造被测应用；heavy_limit<=0 表示不装并发中间件（对照组）。

    upstream_limit / upstream_wait_ms 模拟"下游（LLM / 向量库）只有这么多并发能力"：
    超过就等 upstream_wait_ms，等不到返回 503 —— 这正是多人同时提问时上游被打满的真实形态。
    """
    app = FastAPI()
    upstream = asyncio.Semaphore(max(1, int(upstream_limit)))

    async def heavy(_: Request):
        _burn_cpu(cpu_ms / 1000.0)
        try:
            async with asyncio.timeout(max(0.001, upstream_wait_ms / 1000.0)):
                await upstream.acquire()
        except TimeoutError:
            return JSONResponse({"detail": "上游繁忙", "retryAfter": 1}, status_code=503,
                                headers={"x-reject-source": "upstream"})
        try:
            await asyncio.sleep(work_ms / 1000.0)
        finally:
            upstream.release()
        return {"ok": True}

    async def light(_: Request):
        _burn_cpu(min(cpu_ms, 2) / 1000.0)
        await asyncio.sleep(0.02)
        return {"ok": True}

    async def health(_: Request):
        return {"ok": True}

    app.post("/chat")(heavy)
    app.post("/search")(light)
    app.get("/health")(health)

    if heavy_limit > 0:
        # 注意：必须包在 app 外面，才能拦住所有请求
        inner = app
        mw = ConcurrencyLimitMiddleware(
            inner,
            heavy_limit=heavy_limit,
            light_limit=max(64, heavy_limit * 8),
            heavy_queue_timeout=queue_timeout,
            light_queue_timeout=0.5,
            per_key_limit=per_key_limit,
            exempt=("/health", "/metrics"),
        )
        app = mw  # type: ignore[assignment]
        app.snapshot = mw.snapshot  # type: ignore[attr-defined]
    return app


async def run_case(app, *, path: str, concurrency: int, requests: int,
                   user_prefix: str = "u", timeout: float = 30.0,
                   single_user: bool = False) -> dict:
    """发 requests 个请求，最多 concurrency 个同时进行；返回统计结果。"""
    latencies: list[float] = []
    codes: dict[int, int] = {}
    rejects = {"bulkhead": 0, "upstream": 0}
    sem = asyncio.Semaphore(concurrency)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://bench", timeout=timeout
    ) as cli:
        async def one(i: int) -> None:
            async with sem:
                user = "single-user" if single_user else f"{user_prefix}{i % max(1, concurrency)}"
                headers = {"x-user-id": user}
                start = time.perf_counter()
                try:
                    resp = await cli.post(path, json={"q": "x"}, headers=headers)
                    code = resp.status_code
                except Exception as exc:  # noqa: BLE001 超时 / 协议错误
                    code = 0
                    codes[type(exc).__name__] = codes.get(type(exc).__name__, 0) + 1
                    latencies.append((time.perf_counter() - start) * 1000)
                    return
                codes[code] = codes.get(code, 0) + 1
                if code == 503:
                    source = resp.headers.get("x-reject-source", "unknown")
                    rejects[source] = rejects.get(source, 0) + 1
                latencies.append((time.perf_counter() - start) * 1000)

        start = time.perf_counter()
        await asyncio.gather(*(one(i) for i in range(requests)))
        elapsed = time.perf_counter() - start

    ok = codes.get(200, 0)
    rejected = codes.get(503, 0)
    latencies.sort()
    result = {
        "path": path,
        "concurrency": concurrency,
        "requests": requests,
        "elapsed_s": round(elapsed, 3),
        "rps": round(requests / elapsed, 1) if elapsed else 0.0,
        "success": ok,
        "rejected503": rejected,
        "rejectedByBulkhead": rejects.get("bulkhead", 0),
        "rejectedByUpstream": rejects.get("upstream", 0),
        "successRate": round(ok / requests, 4) if requests else 0.0,
        "p50_ms": round(percentile(latencies, 50), 1),
        "p95_ms": round(percentile(latencies, 95), 1),
        "p99_ms": round(percentile(latencies, 99), 1),
        "max_ms": round(latencies[-1], 1) if latencies else 0.0,
        "mean_ms": round(statistics.mean(latencies), 1) if latencies else 0.0,
        "codes": {str(k): v for k, v in sorted(codes.items(), key=lambda kv: str(kv[0]))},
    }
    snapshot = getattr(app, "snapshot", None)
    if callable(snapshot):
        result["bulkhead"] = snapshot()
    return result


def _print_row(r: dict) -> None:
    print(
        f"{r['path']:<8} c={r['concurrency']:<4} n={r['requests']:<4} "
        f"rps={r['rps']:<7} ok={r['success']:<4} 503={r['rejected503']:<4} "
        f"(舱壁{r['rejectedByBulkhead']}/上游{r['rejectedByUpstream']}) "
        f"p50={r['p50_ms']:<7} p95={r['p95_ms']:<7} p99={r['p99_ms']:<7} "
        f"waitAvg={(r.get('bulkhead') or {}).get('heavy', {}).get('avgWaitMs', 0)}ms"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="并发舱壁压测（ASGI 层）")
    parser.add_argument("--limits", default="off,4,8,16,32",
                        help="逗号分隔的 heavy_limit 列表；off 表示不装中间件")
    parser.add_argument("--concurrency", default="50,100,200")
    parser.add_argument("--requests", type=int, default=200)
    parser.add_argument("--path", default="/chat")
    parser.add_argument("--work-ms", type=int, default=300)
    parser.add_argument("--cpu-ms", type=int, default=10)
    parser.add_argument("--queue-timeout", type=float, default=3.0)
    parser.add_argument("--per-key-limit", type=int, default=0)
    parser.add_argument("--single-user", action="store_true",
                        help="所有请求用同一个 x-user-id（模拟一个用户开很多标签页）")
    parser.add_argument("--upstream-limit", type=int, default=8,
                        help="模拟下游（LLM/向量库）并发能力，默认 8")
    parser.add_argument("--upstream-wait-ms", type=int, default=500,
                        help="下游排队等待上限，超时按上游繁忙 503")
    parser.add_argument("--json-out", default="")
    args = parser.parse_args()

    limits = [s.strip() for s in args.limits.split(",") if s.strip()]
    concurrencies = [int(x) for x in args.concurrency.split(",") if x.strip()]

    print(f"场景：POST {args.path}  单次耗时 {args.work_ms}ms + CPU {args.cpu_ms}ms  "
          f"排队超时 {args.queue_timeout}s")
    print("-" * 120)

    results: list[dict] = []
    for limit_text in limits:
        for c in concurrencies:
            if limit_text == "off":
                app = build_app(heavy_limit=0, work_ms=args.work_ms, cpu_ms=args.cpu_ms,
                                upstream_limit=args.upstream_limit,
                                upstream_wait_ms=args.upstream_wait_ms)
                label = "off"
            else:
                limit = int(limit_text)
                app = build_app(heavy_limit=limit, queue_timeout=args.queue_timeout,
                                per_key_limit=args.per_key_limit,
                                work_ms=args.work_ms, cpu_ms=args.cpu_ms,
                                upstream_limit=args.upstream_limit,
                                upstream_wait_ms=args.upstream_wait_ms)
                label = str(limit)
            result = asyncio.run(
                run_case(app, path=args.path, concurrency=c, requests=args.requests,
                         single_user=args.single_user)
            )
            result["limit"] = label
            results.append(result)
            _print_row(result)

    if args.json_out:
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n结果已写入: {out}")
    else:
        stamp = time.strftime("%Y%m%d_%H%M%S")
        out = RESULTS_DIR / f"concurrency_{stamp}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n结果已写入: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
