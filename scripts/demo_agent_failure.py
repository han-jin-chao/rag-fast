"""Agent 失败处理演示脚本（电表知识库 RAG 平台 · 项目 A）。

用途
----
逐条「真跑」多 Agent 失败处理契约（``meter_kb.multiagent.failure``）的三层错误
处理，验证面试答案里宣称的能力确实落地，而不是纸上谈兵：

  · 第一层「可恢复重试」：搜索 API 超时 → retry（最多 ``MAX_RETRIES`` 次）；
  · 第二层「重试耗尽降级」：连续失败超过上限 → skip（用已有信息出报告）；
  · 第三层「兜底终止」：不可恢复错误 / 轮次上限 / 成本上限 → terminate；
  · 节点守卫：``node_guard`` 包裹 async 节点，异常不炸图，回传 supervisor。

运行::

    python scripts/demo_agent_failure.py

纯标准库 + asyncio 实现，不发起任何网络请求、不调用 LLM（异常均由本地构造）。

契约兼容 / 降级策略
-------------------
契约由另一并行任务实现，可能尚未落盘。本脚本启动时探测
``meter_kb.multiagent.failure``：

  · 若已就绪 → 优先调用真实契约（``classify_failure`` / ``decide_failure_action``
    / ``node_guard`` / ``build_failure_summary`` / ``failure_to_llm_text``）；
  · 若未就绪（当前）→ 打印「降级模式」，改用脚本内置的最小实现，**API 与契约
    完全对齐**（``classify_failure`` 返回 ``(error_type, recoverable)``、
    ``FailureRecord`` 用 ``attempt`` 字段、``RetryPolicy`` 内部计数等），保证演示
    可复现且行为一致。

探测时会先尝试正常包导入；若因 ``multiagent/__init__.py`` 依赖 langgraph 而失败，
则直接按文件路径加载 ``failure.py``（绕过包初始化），仍失败才降级。

降级只影响实现来源，不影响 6 个场景的演示逻辑；任一场景异常均被隔离，不影响其余场景。
"""

from __future__ import annotations

import asyncio
import functools
import importlib.util
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

# 允许从任意 cwd 运行：把仓库根加入 import 路径
_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

# Windows 控制台中文不乱码
try:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
except Exception:  # noqa: BLE001
    pass


# --------------------------------------------------------------------------- #
# 契约探测：优先真实 failure.py，未就绪则降级
# --------------------------------------------------------------------------- #
_CONTRACT_NAMES = (
    "MAX_RETRIES", "DEFAULT_MAX_ITERATIONS", "DEFAULT_COST_LIMIT",
    "FailureRecord", "RetryPolicy", "CostTracker",
    "classify_failure", "node_guard", "build_failure_summary",
    "failure_to_llm_text", "decide_failure_action",
)


def _has_contract(mod) -> bool:
    return mod is not None and all(hasattr(mod, n) for n in _CONTRACT_NAMES)


def _load_contract():
    """探测并加载真实 failure 契约；返回模块或 None。

    1) 正常包导入（``from meter_kb.multiagent import failure``）；
    2) 若因 ``multiagent/__init__.py`` 依赖 langgraph 失败，直接按文件路径加载，
       绕过包初始化；仍失败返回 None（降级）。
    """
    try:
        from meter_kb.multiagent import failure as mod  # type: ignore

        if _has_contract(mod):
            return mod
    except Exception:  # noqa: BLE001
        pass

    path = _REPO_ROOT / "meter_kb" / "multiagent" / "failure.py"
    if path.exists():
        name = "meter_kb_multiagent_failure"
        try:
            spec = importlib.util.spec_from_file_location(name, path)
            mod = importlib.util.module_from_spec(spec)
            # 必须先登记到 sys.modules，否则 @dataclass 解析 cls.__module__ 会失败
            sys.modules[name] = mod
            spec.loader.exec_module(mod)  # type: ignore[union-attr]
            if _has_contract(mod):
                return mod
        except Exception:  # noqa: BLE001
            sys.modules.pop(name, None)
    return None


_REAL = _load_contract()
MODE = "contract" if _REAL is not None else "fallback"


# --------------------------------------------------------------------------- #
# 内置最小实现（契约未就绪时的降级；API 与契约完全对齐）
# --------------------------------------------------------------------------- #
MAX_RETRIES = 2
DEFAULT_MAX_ITERATIONS = 10
DEFAULT_COST_LIMIT = 0.5

