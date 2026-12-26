"""死循环防护路由：查看配置 / 最近告警，并用 LoopGuard 回放一组步骤做演示与测试。

  GET  /loop-guard/status     当前配置 + 最近告警（读 data/loop_alerts.jsonl）
  POST /loop-guard/simulate   用一组 {tool,args,output} 步骤跑一遍检测，返回信号与恢复建议
"""

import json
from pathlib import Path

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from identity import current_principal
from meter_kb import config as cfg
from meter_kb.loop_guard import ALERTS_PATH, LoopGuard, recover_strategy

router = APIRouter(prefix="/loop-guard", tags=["死循环防护"])

_MAX_ALERTS = 50


def _load_alerts(limit: int = _MAX_ALERTS) -> list[dict]:
    """读取最近告警（append-only jsonl 的尾部若干条，坏行跳过）。"""
    path = Path(ALERTS_PATH)
    if not path.exists():
        return []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except Exception:  # noqa: BLE001 告警文件损坏不影响接口
        return []
    rows: list[dict] = []
    for line in reversed(lines):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except Exception:  # noqa: BLE001
            continue
        if len(rows) >= limit:
            break
    return rows


def _new_guard() -> LoopGuard:
    g = cfg.LOOP_GUARD
    return LoopGuard(
        max_steps=int(g.get("max_steps", 12)),
        max_same_tool=int(g.get("max_same_tool", 4)),
        max_same_args=int(g.get("max_same_args", 3)),
        timeout_s=float(g.get("timeout_s", 180.0)),
        max_output_chars=int(g.get("max_output_chars", 20000)),
    )


class SimStep(BaseModel):
    tool: str | None = None
    args: dict | str | None = None
    output: str = ""


class SimulateIn(BaseModel):
    steps: list[SimStep] = Field(default_factory=list)


@router.get("/status", summary="死循环防护配置 + 最近告警")
def status(p=Depends(current_principal)) -> dict:
    return {
        "enabled": bool(cfg.LOOP_GUARD.get("enabled", True)),
        "config": dict(cfg.LOOP_GUARD),
        "alertsPath": str(ALERTS_PATH),
        "recentAlerts": _load_alerts(),
    }


@router.post("/simulate", summary="回放步骤，模拟死循环检测与恢复建议")
def simulate(body: SimulateIn, p=Depends(current_principal)) -> dict:
    guard = _new_guard()
    guard.start()
    signals: list[dict] = []
    for i, s in enumerate(body.steps, 1):
        sig = guard.observe(i, tool=s.tool, args=s.args, output_text=s.output)
        if sig is None:
            continue
        signals.append(
            {
                "step": i,
                "signal": sig.to_dict(),
                "recovery": recover_strategy(sig),
                "abort": guard.should_abort(sig),
            }
        )
        if guard.should_abort(sig):
            break
    return {
        "enabled": bool(cfg.LOOP_GUARD.get("enabled", True)),
        "signals": signals,
        "snapshot": guard.snapshot(),
    }
