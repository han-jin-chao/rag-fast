"""限流与配额压测：令牌桶 vs 滑动窗口、TPM、预扣结算（可复现）。

回答面试题「如何设计大模型应用的限流和配额？」时，用同一组请求序列跑出真实对比，
而不是只讲算法名词。

场景：
  A. 边界突发：令牌桶（10/s，容量 10）vs 滑动窗口（10 次/60s）
     —— 桶在窗口边界会放行 2 倍；窗口精确拒绝。
  B. 并发精确性：16 线程各 10 次、limit=100 → 恰好 100 次放行。
  C. TPM 加权：每次 1000 token、TPM=50000 → 恰好 50 次放行。
  D. 预扣 + 后结算：预扣 10000、实际 6000 → 退还 4000；实际 12000 → 超额 2000。
  E. 维度隔离：被 TPM 拒绝的请求不占用 RPM 额度。

用法：
    python benchmark/bench_quota.py
    python benchmark/bench_quota.py --json-out benchmark/results/quota_bench.json

纯标准库 + 本项目 meter_kb.quotas，不依赖网络与外部服务。
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

try:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
except Exception:  # noqa: BLE001
    pass

from meter_kb.quotas.ledger import ReservationLedger  # noqa: E402
from meter_kb.quotas.policy import QuotaPolicy  # noqa: E402
from meter_kb.quotas.window import SlidingWindowCounter  # noqa: E402
from meter_kb.resilience import RateLimiter  # noqa: E402


def scenario_a_burst() -> dict:
    """同一组请求序列：桶 vs 窗口，看边界突发差异。"""
    # 令牌桶：10/s、容量 10；t=0 打 10 个，t=1.0s 再打 10 个
    bucket = RateLimiter(max_per_second=10.0, capacity=10)
    bucket_ok = 0
    for _ in range(10):
        if bucket.try_acquire():
            bucket_ok += 1
    time.sleep(1.0)
    for _ in range(10):
        if bucket.try_acquire():
            bucket_ok += 1

    # 滑动窗口：10 次 / 60s；同样两轮共 20 个请求
    window = SlidingWindowCounter(60.0)
    window_ok = 0
    for _ in range(10):
        if window.try_acquire("burst", 1, 10, 60.0)["allowed"]:
            window_ok += 1
    for _ in range(10):
        if window.try_acquire("burst", 1, 10, 60.0)["allowed"]:
            window_ok += 1

    return {
        "requests": 20,
        "tokenBucketAllowed": bucket_ok,
        "slidingWindowAllowed": window_ok,
        "bucketBurstRatio": round(bucket_ok / 10, 2),
        "note": "桶在 1 秒边界把 2 个窗口的额度都用掉了（20/20），窗口严格只放 10 个",
    }


def scenario_b_concurrency(threads: int = 16, per_thread: int = 10, limit: int = 100) -> dict:
    """并发下精确计数：多线程同时打，放行数必须恰好等于 limit。"""
    window = SlidingWindowCounter(60.0)
    barrier = threading.Barrier(threads)
    allowed = 0
    lock = threading.Lock()

    def worker() -> None:
        nonlocal allowed
        barrier.wait()
        for _ in range(per_thread):
            if window.try_acquire("concurrent", 1, limit, 60.0)["allowed"]:
                with lock:
                    allowed += 1

    pool = [threading.Thread(target=worker) for _ in range(threads)]
    start = time.perf_counter()
    for t in pool:
        t.start()
    for t in pool:
        t.join()
    elapsed = time.perf_counter() - start
    return {
        "threads": threads,
        "perThread": per_thread,
        "requests": threads * per_thread,
        "limit": limit,
        "allowed": allowed,
        "exact": allowed == limit,
        "elapsedMs": round(elapsed * 1000, 1),
    }


def scenario_c_tpm(requests: int = 100, weight: int = 1000, limit: int = 50000) -> dict:
    """TPM：按 token 加权计数，100 次 × 1000 token，上限 50000 → 恰好 50 次。"""
    window = SlidingWindowCounter(60.0)
    allowed = 0
    for _ in range(requests):
        if window.try_acquire("tpm:u1", weight, limit, 60.0)["allowed"]:
            allowed += 1
    return {
        "requests": requests,
        "weightPerRequest": weight,
        "tpmLimit": limit,
        "allowed": allowed,
        "expected": limit // weight,
        "exact": allowed == limit // weight,
    }


def scenario_d_settle() -> dict:
    """预扣 + 后结算：正常退款、超额、幂等。"""
    ledger = ReservationLedger(ttl_s=60)
    r1 = ledger.reserve("u1", 10000)
    s1 = ledger.settle(r1["id"], 6000)
    r2 = ledger.reserve("u1", 10000)
    s2 = ledger.settle(r2["id"], 12000)
    s2_again = ledger.settle(r2["id"], 12000)  # 幂等
    r3 = ledger.reserve("u1", 5000)
    rel = ledger.release(r3["id"])
    return {
        "normal": {"reserved": s1["reserved"], "actual": s1["actual"], "refund": s1["refund"]},
        "overrun": {"reserved": s2["reserved"], "actual": s2["actual"],
                    "overrun": s2["overrun"], "refund": s2["refund"]},
        "idempotent": s2_again["refund"] == s2["refund"],
        "released": {"refund": rel["refund"]},
        "stats": ledger.stats(),
    }


def scenario_e_isolation() -> dict:
    """维度隔离：被 TPM 拒绝的请求不能占用 RPM 额度。"""
    window = SlidingWindowCounter(60.0)
    policy = QuotaPolicy(rpm_per_user=10, tpm_per_user=1000, concurrency_per_user=5,
                         window_s=60.0, counter=window)
    first = policy.evaluate(user_id="u1", est_tokens=5000)   # TPM 拒绝
    rpm_after_reject = window.used("rpm:u1", 60.0)
    allowed = 0
    for _ in range(12):
        d = policy.evaluate(user_id="u1", est_tokens=10)
        if d.action == "allow":
            allowed += 1
    return {
        "firstAction": first.action,
        "firstReason": first.reason,
        "rpmUsedAfterReject": rpm_after_reject,
        "rpmLimit": 10,
        "allowedAfter": allowed,
        "isolated": rpm_after_reject == 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="限流与配额压测")
    parser.add_argument("--json-out", default="")
    args = parser.parse_args()

    print("=" * 78)
    print("限流与配额压测：令牌桶 / 滑动窗口 / TPM / 预扣结算")
    print("=" * 78)

    a = scenario_a_burst()
    print(f"\n[A] 边界突发（20 个请求，前 10 个 t=0、后 10 个 t=1s）")
    print(f"    令牌桶放行 {a['tokenBucketAllowed']}/20，滑动窗口放行 {a['slidingWindowAllowed']}/20")

    b = scenario_b_concurrency()
    print(f"\n[B] 并发精确性：{b['threads']} 线程 × {b['perThread']} 次，limit={b['limit']}")
    print(f"    放行 {b['allowed']}（精确={b['exact']}），耗时 {b['elapsedMs']} ms")

    c = scenario_c_tpm()
    print(f"\n[C] TPM 加权：{c['requests']} 次 × {c['weightPerRequest']} token，上限 {c['tpmLimit']}")
    print(f"    放行 {c['allowed']}（期望 {c['expected']}，精确={c['exact']}）")

    d = scenario_d_settle()
    print(f"\n[D] 预扣结算：预扣 {d['normal']['reserved']} / 实际 {d['normal']['actual']} "
          f"→ 退还 {d['normal']['refund']}")
    print(f"    超额：预扣 {d['overrun']['reserved']} / 实际 {d['overrun']['actual']} "
          f"→ 超额 {d['overrun']['overrun']}，重复结算幂等={d['idempotent']}")

    e = scenario_e_isolation()
    print(f"\n[E] 维度隔离：首次判定 {e['firstAction']}（{e['firstReason']}），"
          f"之后 RPM 已用 {e['rpmUsedAfterReject']}（隔离={e['isolated']}）")
    print(f"    继续发 12 次 est=10，放行 {e['allowedAfter']} 次（RPM 上限 {e['rpmLimit']}）")

    result = {"burst": a, "concurrency": b, "tpm": c, "settle": d, "isolation": e}
    out = Path(args.json_out) if args.json_out else (
        _REPO_ROOT / "benchmark" / "results" / "quota_bench.json"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n结果已写入: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