# 归一化规则：按优先级从高到低匹配（与契约一致）
_FAILURE_RULES: tuple[tuple[str, bool, str], ...] = (
    ("timeout", True, r"timeout|timed out|超时"),
    ("network", True, r"connect|network|connection|连接"),
    ("rate_limit", True, r"429|rate limit|限流"),
    ("auth", False, r"401|403|auth|权限|鉴权"),
    ("not_found", False, r"not found|404|不存在"),
    ("server_error", True, r"5\d\d|server error|服务"),
    ("bad_request", False, r"4\d\d|bad request|参数"),
)
_FAILURE_RULES_COMPILED = tuple(
    (etype, recoverable, re.compile(pattern, re.IGNORECASE))
    for etype, recoverable, pattern in _FAILURE_RULES
)


def _now_iso() -> str:
    """当前时间的 ISO 字符串（秒级）。"""
    return datetime.now().isoformat(timespec="seconds")


@dataclass
class FailureRecord:
    """一次节点失败的记录（降级实现，字段与契约对齐）。"""

    agent: str
    error_type: str
    message: str
    attempt: int
    at: str
    recoverable: bool = True
    action: str = "retry"

    def to_dict(self) -> dict:
        return {
            "agent": self.agent,
            "error_type": self.error_type,
            "message": self.message,
            "attempt": self.attempt,
            "at": self.at,
            "recoverable": self.recoverable,
            "action": self.action,
        }


class RetryPolicy:
    """按 Agent 统计尝试次数，控制单节点重试上限（降级实现）。"""

    def __init__(self, max_retries: int = MAX_RETRIES):
        self.max_retries = int(max_retries)
        self._attempts: dict[str, int] = {}

    def can_retry(self, agent: str) -> bool:
        # 与契约一致：已尝试次数 <= max_retries（2 次重试 = 共 3 次尝试）
        return self.attempts(agent) <= self.max_retries

    def next_attempt(self, agent: str) -> int:
        n = self._attempts.get(agent, 0) + 1
        self._attempts[agent] = n
        return n

    def attempts(self, agent: str) -> int:
        return self._attempts.get(agent, 0)

    def reset(self, agent: str | None = None) -> None:
        if agent is None:
            self._attempts.clear()
        else:
            self._attempts.pop(agent, None)


class CostTracker:
    """累计成本并按上限判定是否兜底（降级实现，limit<=0 表示不限制）。"""

    def __init__(self, limit: float = DEFAULT_COST_LIMIT):
        self.limit = float(limit)
        self._total = 0.0

    def add(self, amount: float) -> float:
        self._total += float(amount or 0.0)
        return self._total

    @property
    def total(self) -> float:
        return self._total

    def exceeded(self) -> bool:
        return self.limit > 0 and self._total >= self.limit

    def remaining(self) -> float:
        if self.limit <= 0:
            return float("inf")
        return self.limit - self._total

    def ratio(self) -> float:
        if self.limit <= 0:
            return 0.0
        return self._total / self.limit


def classify_failure(exc: BaseException) -> tuple[str, bool]:
    """把异常归一化为 (error_type, recoverable)（降级实现，规则与契约一致）。"""
    text = f"{type(exc).__name__} {exc}"
    for error_type, recoverable, pattern in _FAILURE_RULES_COMPILED:
        if pattern.search(text):
            return error_type, recoverable
    return "unknown", True


def node_guard(agent_name: str):
    """节点守卫（降级）：异常不抛出，转为失败记录交回 Supervisor。"""

    def decorator(func):
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            try:
                return await func(*args, **kwargs)
            except Exception as exc:  # noqa: BLE001 单节点失败不得崩整图
                state = args[0] if args else kwargs.get("state")
                error_type, recoverable = classify_failure(exc)
                attempt = 1
                if state is not None:
                    try:
                        retry_policy = state.get("retry_policy")
                    except Exception:  # noqa: BLE001
                        retry_policy = None
                    if retry_policy is not None:
                        try:
                            attempt = int(retry_policy.next_attempt(agent_name))
                        except Exception:  # noqa: BLE001
                            attempt = 1
                record = FailureRecord(
                    agent=agent_name,
                    error_type=error_type,
                    message=str(exc)[:300],
                    attempt=attempt,
                    at=_now_iso(),
                    recoverable=recoverable,
                )
                record_dict = record.to_dict()
                errors: list = []
                if state is not None:
                    try:
                        errors = state.get("errors") or []
                        errors.append(record_dict)
                        state["errors"] = errors
                    except Exception:  # noqa: BLE001
                        errors = [record_dict]
                else:
                    errors = [record_dict]
                return {"errors": errors, "next": "supervisor", "last_error": record_dict}

        return wrapper

    return decorator


