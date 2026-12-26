"""通过后端 API 发起真实评测批次并轮询结果（用于填充评测中心页面数据）。"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request

BASE = "http://127.0.0.1:8080"


def _req(path: str, data: dict | None = None, token: str | None = None, method: str = "GET"):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    body = json.dumps(data, ensure_ascii=False).encode("utf-8") if data is not None else None
    req = urllib.request.Request(BASE + path, data=body, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=180) as resp:
        return json.loads(resp.read().decode("utf-8"))


def login() -> str:
    r = _req("/api/auth/login", {"username": "admin", "password": "admin123"}, method="POST")
    return r["data"]["token"]


def create_run(token: str, plan: dict) -> int | None:
    plan_id = plan.get("id")
    name = plan.get("name") or f"plan-{plan_id}"
    case_ids = plan.get("caseIdsJson") or plan.get("caseIds") or []
    if isinstance(case_ids, str):
        try:
            case_ids = json.loads(case_ids)
        except Exception:  # noqa: BLE001
            case_ids = []
    payload = {
        "name": f"{name}-真实LLM",
        "mode": plan.get("mode") or "deep",
        "k": plan.get("k") or 15,
        "planId": plan_id,
        "planName": name,
    }
    if case_ids:
        payload["caseIds"] = case_ids
    elif plan.get("groupName"):
        payload["group"] = plan.get("groupName")
    r = _req("/api/eval/runs", payload, token, method="POST")
    data = r.get("data") or {}
    return data.get("id") if isinstance(data, dict) else data


def poll(token: str, run_id: int, timeout: int = 600) -> dict:
    started = time.time()
    while time.time() - started < timeout:
        time.sleep(5)
        d = _req(f"/api/eval/runs/{run_id}", token=token).get("data") or {}
        status = d.get("status")
        print(f"  run {run_id} status={status} passRate={d.get('passRate')}", flush=True)
        if status in ("DONE", "FAILED"):
            return d
    return {}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan-id", type=int, default=0)
    parser.add_argument("--poll", action="store_true")
    parser.add_argument("--timeout", type=int, default=600)
    args = parser.parse_args()

    token = login()
    plans = _req("/api/eval/plans", token=token)["data"]
    if isinstance(plans, dict):
        plans = plans.get("records") or plans.get("list") or []
    if args.plan_id:
        plans = [p for p in plans if int(p.get("id") or 0) == args.plan_id]
    print("plans", len(plans), flush=True)
    for plan in plans:
        print(f"创建批次：{plan.get('name')} (plan {plan.get('id')})", flush=True)
        run_id = create_run(token, plan)
        print("run", run_id, flush=True)
        if args.poll and run_id:
            d = poll(token, run_id, args.timeout)
            print(json.dumps({k: d.get(k) for k in ("id", "name", "status", "caseCount", "passCount", "passRate", "avgRecall", "avgMrr", "avgRouge", "errorMsg")}, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
