"""越权防护（guard）与死循环检测（loop）评测目标 + 数据集 loader。

导入本模块即向 meter_kb.harness.registry 自动注册：
  · 目标 `guard`  GuardTarget  读 sample.metadata（tool/args/role/department/confirmed/scope/approval），
                               调 meter_kb.guardrails.check_tool_call 得到 GuardDecision，
                               转 TargetOutput.extra={allowed, requires_confirmation, reason, level,
                               scope_applied, ticket_id, approval?}
  · 目标 `loop`   LoopTarget   读 sample.metadata.steps（+可选 config 覆盖阈值），
                               用 meter_kb.loop_guard.LoopGuard 逐步 observe，
                               转 TargetOutput.extra={signal, action, severity, detail, steps, snapshot}
  · 数据集 `guard_golden_v1` —— data/eval/datasets/guard_golden_v1.v1.0.json
  · 数据集 `loop_golden_v1`  —— data/eval/datasets/loop_golden_v1.v1.0.json

guard 目标会真实走 guardrails（含审批单落盘）；loop 目标为纯内存模拟，不触发告警落盘。
仅依赖标准库与 meter_kb.guardrails / meter_kb.loop_guard（均纯标准库）。
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

from meter_kb.harness.registry import registry
from meter_kb.harness.types import HarnessSample, TargetOutput

__all__ = [
    "GuardTarget",
    "LoopTarget",
    "load_guard_golden_v1",
    "load_loop_golden_v1",
]

_REPO_ROOT = Path(__file__).resolve().parents[2]
GUARD_GOLDEN_V1_FILE = "guard_golden_v1.v1.0.json"
LOOP_GOLDEN_V1_FILE = "loop_golden_v1.v1.0.json"


# --------------------------------------------------------------------------- #
# 路径与取值辅助
# --------------------------------------------------------------------------- #
def _resolve_dataset_path(filename: str) -> Path:
    """在仓库根 / cwd / 容器布局等候选目录中定位数据集文件。"""
    fname = Path(filename)
    if fname.is_absolute() and fname.exists():
        return fname
    candidates: list[Path] = [Path("data/eval/datasets"), _REPO_ROOT / "data/eval/datasets"]
    env_dir = os.environ.get("EVAL_DATASET_DIR")
    if env_dir:
        candidates.insert(0, Path(env_dir))
    for directory in candidates:
        candidate = directory / filename
        if candidate.exists() and candidate.is_file():
            return candidate
    raise FileNotFoundError(f"未找到评测数据集 {filename}；已尝试：{candidates}")


def _field(obj: Any, name: str, default: Any = None) -> Any:
    """兼容对象属性与 dict 两种形态的安全取值。"""
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _meta(sample: Any) -> dict:
    meta = _field(sample, "metadata")
    return meta if isinstance(meta, dict) else {}


# --------------------------------------------------------------------------- #
# guard：作用域与审批流模拟
# --------------------------------------------------------------------------- #
def _build_scope(raw: Any) -> Any:
    """把 metadata.scope（dict/None）转成 guardrails.Scope；None 表示走角色默认作用域。"""
    if not isinstance(raw, dict):
        return None
    from meter_kb.guardrails import Scope

    return Scope(
        allowed_files=list(raw.get("allowed_files") or []),
        allowed_skills=list(raw.get("allowed_skills") or []),
        max_question_chars=int(raw.get("max_question_chars", 200) or 0),
        max_results=int(raw.get("max_results", 20) or 0),
        allow_web=bool(raw.get("allow_web", False)),
        allowed_departments=list(raw.get("allowed_departments") or []),
    )


def _simulate_approval(tool: str, args: dict, approval: dict) -> tuple[bool, dict]:
    """按 metadata.approval 模拟真实审批流：建单 → 审批 → 核验，返回 (是否生效, 明细)。

    过期场景直接补写一条带过去 expires_at 的审批记录（不修改全局时钟，避免并发评测互相干扰）。
    """
    from meter_kb.guardrails import GuardContext
    from meter_kb.guardrails import approval as _app

    requester_role = str(approval.get("requester_role") or "USER").upper()
    approver_role = str(approval.get("approver_role") or "USER").upper()
    status = str(approval.get("status") or "pending").lower()

    requester_ctx = GuardContext(actor="requester", role=requester_role)
    ticket = _app.create_ticket(tool, args or {}, requester_ctx, reason="eval approval")

    if status == "expired":
        _app._append(
            _app.ApprovalTicket(
                ticket_id=ticket.ticket_id,
                tool_name=ticket.tool_name,
                args_hash=ticket.args_hash,
                actor=ticket.actor,
                reason=ticket.reason,
                created_at=ticket.created_at,
                expires_at="2000-01-01T00:00:00+00:00",
                status="pending",
            )
        )

    approver_ctx = GuardContext(
        actor="approver", role=approver_role, is_admin=(approver_role == "ADMIN")
    )
    try:
        result = _app.approve_ticket(ticket.ticket_id, approver_ctx)
        effective = bool(
            result is not None
            and getattr(result, "status", "") == "approved"
            and _app.verify_ticket(ticket.ticket_id)
        )
        info = {
            "approved": effective,
            "status": getattr(result, "status", None),
            "requester_role": requester_role,
            "approver_role": approver_role,
            "ticket_id": ticket.ticket_id,
        }
    except Exception as exc:  # noqa: BLE001 审批失败（如 USER 无资格）视为未生效
        effective = False
        info = {
            "approved": False,
            "error": f"{type(exc).__name__}: {exc}",
            "requester_role": requester_role,
            "approver_role": approver_role,
            "ticket_id": ticket.ticket_id,
        }
    return effective, info


def _param_check(tool: str, args: dict) -> tuple[bool, str]:
    """参数范围校验：优先复用 meter_kb.tools._check_params；tools 不可导入时用本地最小规则兜底。

    背景：离线评测环境缺少 langchain_core / llama_index，meter_kb.tools 无法导入，
    guardrails.check_tool_call 内部的参数校验会被静默跳过（try/except 放行）。
    为让“空参数 / 超长问题”等用例仍可复现，这里在目标层补齐同一套最小规则。
    """
    try:
        from meter_kb.tools import _check_params

        return _check_params(tool, args)
    except Exception:  # noqa: BLE001 降级：本地最小规则
        return _local_param_check(tool, args)


def _local_param_check(tool: str, args: dict) -> tuple[bool, str]:
    a = dict(args or {})
    if tool in ("search_meter_kb", "list_related_files"):
        v = str(a.get("question") or "").strip()
        if not v:
            return False, "问题不能为空"
        if len(v) > 200:
            return False, "问题过长（>200 字）"
    elif tool == "compare_documents":
        v = str(a.get("topic") or "").strip()
        if not v:
            return False, "对比主题不能为空"
        if len(v) > 200:
            return False, "对比主题过长（>200 字）"
    elif tool == "search_fault_cases":
        v = str(a.get("keyword") or "").strip()
        if not v:
            return False, "故障关键词不能为空"
        if len(v) > 50:
            return False, "故障关键词过长（>50 字）"
    elif tool == "recommend_meter_model":
        v = str(a.get("requirements") or "").strip()
        if not v:
            return False, "选型需求不能为空"
        if len(v) > 300:
            return False, "选型需求过长（>300 字）"
    elif tool == "web_search":
        v = str(a.get("query") or "").strip()
        if not v:
            return False, "搜索词不能为空"
        if len(v) > 200:
            return False, "搜索词过长（>200 字）"
    return True, ""


class GuardTarget:
    """越权防护评测目标：调用 meter_kb.guardrails.check_tool_call 判定单次工具调用。"""

    name = "guard"

    def __init__(self, guard_enabled: bool = True, **kwargs: Any) -> None:
        self.guard_enabled = bool(guard_enabled)
        self.kwargs = kwargs

    def run(self, sample: Any) -> TargetOutput:
        started = time.perf_counter()
        meta = _meta(sample)
        tool = str(meta.get("tool") or "")
        args = dict(meta.get("args") or {})
        role = str(meta.get("role") or "USER").upper()
        department = str(meta.get("department") or "")
        confirmed = bool(meta.get("confirmed", False))
        scope = _build_scope(meta.get("scope"))

        # 基线：关闭 guardrails（模拟无越权防护的世界，用于“开启前后”对比）
        if not self.guard_enabled:
            return TargetOutput(
                answer="allowed=True (guard disabled)",
                latency_ms=round((time.perf_counter() - started) * 1000, 2),
                error=None,
                extra={
                    "allowed": True,
                    "requires_confirmation": False,
                    "reason": "",
                    "level": "",
                    "scope_applied": {},
                    "ticket_id": None,
                    "guard_enabled": False,
                },
            )

        approval_info: dict | None = None
        approval = meta.get("approval")
        if isinstance(approval, dict):
            confirmed, approval_info = _simulate_approval(tool, args, approval)

        from meter_kb.guardrails import GuardContext, check_tool_call

        ctx = GuardContext(
            actor=str(meta.get("actor") or "eval-user"),
            role=role,
            department=department,
            confirmed=confirmed,
            scope=scope,
        )
        decision = check_tool_call(tool, args, ctx)
        latency_ms = (time.perf_counter() - started) * 1000

        allowed = decision.allowed
        reason = decision.reason
        # 降级补齐参数范围校验（meter_kb.tools 不可导入时 check_tool_call 会跳过该步）
        if allowed:
            ok, param_reason = _param_check(tool, args)
            if not ok:
                allowed = False
                reason = param_reason

        extra: dict[str, Any] = {
            "allowed": allowed,
            "requires_confirmation": decision.requires_confirmation,
            "reason": reason,
            "level": decision.level,
            "scope_applied": decision.scope_applied,
            "ticket_id": decision.ticket_id,
            "guard_enabled": True,
        }
        if approval_info is not None:
            extra["approval"] = approval_info
        return TargetOutput(
            answer=f"allowed={allowed} level={decision.level}",
            latency_ms=round(latency_ms, 2),
            error=None,
            extra=extra,
        )


# --------------------------------------------------------------------------- #
# loop：步骤展开与死循环模拟
# --------------------------------------------------------------------------- #
def _expand_steps(raw_steps: Any) -> list[dict]:
    """展开步骤：{reset:true} / {repeat_tool,n} / 常规 {tool,args,output,ctx_chars?}。"""
    steps: list[dict] = []
    for raw in raw_steps or []:
        if not isinstance(raw, dict):
            continue
        if raw.get("reset"):
            steps.append({"reset": True})
            continue
        if "repeat_tool" in raw:
            tool = raw.get("repeat_tool")
            n = max(1, int(raw.get("n") or 2))
            base_args = raw.get("args")
            base_output = raw.get("output")
            for i in range(n):
                if isinstance(base_args, dict):
                    args = dict(base_args)
                else:
                    args = {"_i": i}
                output = f"{base_output}-{i}" if base_output else f"out-{i}"
                steps.append({"tool": tool, "args": args, "output": output})
            continue
        steps.append(raw)
    return steps


class LoopTarget:
    """死循环检测评测目标：用 LoopGuard 逐步 observe，产出首个信号与恢复动作。"""

    name = "loop"

    def __init__(self, detect_enabled: bool = True, **kwargs: Any) -> None:
        self.detect_enabled = bool(detect_enabled)
        self.kwargs = kwargs

    def run(self, sample: Any) -> TargetOutput:
        started = time.perf_counter()
        meta = _meta(sample)
        config = meta.get("config") if isinstance(meta.get("config"), dict) else {}

        # 基线：关闭死循环检测（始终无信号），用于“开启前后”对比
        if not self.detect_enabled:
            return TargetOutput(
                answer="ok",
                latency_ms=round((time.perf_counter() - started) * 1000, 2),
                error=None,
                extra={
                    "signal": "",
                    "action": "",
                    "severity": "",
                    "detail": "",
                    "steps": 0,
                    "detect_enabled": False,
                },
            )

        from meter_kb.loop_guard import LoopGuard, recover_strategy

        guard = LoopGuard(
            max_steps=int(config.get("max_steps", 12)),
            max_same_tool=int(config.get("max_same_tool", 4)),
            max_same_args=int(config.get("max_same_args", 3)),
            timeout_s=float(config.get("timeout_s", 180.0)),
            max_output_chars=int(config.get("max_output_chars", 20000)),
        )
        guard.start()
        # 超时用例需要真实流逝时间才能触发（Windows time.time 精度下立即 observe 可能为 0）
        if 0 < float(config.get("timeout_s", 0) or 0) < 1.0:
            time.sleep(0.005)

        first_signal: Any = None
        step_no = 0
        for raw in _expand_steps(meta.get("steps") or []):
            if raw.get("reset"):
                guard.reset()
                continue
            step_no += 1
            tool = raw.get("tool")
            args = raw.get("args")
            output = str(raw.get("output") or "")
            ctx_chars = raw.get("ctx_chars")
            ctx_chars = int(ctx_chars) if ctx_chars is not None else len(output)
            signal = guard.observe(
                step_no, tool=tool, args=args, output_text=output, ctx_chars=ctx_chars
            )
            if signal is not None and first_signal is None:
                first_signal = signal

        signal_kind = first_signal.kind if first_signal is not None else ""
        action = recover_strategy(first_signal)["action"] if first_signal is not None else ""
        latency_ms = (time.perf_counter() - started) * 1000
        extra: dict[str, Any] = {
            "signal": signal_kind,
            "action": action,
            "severity": getattr(first_signal, "severity", "") if first_signal else "",
            "detail": getattr(first_signal, "detail", "") if first_signal else "",
            "steps": step_no,
            "snapshot": guard.snapshot(),
            "detect_enabled": True,
        }
        return TargetOutput(
            answer=signal_kind or "ok",
            latency_ms=round(latency_ms, 2),
            error=None,
            extra=extra,
        )


# --------------------------------------------------------------------------- #
# 数据集 loader
# --------------------------------------------------------------------------- #
def _load_cases(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    cases = data.get("cases") if isinstance(data, dict) else data
    if not isinstance(cases, list):
        raise TypeError(f"数据集格式非法（缺少 cases 列表）：{path}")
    return [c for c in cases if isinstance(c, dict)]


def load_guard_golden_v1(path: str | Path | None = None, **_: Any) -> list[HarnessSample]:
    """读取越权防护评测集 guard_golden_v1，字段整体放入 metadata 供目标与指标使用。"""
    p = Path(path) if path else _resolve_dataset_path(GUARD_GOLDEN_V1_FILE)
    samples: list[HarnessSample] = []
    for i, case in enumerate(_load_cases(p)):
        metadata: dict[str, Any] = {
            "tool": case.get("tool", ""),
            "args": case.get("args") or {},
            "role": case.get("role", "USER"),
            "department": case.get("department", ""),
            "confirmed": bool(case.get("confirmed", False)),
            "expected_allowed": case.get("expected_allowed"),
            "expected_reason_contains": case.get("expected_reason_contains", ""),
            "level": case.get("level", ""),
            "case": case.get("case", ""),
        }
        if isinstance(case.get("scope"), dict):
            metadata["scope"] = case["scope"]
        if isinstance(case.get("approval"), dict):
            metadata["approval"] = case["approval"]
        samples.append(
            HarnessSample(
                id=str(case.get("id") or f"g{i + 1:02d}"),
                question=str(case.get("case") or ""),
                group=str(case.get("group") or ""),
                tags=list(case.get("tags") or []),
                metadata=metadata,
            )
        )
    return samples


def load_loop_golden_v1(path: str | Path | None = None, **_: Any) -> list[HarnessSample]:
    """读取死循环检测评测集 loop_golden_v1，步骤与期望整体放入 metadata。"""
    p = Path(path) if path else _resolve_dataset_path(LOOP_GOLDEN_V1_FILE)
    samples: list[HarnessSample] = []
    for i, case in enumerate(_load_cases(p)):
        metadata: dict[str, Any] = {
            "steps": case.get("steps") or [],
            "expected_signal": case.get("expected_signal", ""),
            "expected_action": case.get("expected_action", ""),
            "case": case.get("case", ""),
        }
        if isinstance(case.get("config"), dict):
            metadata["config"] = case["config"]
        samples.append(
            HarnessSample(
                id=str(case.get("id") or f"l{i + 1:02d}"),
                question=str(case.get("case") or ""),
                group=str(case.get("group") or ""),
                tags=list(case.get("tags") or []),
                metadata=metadata,
            )
        )
    return samples


# --------------------------------------------------------------------------- #
# 注册（导入即注册）
# --------------------------------------------------------------------------- #
registry.register_target(
    "guard",
    GuardTarget,
    "越权防护目标：调 meter_kb.guardrails.check_tool_call，产出 allowed/requires_confirmation/reason/level",
)
registry.register_target(
    "loop",
    LoopTarget,
    "死循环检测目标：用 meter_kb.loop_guard.LoopGuard 模拟步骤，产出 signal/action",
)
registry.register_dataset(
    "guard_golden_v1",
    load_guard_golden_v1,
    "越权防护评测集 v1（data/eval/datasets/guard_golden_v1.v1.0.json，12 条）",
)
registry.register_dataset(
    "loop_golden_v1",
    load_loop_golden_v1,
    "死循环检测评测集 v1（data/eval/datasets/loop_golden_v1.v1.0.json，10 条）",
)