def build_failure_summary(errors: list[dict]) -> str:
    """把失败记录渲染为 Markdown 表格摘要（降级实现，格式与契约一致）。"""
    if not errors:
        return "（无失败记录）"
    lines = [
        "| Agent | 类型 | 尝试次数 | 是否可恢复 | 动作 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for e in errors:
        agent = e.get("agent", "?")
        error_type = e.get("error_type", "?")
        attempt = e.get("attempt", "?")
        recoverable = "是" if e.get("recoverable", True) else "否"
        action = e.get("action", "-")
        lines.append(f"| {agent} | {error_type} | {attempt} | {recoverable} | {action} |")
    return "\n".join(lines)


def failure_to_llm_text(errors: list[dict]) -> str:
    """给 Supervisor 的紧凑文本（降级实现，格式与契约一致）。"""
    if not errors:
        return ""
    parts: list[str] = []
    for e in errors:
        agent = e.get("agent", "?")
        attempt = e.get("attempt", "?")
        error_type = e.get("error_type", "?")
        tag = "可重试" if e.get("recoverable", True) else "不可恢复"
        parts.append(f"节点 {agent} 第{attempt}次失败：{error_type}（{tag}）")
    return "；".join(parts)


def decide_failure_action(
    record: FailureRecord,
    retry_policy: RetryPolicy,
    iterations: int,
    max_iterations: int,
    cost_tracker: CostTracker | None = None,
) -> dict:
    """依据失败记录 + 轮次 + 成本决定 retry / skip / terminate（降级实现）。

    优先级：成本兜底 → 轮次兜底 → 不可恢复 → 可重试 → 跳过。
    """
    agent = record.agent
    if cost_tracker is not None and cost_tracker.exceeded():
        return {
            "action": "terminate",
            "reason": f"累计成本超限（{cost_tracker.total:.4f} / 上限 {cost_tracker.limit}）",
            "next": "finalize",
            "target_agent": agent,
        }
    if iterations >= max_iterations:
        return {
            "action": "terminate",
            "reason": f"达到最大轮次（{iterations}/{max_iterations}）",
            "next": "finalize",
            "target_agent": agent,
        }
    if not record.recoverable:
        return {
            "action": "terminate",
            "reason": f"不可恢复错误：{record.error_type}",
            "next": "finalize",
            "target_agent": agent,
        }
    if retry_policy.can_retry(agent):
        return {
            "action": "retry",
            "reason": f"可恢复错误（{record.error_type}），第 {record.attempt} 次尝试",
            "next": agent,
            "target_agent": agent,
        }
    return {
        "action": "skip",
        "reason": f"超过最大重试次数（{retry_policy.max_retries}），跳过该节点",
        "next": "write",
        "target_agent": agent,
    }


# --------------------------------------------------------------------------- #
# 契约就绪时：把公开符号替换为真实实现（API 已对齐，无需适配层）
# --------------------------------------------------------------------------- #
if _REAL is not None:
    MAX_RETRIES = getattr(_REAL, "MAX_RETRIES", MAX_RETRIES)
    DEFAULT_MAX_ITERATIONS = getattr(
        _REAL, "DEFAULT_MAX_ITERATIONS", DEFAULT_MAX_ITERATIONS
    )
    DEFAULT_COST_LIMIT = getattr(_REAL, "DEFAULT_COST_LIMIT", DEFAULT_COST_LIMIT)
    FailureRecord = _REAL.FailureRecord  # type: ignore[assignment,misc]
    RetryPolicy = _REAL.RetryPolicy  # type: ignore[assignment,misc]
    CostTracker = _REAL.CostTracker  # type: ignore[assignment,misc]
    classify_failure = _REAL.classify_failure  # type: ignore[assignment]
    node_guard = _REAL.node_guard  # type: ignore[assignment]
    build_failure_summary = _REAL.build_failure_summary  # type: ignore[assignment]
    failure_to_llm_text = _REAL.failure_to_llm_text  # type: ignore[assignment]
    decide_failure_action = _REAL.decide_failure_action  # type: ignore[assignment]


# --------------------------------------------------------------------------- #
# 展示工具
# --------------------------------------------------------------------------- #
ALL_ERRORS: list[dict] = []  # 汇总所有场景的失败记录（to_dict 形态）


def _get(obj, name, default=None):
    """从 dict 或对象上取字段，兼容真实契约的多种返回形态。"""
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _rec_fields(rec) -> dict:
    """把（真实或内置）失败记录归一化为展示字段。"""
    return {
        "agent": str(_get(rec, "agent", "") or ""),
        "error_type": str(_get(rec, "error_type", "") or ""),
        "message": str(_get(rec, "message", "") or ""),
        "recoverable": bool(_get(rec, "recoverable", True)),
        "attempt": int(_get(rec, "attempt", 0) or 0),
        "action": str(_get(rec, "action", "") or ""),
    }


def _record_line(rec) -> str:
    f = _rec_fields(rec)
    return (f"{f['agent']} 节点 · {f['error_type']} · "
            f"{'可恢复' if f['recoverable'] else '不可恢复'} · 第 {f['attempt']} 次尝试 · "
            f"错误：{f['message']}")


def _decision_line(dec: dict) -> str:
    return f"action={dec['action']} · next={dec['next']} · reason={dec['reason']}"


def _show(idx: int, name: str, trigger: str, record_line: str,
          decision_line: str, final_action: str) -> None:
    print(f"\n【场景 {idx}】{name}")
    print(f"  触发方式：{trigger}")
    print(f"  失败记录：{record_line}")
    print(f"  Supervisor 决策：{decision_line}")
    print(f"  最终动作：{final_action}")


def _new_record(agent: str, exc: BaseException, attempt: int) -> FailureRecord:
    """按契约构造失败记录（分类结果来自 classify_failure）。"""
    error_type, recoverable = classify_failure(exc)
    return FailureRecord(agent=agent, error_type=error_type, message=str(exc),
                         attempt=attempt, at=_now_iso(), recoverable=recoverable)


def _commit(record: FailureRecord, dec: dict) -> None:
    """把决策写回记录并登记到全局汇总。"""
    try:
        record.action = dec["action"]
    except Exception:  # noqa: BLE001
        pass
    try:
        ALL_ERRORS.append(record.to_dict())
    except Exception:  # noqa: BLE001
        pass


# --------------------------------------------------------------------------- #
# 场景 1：搜索 API 超时（可恢复）→ retry
# --------------------------------------------------------------------------- #
def scenario_1() -> dict:
    policy = RetryPolicy()
    exc = TimeoutError("search api timeout")
    rec = _new_record("research", exc, attempt=1)
    dec = decide_failure_action(rec, policy, iterations=1,
                                max_iterations=DEFAULT_MAX_ITERATIONS)
    _commit(rec, dec)
    _show(1, "搜索 API 超时（可恢复）",
          "research 节点抛 TimeoutError('search api timeout')",
          _record_line(rec), _decision_line(dec),
          f"{dec['action']} → next={dec['next']}（重试同一节点）")
    return {"name": "搜索API超时", "error_type": rec.error_type,
            "recoverable": rec.recoverable, "attempts": rec.attempt,
            "decision": dec["action"], "next": dec["next"]}


# --------------------------------------------------------------------------- #
# 场景 2：重试 2 次仍失败 → skip
# --------------------------------------------------------------------------- #
def scenario_2() -> dict:
    """同一 research 节点连续失败：第 1、2 次 retry，第 3 次 skip（最多重试 2 次）。

    计数口径与 ``node_guard`` 一致：每次失败先登记一次尝试（``next_attempt``），
    ``can_retry`` = 已尝试次数 <= max_retries。因此 ``max_retries=2`` 对应
    「首次 + 2 次重试 = 共 3 次尝试」，第 3 次失败时 can_retry 为 False → skip。
    """
    policy = RetryPolicy()
    exc = TimeoutError("search api timeout")
    steps: list[tuple[int, dict]] = []
    last_rec = None
    for _ in range(MAX_RETRIES + 2):  # 最多尝试 4 次，正常在第 3 次 skip 后跳出
        attempt = policy.next_attempt("research")
        rec = _new_record("research", exc, attempt=attempt)
        dec = decide_failure_action(rec, policy, iterations=1,
                                    max_iterations=DEFAULT_MAX_ITERATIONS)
        _commit(rec, dec)
        steps.append((attempt, dec))
        last_rec = rec
        if dec["action"] != "retry":
            break

    progression = " → ".join(f"第{i}次 {d['action']}" for i, d in steps)
    dec3 = steps[-1][1]
    _show(2, "重试 2 次仍失败（重试耗尽降级）",
          "同一 research 节点连续失败 3 次（TimeoutError）",
          f"research 节点 · {last_rec.error_type} · 连续失败 3 次",
          f"{progression}（第 3 次触发 skip）",
          f"{dec3['action']} → next={dec3['next']}（用已有信息出报告）")
    return {"name": "重试耗尽", "error_type": last_rec.error_type,
            "recoverable": last_rec.recoverable, "attempts": last_rec.attempt,
            "decision": dec3["action"], "next": dec3["next"]}


# --------------------------------------------------------------------------- #
# 场景 3：不可恢复错误 → terminate
# --------------------------------------------------------------------------- #
def scenario_3() -> dict:
    policy = RetryPolicy()
    exc = Exception("400 bad request: invalid param")
    rec = _new_record("research", exc, attempt=1)
    dec = decide_failure_action(rec, policy, iterations=1,
                                max_iterations=DEFAULT_MAX_ITERATIONS)
    _commit(rec, dec)
    _show(3, "不可恢复错误（4xx 客户端错误）",
          "research 节点抛 Exception('400 bad request: invalid param')",
          _record_line(rec), _decision_line(dec),
          f"{dec['action']} → next={dec['next']}（终止本轮，不重试）")
    return {"name": "不可恢复错误", "error_type": rec.error_type,
            "recoverable": rec.recoverable, "attempts": rec.attempt,
            "decision": dec["action"], "next": dec["next"]}


# --------------------------------------------------------------------------- #
# 场景 4：轮次兜底 → terminate
# --------------------------------------------------------------------------- #
def scenario_4() -> dict:
    policy = RetryPolicy()
    exc = TimeoutError("search api timeout")
    rec = _new_record("research", exc, attempt=1)
    dec = decide_failure_action(rec, policy,
                                iterations=DEFAULT_MAX_ITERATIONS,
                                max_iterations=DEFAULT_MAX_ITERATIONS)
    _commit(rec, dec)
    _show(4, "轮次兜底（达到最大迭代轮次）",
          f"iterations={DEFAULT_MAX_ITERATIONS}、max_iterations={DEFAULT_MAX_ITERATIONS}",
          _record_line(rec), _decision_line(dec),
          f"{dec['action']} → next={dec['next']}（轮次兜底，强制终止）")
    return {"name": "轮次兜底", "error_type": rec.error_type,
            "recoverable": rec.recoverable, "attempts": rec.attempt,
            "decision": dec["action"], "next": dec["next"]}


# --------------------------------------------------------------------------- #
# 场景 5：成本兜底 → terminate
# --------------------------------------------------------------------------- #
def scenario_5() -> dict:
    policy = RetryPolicy()
    tracker = CostTracker(DEFAULT_COST_LIMIT)  # 预算 0.5
    tracker.add(0.3)
    tracker.add(0.3)  # 累计 0.6 > 0.5
    exc = TimeoutError("search api timeout")
    rec = _new_record("research", exc, attempt=1)
    dec = decide_failure_action(rec, policy, iterations=1,
                                max_iterations=DEFAULT_MAX_ITERATIONS,
                                cost_tracker=tracker)
    _commit(rec, dec)
    _show(5, "成本兜底（累计成本超预算）",
          f"CostTracker({DEFAULT_COST_LIMIT}) 累加到 {tracker.total:.2f}",
          _record_line(rec), _decision_line(dec),
          f"{dec['action']} → next={dec['next']}（成本兜底，强制终止）")
    return {"name": "成本兜底", "error_type": rec.error_type,
            "recoverable": rec.recoverable, "attempts": rec.attempt,
            "decision": dec["action"], "next": dec["next"]}


# --------------------------------------------------------------------------- #
# 场景 6：节点守卫不崩图
# --------------------------------------------------------------------------- #
def scenario_6() -> dict:
    @node_guard("research")
    async def fake_node(state):
        raise RuntimeError("检索节点内部异常：索引连接失败")

    state = {"task": "演示节点守卫", "errors": [], "iterations": 1}
    out = asyncio.run(fake_node(state))

    errors = out.get("errors") or state.get("errors") or []
    next_node = out.get("next") or "supervisor"
    last_error = out.get("last_error")
    if isinstance(last_error, dict):
        last_error_str = f"{last_error.get('error_type')}: {last_error.get('message')}"
    else:
        last_error_str = str(last_error or "（无）")

    rec = errors[-1] if errors else None
    f = _rec_fields(rec) if rec is not None else {}
    if isinstance(rec, dict):
        rec["action"] = "guard"  # 守卫动作记为「回传调度」
    if rec is not None:
        try:
            ALL_ERRORS.append(rec.to_dict() if hasattr(rec, "to_dict") else rec)
        except Exception:  # noqa: BLE001
            pass

    _show(6, "节点守卫不崩图（node_guard）",
          "node_guard('research')(fake_node) 包裹抛异常的 async 节点，asyncio.run 调用",
          _record_line(rec) if rec is not None else "（未捕获到失败记录）",
          f"action=guard · next={next_node} · reason=节点守卫捕获异常，回传 supervisor",
          f"不抛异常，返回 errors={len(errors)} 条 · next={next_node} · last_error={last_error_str}")
    return {"name": "节点守卫", "error_type": f.get("error_type", "-"),
            "recoverable": f.get("recoverable", False),
            "attempts": f.get("attempt", 0), "decision": "guard", "next": next_node}


SCENARIOS = [
    ("场景 1：搜索 API 超时（可恢复）", scenario_1),
    ("场景 2：重试 2 次仍失败", scenario_2),
    ("场景 3：不可恢复错误", scenario_3),
    ("场景 4：轮次兜底", scenario_4),
    ("场景 5：成本兜底", scenario_5),
    ("场景 6：节点守卫不崩图", scenario_6),
]


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def _run_scenario(title: str, func) -> dict:
    print("\n" + "=" * 60)
    print(title)
    print("-" * 60)
    try:
        return func()
    except Exception as exc:  # noqa: BLE001 任一场景异常不影响后续
        print(f"[异常] {title} 执行失败：{type(exc).__name__}: {exc}")
        return {"name": title.split("：", 1)[-1], "error_type": "场景异常",
                "recoverable": False, "attempts": 0,
                "decision": "error", "next": "-"}


def _print_summary_table(results: list[dict]) -> None:
    print("\n" + "=" * 70)
    print("汇总对比表")
    print("-" * 70)
    print("场景 | 错误类型 | 可恢复 | 尝试次数 | 决策 | next")
    print("-" * 70)
    for r in results:
        print(f"{r['name']} | {r['error_type']} | "
              f"{'是' if r['recoverable'] else '否'} | {r['attempts']} | "
              f"{r['decision']} | {r['next']}")
    print("-" * 70)


def main() -> None:
    print("=" * 60)
    print("电表知识库 RAG 平台 · Agent 失败处理演示（三层错误处理）")
    print("=" * 60)
    if MODE == "fallback":
        print("[降级模式] 未检测到可用的 meter_kb.multiagent.failure 契约，"
              "使用脚本内置的最小实现（API 与契约对齐）。")
    else:
        print("[契约模式] 检测到 meter_kb.multiagent.failure，使用真实契约实现。")
    print(f"常量：MAX_RETRIES={MAX_RETRIES}  "
          f"DEFAULT_MAX_ITERATIONS={DEFAULT_MAX_ITERATIONS}  "
          f"DEFAULT_COST_LIMIT={DEFAULT_COST_LIMIT}")

    results: list[dict] = []
    for title, func in SCENARIOS:
        results.append(_run_scenario(title, func))

    # 完整 Markdown 汇总
    print("\n" + "=" * 60)
    print("build_failure_summary(errors) —— 完整 Markdown")
    print("-" * 60)
    print(build_failure_summary(ALL_ERRORS))

    # 给 LLM 的文本
    print("\n" + "=" * 60)
    print("failure_to_llm_text(errors) —— 文本")
    print("-" * 60)
    print(failure_to_llm_text(ALL_ERRORS))

    _print_summary_table(results)
    print("\n全部场景完成")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
