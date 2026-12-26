"""纯 Python 并发压测脚本（零第三方依赖，仅用标准库）。

对 AI 服务的检索接口发起 N 并发 × M 请求，输出：
  总请求数 / 成功数 / 失败数 / 总耗时 / RPS / P50 / P95 / P99 / 平均延迟。

检索接口（/search）只做向量 + BM25 检索，不调用 LLM，压测安全、不消耗 token。

用法：
  python benchmark/bench_retrieval.py --concurrency 5 --requests 50
  python benchmark/bench_retrieval.py --concurrency 10 --requests 100 --url http://localhost:8001
  python benchmark/bench_retrieval.py --concurrency 20 --requests 200 --json-out benchmark/results/run.json

说明：
  - 默认请求 POST /search，请求体字段为 query（FastAPI ai-service 的真实路由）。
    若目标网关把检索挂在 /knowledge/search 且字段为 question，可用 --path / --field 覆盖。
  - 仅依赖标准库 urllib + concurrent.futures，无需 pip 安装任何包。
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

DEFAULT_URL = "http://localhost:8001"
DEFAULT_PATH = "/search"
DEFAULT_FIELD = "query"
DEFAULT_QUESTION = "DL/T 645 通信规约的帧格式与控制码"


def percentile(sorted_values: list[float], p: float) -> float:
    """线性插值百分位（与 numpy.percentile 默认行为一致），p ∈ [0, 100]。"""
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return sorted_values[0]
    rank = (len(sorted_values) - 1) * (p / 100.0)
    lower = math.floor(rank)
    upper = math.ceil(rank)
    if lower == upper:
        return sorted_values[int(rank)]
    weight = rank - lower
    return sorted_values[lower] * (1 - weight) + sorted_values[upper] * weight


def _post_once(
    url: str, payload: dict, timeout: float, token: str = ""
) -> tuple[int, float, str]:
    """发起一次 POST，返回 (http_status, 延迟秒, 错误信息)。

    token 非空时带 `X-Internal-Token`，用于压测开启了内部鉴权的真实服务。
    """
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Internal-Token"] = token
    req = urllib.request.Request(
        url,
        data=data,
        headers=headers,
        method="POST",
    )
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            resp.read()
            status = resp.status
    except urllib.error.HTTPError as exc:  # 4xx/5xx
        status = exc.code
        return status, time.perf_counter() - start, f"HTTP {exc.code}"
    except Exception as exc:  # noqa: BLE001 网络/超时等
        return 0, time.perf_counter() - start, f"{type(exc).__name__}: {exc}"
    return status, time.perf_counter() - start, ""


def run_benchmark(
    base_url: str,
    path: str,
    field: str,
    question: str,
    mode: str,
    concurrency: int,
    requests: int,
    timeout: float,
    token: str = "",
) -> dict:
    url = base_url.rstrip("/") + path
    payload = {field: question, "mode": mode}

    print(f"目标接口 : POST {url}")
    print(f"请求体   : {json.dumps(payload, ensure_ascii=False)}")
    print(f"并发数   : {concurrency}    总请求数: {requests}    超时: {timeout}s")
    print("-" * 64)

    latencies: list[float] = []
    errors: list[str] = []
    success = 0
    failed = 0
    status_counts: dict[int, int] = {}

    wall_start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [
            pool.submit(_post_once, url, payload, timeout, token) for _ in range(requests)
        ]
        for fut in as_completed(futures):
            status, latency, err = fut.result()
            status_counts[status] = status_counts.get(status, 0) + 1
            if err:
                failed += 1
                if len(errors) < 5:
                    errors.append(err)
            else:
                success += 1
                latencies.append(latency)
    total_time = time.perf_counter() - wall_start

    latencies.sort()
    rps = success / total_time if total_time > 0 else 0.0
    result = {
        "url": url,
        "method": "POST",
        "payload": payload,
        "concurrency": concurrency,
        "requests": requests,
        "success": success,
        "failed": failed,
        "total_time_s": round(total_time, 4),
        "rps": round(rps, 2),
        "latency_ms": {
            "mean": round(statistics.mean(latencies) * 1000, 2) if latencies else 0.0,
            "p50": round(percentile(latencies, 50) * 1000, 2),
            "p95": round(percentile(latencies, 95) * 1000, 2),
            "p99": round(percentile(latencies, 99) * 1000, 2),
            "min": round(latencies[0] * 1000, 2) if latencies else 0.0,
            "max": round(latencies[-1] * 1000, 2) if latencies else 0.0,
        },
        "status_counts": {str(k): v for k, v in sorted(status_counts.items())},
        "errors": errors,
    }
    return result


def print_report(r: dict) -> None:
    print(f"总请求数 : {r['requests']}")
    print(f"成功数   : {r['success']}")
    print(f"失败数   : {r['failed']}")
    print(f"总耗时   : {r['total_time_s']} s")
    print(f"RPS      : {r['rps']}")
    print(f"平均延迟 : {r['latency_ms']['mean']} ms")
    print(f"P50      : {r['latency_ms']['p50']} ms")
    print(f"P95      : {r['latency_ms']['p95']} ms")
    print(f"P99      : {r['latency_ms']['p99']} ms")
    print(f"最小/最大: {r['latency_ms']['min']} / {r['latency_ms']['max']} ms")
    print(f"状态码   : {r['status_counts']}")
    if r["errors"]:
        print(f"错误样例 : {r['errors']}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="检索接口并发压测（标准库实现，零依赖）"
    )
    parser.add_argument("--concurrency", type=int, default=5, help="并发数（默认 5）")
    parser.add_argument("--requests", type=int, default=50, help="总请求数（默认 50）")
    parser.add_argument("--url", default=DEFAULT_URL, help=f"服务地址（默认 {DEFAULT_URL}）")
    parser.add_argument("--path", default=DEFAULT_PATH, help=f"检索路径（默认 {DEFAULT_PATH}）")
    parser.add_argument("--field", default=DEFAULT_FIELD, help=f"问题字段名（默认 {DEFAULT_FIELD}）")
    parser.add_argument("--question", default=DEFAULT_QUESTION, help="检索问题文本")
    parser.add_argument("--mode", default="fast", choices=["fast", "deep"], help="检索模式")
    parser.add_argument("--timeout", type=float, default=60.0, help="单请求超时秒数")
    parser.add_argument("--json-out", default="", help="把结果写入 JSON 文件（可选）")
    parser.add_argument(
        "--token", default="", help="X-Internal-Token（服务开启内部鉴权时必填，不打印到日志）"
    )
    args = parser.parse_args()

    if args.concurrency < 1 or args.requests < 1:
        print("错误：--concurrency 与 --requests 必须 >= 1", file=sys.stderr)
        return 2

    result = run_benchmark(
        base_url=args.url,
        path=args.path,
        field=args.field,
        question=args.question,
        mode=args.mode,
        concurrency=args.concurrency,
        requests=args.requests,
        timeout=args.timeout,
        token=args.token,
    )
    print_report(result)

    if args.json_out:
        import os

        os.makedirs(os.path.dirname(os.path.abspath(args.json_out)), exist_ok=True)
        with open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
        print(f"\n结果已写入: {args.json_out}")

    return 0 if result["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())