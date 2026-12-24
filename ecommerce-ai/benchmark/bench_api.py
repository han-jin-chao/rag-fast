#!/usr/bin/env python3
"""零第三方依赖的 HTTP 并发压测脚本（仅用标准库）。

用法：
    # 商品查询（POST，JSON body）
    python benchmark/bench_api.py --concurrency 10 --requests 200 \
        --path /api/catalog/product --method POST \
        --json-file benchmark/payloads/product_dtz1352.json

    # 素材检索 / 健康检查（GET）
    python benchmark/bench_api.py --concurrency 50 --requests 5000 \
        --path /api/catalog/materials

设计要点：
    - 仅使用标准库：http.client（长连接 keep-alive）+ concurrent.futures。
    - 每个并发 worker 复用一条 TCP 连接，避免「每请求新建连接」导致的
      临时端口耗尽（Windows WinError 10048）与连接建立开销，从而更接近
      服务端真实吞吐。
    - 输出 总请求 / 成功 / 失败 / 总耗时 / RPS / 平均延迟 / P50 / P95 / P99。
    - ``--output`` 可把结构化结果写入 JSON 文件，便于归档到 results/。

契约提醒：本项目 ``/api/catalog/product`` 为 POST（JSON body），GET 返回 405；
``/api/catalog/materials`` 的 GET 会忽略 keyword 参数（服务端仅列出全部）。
"""

from __future__ import annotations

import argparse
import http.client
import json
import math
import os
import statistics
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

DEFAULT_HOST = os.getenv("BENCH_HOST", "http://localhost:8002")


def make_conn(scheme: str, host: str, port: int | None, timeout: float) -> http.client.HTTPConnection:
    """按协议创建一条 HTTP/HTTPS 长连接。"""
    if scheme == "https":
        return http.client.HTTPSConnection(host, port, timeout=timeout)
    return http.client.HTTPConnection(host, port, timeout=timeout)


def worker(scheme: str, host: str, port: int | None, path: str, method: str,
           body: str | None, timeout: float, count: int,
           headers: dict[str, str]) -> dict:
    """单个 worker：复用一条连接顺序发起 count 次请求，返回本轮统计。"""
    latencies: list[float] = []
    success = 0
    failure = 0
    errors: dict[str, int] = {}

    conn = make_conn(scheme, host, port, timeout)
    req_headers = dict(headers)
    if body is not None:
        req_headers.setdefault("Content-Type", "application/json")

    for _ in range(count):
        start = time.perf_counter()
        code: int | None = None
        err: str | None = None
        try:
            conn.request(method, path, body=body, headers=req_headers)
            resp = conn.getresponse()
            resp.read()
            code = resp.status
            if not (200 <= code < 400):
                err = f"HTTP {code}"
        except Exception as exc:  # noqa: BLE001  连接层错误（超时/复位/拒连）
            err = f"{type(exc).__name__}: {exc}"
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass
            # 断线后重建连接，继续后续请求
            try:
                conn = make_conn(scheme, host, port, timeout)
            except Exception:  # noqa: BLE001
                pass
        dt = time.perf_counter() - start
        latencies.append(dt)
        if err is None and code is not None:
            success += 1
        else:
            failure += 1
            errors[err or "unknown"] = errors.get(err or "unknown", 0) + 1

    try:
        conn.close()
    except Exception:  # noqa: BLE001
        pass

    return {"latencies": latencies, "success": success, "failure": failure, "errors": errors}


def percentile(sorted_vals: list[float], pct: float) -> float:
    """nearest-rank 百分位；sorted_vals 必须升序且非空。"""
    if not sorted_vals:
        return 0.0
    rank = max(1, math.ceil(pct / 100.0 * len(sorted_vals)))
    return sorted_vals[min(rank - 1, len(sorted_vals) - 1)]


