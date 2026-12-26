"""死循环防护路由：查看配置 / 最近告警，并用 LoopGuard 回放一组步骤做演示与测试。

  GET  /loop-guard/status          当前配置 + 最近告警（读 data/loop_alerts.jsonl）
  POST /loop-guard/simulate        用一组 {tool,args,output} 步骤跑一遍检测，返回信号与恢复建议
  GET  /loop-guard/profiles        default / strict 两档阈值 + 当前生效档位
  POST /loop-guard/simulate-partial 用 strict 档回放步骤，触发后返回部分结果与定稿话术
"""

import json
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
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


# --------------------------------------------------------------------------- #
# 档位与部分结果（纯加法，不改已有端点行为）
# --------------------------------------------------------------------------- #
def _profile_dict(profile: str) -> dict:
    """配置回退：strict 读 LOOP_GUARD["strict"]，default 读 LOOP_GUARD 顶层键。"""
    g = cfg.LOOP_GUARD
    if profile == "strict":
        strict = g.get("strict") or {}
        return {
            "max_steps": int(strict.get("max_steps", 8)),
            "max_same_tool": int(strict.get("max_same_tool", 3)),
            "max_same_args": int(strict.get("max_same_args", 2)),
            "timeout_s": float(strict.get("timeout_s", 45.0)),
            "max_output_chars": int(g.get("max_output_chars", 20000)),
        }
    return {
        "max_steps": int(g.get("max_steps", 12)),
        "max_same_tool": int(g.get("max_same_tool", 4)),
        "max_same_args": int(g.get("max_same_args", 3)),
        "timeout_s": float(g.get("timeout_s", 180.0)),
        "max_output_chars": int(g.get("max_output_chars", 20000)),
    }


def _make_guard(profile: str):
    """按档位构造 LoopGuard；模块缺少 profile 支持时退化为显式阈值。"""
    kwargs = _profile_dict(profile)
    try:
        return LoopGuard(profile=profile, **kwargs)
    except TypeError:
        return LoopGuard(**kwargs)


def _load_profiles() -> dict:
    """优先用 loop_guard.PROFILES，缺失时按配置回退。"""
    try:
        from meter_kb.loop_guard import PROFILES

        profiles = {str(k): dict(v) for k, v in (PROFILES or {}).items()}
        if "default" in profiles and "strict" in profiles:
            return profiles
    except Exception:  # noqa: BLE001 旧版无 PROFILES 时按配置回退
        pass
    return {"default": _profile_dict("default"), "strict": _profile_dict("strict")}


@router.get("/profiles", summary="死循环防护档位（default / strict）与当前生效档位")
def profiles(p=Depends(current_principal)) -> dict:
    result = _load_profiles()
    result["active"] = str(getattr(cfg, "LOOP_GUARD_PROFILE", "default"))
    return result


class SimulatePartialIn(BaseModel):
    steps: list[SimStep] = Field(default_factory=list)
    facts: list[str] = Field(default_factory=list)
    evidence: list = Field(default_factory=list)
    timeline: list = Field(default_factory=list)
    unconfirmed: list[str] = Field(default_factory=list)
    missingEvidence: list[str] = Field(default_factory=list)
    nextSteps: list[str] = Field(default_factory=list)


@router.post("/simulate-partial", summary="用 strict 档回放步骤，触发后返回部分结果与定稿话术")
def simulate_partial(body: SimulatePartialIn, p=Depends(current_principal)) -> dict:
    try:
        from meter_kb.loop_guard import LoopGuard as _Guard  # noqa: F401
        from meter_kb.partial_result import finalize_message
    except Exception as exc:  # noqa: BLE001 依赖未就绪返回 503，不抛 500
        raise HTTPException(status_code=503, detail=f"部分结果模块不可用：{exc}")

    guard = _make_guard("strict")
    builder = getattr(guard, "build_partial", None)
    if builder is None:
        raise HTTPException(status_code=503, detail="当前 loop_guard 不支持 build_partial")

    guard.start()
    triggered: dict | None = None
    for i, s in enumerate(body.steps, 1):
        sig = guard.observe(i, tool=s.tool, args=s.args, output_text=s.output)
        if sig is None:
            continue
        if guard.should_abort(sig):
            triggered = sig
            break

    if triggered is None:
        return {"triggered": False, "signal": None, "action": "",
                "partial": {}, "message": "未触发死循环防护，无需部分结果",
                "snapshot": guard.snapshot()}

    action = recover_strategy(triggered).get("action", "")
    # 调用方未给出缺口 / 下一步时按触发信号兜底，保证部分结果可用
    missing = list(body.missingEvidence) or [
        f"因触发 {triggered.kind} 中断，后续取证未完成，缺少支撑最终结论的证据"
    ]
    next_steps = list(body.nextSteps) or [
        recover_strategy(triggered).get("message", "缩小问题范围后重试")
    ]
    try:
        pr = builder(
            facts=list(body.facts),
            evidence=list(body.evidence),
            timeline=list(body.timeline),
            unconfirmed=list(body.unconfirmed),
            missing_evidence=missing,
            next_steps=next_steps,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=f"生成部分结果失败：{exc}")
    return {
        "triggered": True,
        "signal": triggered.to_dict(),
        "action": action,
        "partial": pr.to_dict(),
        "message": finalize_message(pr),
        "snapshot": guard.snapshot(),
    }
