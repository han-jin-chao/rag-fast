"""多 Agent 协作的失败处理基础模块（纯标准库）。

支撑面试口径的三层错误处理：
  1) 节点级 try-catch：`node_guard` 装饰器包住每个 async 节点，单节点失败不崩整图，
     失败信息落进 `state["errors"]` 并把控制权交回 Supervisor；
  2) Supervisor 感知 error 决策：`decide_failure_action` 依据错误类型 / 重试策略 /
     轮次 / 成本给出 retry / skip / terminate；
  3) 全局兜底：`RetryPolicy` 限制单节点重试次数，`CostTracker` 做成本上限兜底，
     轮次兜底由 `DEFAULT_MAX_ITERATIONS` + `iterations` 判定。

本模块不依赖 LangGraph / LLM，只做纯逻辑，便于单测与复用。
"""

from __future__ import annotations

import functools
import re
from dataclasses import dataclass
from datetime import datetime

# --------------------------------------------------------------------------- #
# 常量
# --------------------------------------------------------------------------- #
# 单个 Agent 最多重试次数
MAX_RETRIES = 2
# 全局最大轮次兜底（面试口径「默认十轮」）
DEFAULT_MAX_ITERATIONS = 10
# 成本上限（人民币）；0 表示不限制
DEFAULT_COST_LIMIT = 0.5

# 归一化错误类型
ERROR_TYPES = (
    "timeout",
    "network",
    "rate_limit",
    "server_error",
    "bad_request",
    "auth",
    "not_found",
    "unknown",
)

# 归一化规则：按优先级从高到低匹配（先匹配更具体的状态码，避免 404/401 被 4\d\d 抢先）
# 每项：(error_type, recoverable, 正则)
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


# --------------------------------------------------------------------------- #
# 数据类
# --------------------------------------------------------------------------- #
@dataclass
class FailureRecord:
    """一次节点失败的记录。"""

    agent: str  # 失败的节点名
    error_type: str  # 归一化类型
    message: str  # 原始异常信息（截断到 300 字）
    attempt: int  # 第几次尝试（1 起）
    at: str  # ISO 时间
    recoverable: bool = True
    action: str = "retry"  # retry | skip | terminate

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


# --------------------------------------------------------------------------- #
# 重试策略
# --------------------------------------------------------------------------- #
class RetryPolicy:
    """按 Agent 统计尝试次数，控制单节点重试上限。"""

    def __init__(self, max_retries: int = MAX_RETRIES):
        self.max_retries = int(max_retries)
        self._attempts: dict[str, int] = {}

    def can_retry(self, agent: str) -> bool:
        """该 agent 是否还能再试一次：已尝试次数 <= max_retries。

        ``attempts`` 统计「已发生的尝试次数」（由 node_guard 每次失败时 +1），
        因此 ``max_retries=2`` 表示「首次 + 最多 2 次重试 = 共 3 次尝试」：
        第 1 次失败（attempts=1）可重试、第 2 次失败（attempts=2）可重试、
        第 3 次失败（attempts=3）用尽 → skip。
        """
        return self.attempts(agent) <= self.max_retries

    def next_attempt(self, agent: str) -> int:
        """返回本次尝试序号（1 起）并 +1。"""
        n = self._attempts.get(agent, 0) + 1
        self._attempts[agent] = n
        return n

    def attempts(self, agent: str) -> int:
        return self._attempts.get(agent, 0)

    def reset(self, agent: str | None = None) -> None:
        """清空某 agent 或全部。"""
        if agent is None:
            self._attempts.clear()
        else:
            self._attempts.pop(agent, None)


# --------------------------------------------------------------------------- #
# 成本追踪
# --------------------------------------------------------------------------- #
class CostTracker:
    """累计成本并按上限判定是否兜底（limit<=0 表示不限制）。"""

    def __init__(self, limit: float = DEFAULT_COST_LIMIT):
        self.limit = float(limit)
        self._total = 0.0

    def add(self, amount: float) -> float:
        """累加成本并返回累计值。"""
        self._total += float(amount or 0.0)
        return self._total

    @property
    def total(self) -> float:
        return self._total

    def exceeded(self) -> bool:
        """limit>0 且 total>=limit。"""
        return self.limit > 0 and self._total >= self.limit

    def remaining(self) -> float:
        """剩余额度；limit<=0 返回 inf。"""
        if self.limit <= 0:
            return float("inf")
        return self.limit - self._total

    def ratio(self) -> float:
        """已用占比 total/limit；limit<=0 返回 0.0。"""
        if self.limit <= 0:
            return 0.0
        return self._total / self.limit


# --------------------------------------------------------------------------- #
# 失败分类
# --------------------------------------------------------------------------- #
def classify_failure(exc: BaseException) -> tuple[str, bool]:
    """把异常归一化为 (error_type, recoverable)。

    依据异常类名 + 消息文本做正则匹配；未命中任何规则时返回 ("unknown", True)
    （默认可重试，符合「先重试一次」的口径）。
    """
    text = f"{type(exc).__name__} {exc}"
    for error_type, recoverable, pattern in _FAILURE_RULES_COMPILED:
        if pattern.search(text):
            return error_type, recoverable
    return "unknown", True


# --------------------------------------------------------------------------- #
# 节点级守卫
# --------------------------------------------------------------------------- #
def node_guard(agent_name: str):
    """装饰 async 节点函数：异常不抛出，转为失败记录交回 Supervisor。

    行为：
      · 正常执行 → 原样返回节点结果；
      · 抛异常   → 构造 FailureRecord（attempt 取自 state["retry_policy"]，无则 1），
                   追加到 state["errors"]，返回
                   {"errors": [...], "next": "supervisor", "last_error": rec.to_dict()}；
      · 绝不抛异常（保证单节点失败不崩整图）。
    """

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
                    except Exception:  # noqa: BLE001 state 形态异常时降级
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


# --------------------------------------------------------------------------- #
# 摘要 / 展示
# --------------------------------------------------------------------------- #
def build_failure_summary(errors: list[dict]) -> str:
    """把失败记录渲染为 Markdown 表格摘要。"""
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
    """给 Supervisor 的紧凑文本，例如：
    「节点 research 第1次失败：timeout（可重试）；节点 write 第2次失败：bad_request（不可恢复）」
    """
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


# --------------------------------------------------------------------------- #
# Supervisor 决策
# --------------------------------------------------------------------------- #
def decide_failure_action(
    record: FailureRecord,
    retry_policy: RetryPolicy,
    iterations: int,
    max_iterations: int,
    cost_tracker: CostTracker | None = None,
) -> dict:
    """根据失败记录 + 轮次 + 成本，决定 retry / skip / terminate。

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