def run(args: argparse.Namespace) -> dict:
    body = args.json
    if args.json_file:
        with open(args.json_file, "r", encoding="utf-8") as fh:
            body = fh.read().strip()
    method = (args.method or ("POST" if body is not None else "GET")).upper()

    headers: dict[str, str] = {}
    for h in args.header:
        if ":" in h:
            k, v = h.split(":", 1)
            headers[k.strip()] = v.strip()

    parts = urllib.parse.urlsplit(args.url)
    scheme = parts.scheme or "http"
    host = parts.hostname or "localhost"
    port = parts.port
    path = args.path
    if not path.startswith("/"):
        path = "/" + path

    # 预热：独立连接，不计入统计
    if args.warmup > 0:
        warm = make_conn(scheme, host, port, args.timeout)
        try:
            for _ in range(args.warmup):
                warm.request(method, path, body=body, headers=headers)
                warm.getresponse().read()
        except Exception:  # noqa: BLE001
            pass
        finally:
            try:
                warm.close()
            except Exception:  # noqa: BLE001
                pass

    concurrency = max(1, min(args.concurrency, args.requests))
    base = args.requests // concurrency
    remainder = args.requests % concurrency
    counts = [base + (1 if i < remainder else 0) for i in range(concurrency)]

    latencies: list[float] = []
    success = failure = 0
    errors: dict[str, int] = {}

    wall_start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [
            pool.submit(worker, scheme, host, port, path, method, body,
                        args.timeout, c, headers)
            for c in counts if c > 0
        ]
        for fut in futures:
            r = fut.result()
            latencies.extend(r["latencies"])
            success += r["success"]
            failure += r["failure"]
            for k, v in r["errors"].items():
                errors[k] = errors.get(k, 0) + v
    wall = time.perf_counter() - wall_start

    latencies.sort()
    total = args.requests
    return {
        "url": f"{scheme}://{host}" + (f":{port}" if port else "") + path,
        "method": method,
        "path": path,
        "concurrency": concurrency,
        "requests": total,
        "success": success,
        "failure": failure,
        "success_rate": round(success / total * 100, 2) if total else 0.0,
        "total_time_s": round(wall, 4),
        "rps": round(success / wall, 2) if wall > 0 else 0.0,
        "latency_ms": {
            "mean": round(statistics.mean(latencies) * 1000, 3) if latencies else 0.0,
            "p50": round(percentile(latencies, 50) * 1000, 3),
            "p95": round(percentile(latencies, 95) * 1000, 3),
            "p99": round(percentile(latencies, 99) * 1000, 3),
            "min": round(latencies[0] * 1000, 3) if latencies else 0.0,
            "max": round(latencies[-1] * 1000, 3) if latencies else 0.0,
        },
        "errors": errors,
    }


def print_report(r: dict) -> None:
    lat = r["latency_ms"]
    line = "=" * 62
    print(line)
    print(f"  {r['method']} {r['url']}")
    print(line)
    print(f"  并发数        : {r['concurrency']}")
    print(f"  总请求        : {r['requests']}")
    print(f"  成功 / 失败   : {r['success']} / {r['failure']}  (成功率 {r['success_rate']}%)")
    print(f"  总耗时        : {r['total_time_s']} s")
    print(f"  吞吐 (RPS)    : {r['rps']}")
    print(f"  平均延迟      : {lat['mean']} ms")
    print(f"  P50 / P95 / P99 : {lat['p50']} / {lat['p95']} / {lat['p99']} ms")
    print(f"  最小 / 最大   : {lat['min']} / {lat['max']} ms")
    if r["errors"]:
        print(f"  错误分布      : {json.dumps(r['errors'], ensure_ascii=False)}")
    print(line)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="纯标准库 HTTP 并发压测（keep-alive 长连接）")
    p.add_argument("--url", default=DEFAULT_HOST,
                   help=f"服务根地址（默认 {DEFAULT_HOST}，可用 BENCH_HOST 覆盖）")
    p.add_argument("--path", default="/api/health", help="请求路径，如 /api/catalog/materials")
    p.add_argument("--method", default=None, help="HTTP 方法；给了 body 默认 POST，否则 GET")
    p.add_argument("--json", default=None, help="JSON 请求体（Windows 引号被吞时请改用 --json-file）")
    p.add_argument("--json-file", default=None, help="从文件读取 JSON 请求体（Windows PowerShell 下推荐）")
    p.add_argument("--concurrency", type=int, default=10, help="并发连接数")
    p.add_argument("--requests", type=int, default=200, help="总请求数")
    p.add_argument("--timeout", type=float, default=10.0, help="单请求超时（秒）")
    p.add_argument("--warmup", type=int, default=0, help="预热请求数（不计入统计）")
    p.add_argument("--header", action="append", default=[], help="附加请求头，如 'X-Token: abc'")
    p.add_argument("--output", default=None, help="结果写入的 JSON 文件路径")
    args = p.parse_args(argv)

    if args.concurrency <= 0 or args.requests <= 0:
        p.error("--concurrency 与 --requests 必须为正整数")

    result = run(args)
    print_report(result)

    if args.output:
        os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
        with open(args.output, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
        print(f"结果已写入: {args.output}")

    print("JSON " + json.dumps(result, ensure_ascii=False))
    return 0 if result["failure"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())