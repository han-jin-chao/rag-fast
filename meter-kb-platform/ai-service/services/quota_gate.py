"""配额闸门：把「限流 + 配额 + 预扣结算」收口到一个入口，供 chat / agents 路由调用。

职责：
  · 判定：模型白名单 → 周期配额 → TPM → RPM → 在飞并发（`meter_kb.quotas.policy`）；
  · 预扣：放行时按「问题 token + 预留输出 token」占住配额，请求结束按实际用量结算退差额；
  · 降级：周期配额超额且配置了降级模型时返回 `degrade`，由调用方切换轻量模型；
  · 计数：默认进程内滑动窗口；`QUOTA.backend=redis` 时用 Redis + Lua 做多副本共享计数。

为什么放在 ai-service 而不是 meter_kb：
  · 需要读 `TokenStore`（配额已用量）与当前用户身份，属于服务层编排；
  · `meter_kb.quotas` 保持纯逻辑、可单测，不依赖 FastAPI / 数据库。
"""

from __future__ import annotations

from typing import Any

from meter_kb.config import CHAT, QUOTA
from meter_kb.quotas.ledger import ReservationLedger
from meter_kb.quotas.policy import QuotaPolicy
from meter_kb.quotas.window import SlidingWindowCounter

__all__ = ["QuotaGate", "get_gate", "reset_gate"]

_GATE: "QuotaGate | None" = None


def _build_counter():
    """按配置构建计数器：redis 可用则分布式，否则进程内滑动窗口。"""
    window = float(QUOTA.get("window_s") or 60)
    if (QUOTA.get("backend") or "").lower() == "redis":
        try:
            from meter_kb.quotas.redis_window import RedisSlidingWindow, build_client, is_available

            if is_available():
                client = build_client(QUOTA.get("redis_url") or "")
                if client is not None:
                    return RedisSlidingWindow(client, window)
        except Exception:  # noqa: BLE001 Redis 不可用时退回本地窗口
            pass
    return SlidingWindowCounter(window)


def _period_usage(user_id: str) -> tuple[int, int]:
    """该用户当前周期的 (已用 token, 配额)；配额中心不可用时返回 (0, 0) 表示不限制。"""
    try:
        from meter_kb.token_meter import get_store
        from meter_kb.token_meter.quota import get_or_create

        store = get_store()
        if store is None or not user_id:
            return 0, 0
        row = get_or_create(store, user_id)
        key = store.period_key(row["period"])
        used = 0 if row["period_key"] != key else int(row["used"])
        return used, int(row["quota"])
    except Exception:  # noqa: BLE001 配额中心故障时不做周期拦截
        return 0, 0


class QuotaGate:
    """配额闸门（单例，由 `get_gate()` 获取）。"""

    def __init__(self, *, counter: Any = None, ledger: ReservationLedger | None = None):
        self.enabled = bool(QUOTA.get("enabled", True))
        self.counter = counter if counter is not None else _build_counter()
        self.ledger = ledger or ReservationLedger(float(QUOTA.get("reserve_ttl_s") or 600))
        self._in_flight: dict[str, int] = {}
        self.policy = QuotaPolicy(
            rpm_per_user=int(QUOTA.get("rpm_per_user") or 0),
            tpm_per_user=int(QUOTA.get("tpm_per_user") or 0),
            concurrency_per_user=int(QUOTA.get("concurrency_per_user") or 0),
            alert_ratio=float(QUOTA.get("alert_ratio") or 0.8),
            over_quota_action=str(QUOTA.get("over_quota_action") or "reject"),
            degrade_model=str(QUOTA.get("degrade_model") or ""),
            window_s=float(QUOTA.get("window_s") or 60),
            counter=self.counter,
            period_usage=_period_usage,
        )
        self.degrade_model = str(QUOTA.get("degrade_model") or "").strip()
        self.reserve_output_tokens = int(QUOTA.get("reserve_output_tokens") or 0)

    # ------------------------------------------------------------------ #
    # 准入
    # ------------------------------------------------------------------ #
    def estimate(self, text: str) -> int:
        """预扣用的 token 估算：问题 token + 预留输出。"""
        try:
            from meter_kb.token_meter import count_tokens

            prompt = int(count_tokens(text or ""))
        except Exception:  # noqa: BLE001 估算失败按字符兜底
            prompt = max(len(text or "") // 3, 0)
        return prompt + self.reserve_output_tokens

    def admit(self, *, user_id: str, question: str, model: str = "") -> tuple[Any, str | None]:
        """判定 + 预扣。返回 (decision, reservation_id)；拒绝时 reservation_id 为 None。"""
        if not self.enabled:
            return _allow("配额未启用"), None

        est = self.estimate(question)
        decision = self.policy.evaluate(
            user_id=user_id or "anonymous",
            est_tokens=est,
            model=model or CHAT.get("model", ""),
            in_flight=self._in_flight.get(user_id or "anonymous", 0),
        )
        if decision.action == "reject":
            return decision, None
        reservation = self.ledger.reserve(
            user_id or "anonymous", est, model=model or CHAT.get("model", ""), scene="llm"
        )
        self._in_flight[user_id or "anonymous"] = self._in_flight.get(user_id or "anonymous", 0) + 1
        return decision, reservation["id"]

    # ------------------------------------------------------------------ #
    # 结算
    # ------------------------------------------------------------------ #
    def finish(self, reservation_id: str | None, user_id: str, actual_tokens: int = 0,
               *, failed: bool = False) -> dict:
        """请求结束：成功按实际结算，失败释放预扣。返回结算明细（便于前端展示）。"""
        key = user_id or "anonymous"
        self._in_flight[key] = max(self._in_flight.get(key, 0) - 1, 0)
        if not reservation_id:
            return {"status": "skipped"}
        if failed:
            return self.ledger.release(reservation_id)
        return self.ledger.settle(reservation_id, max(int(actual_tokens or 0), 0))

    def snapshot(self) -> dict:
        """配额运行态：窗口计数、预扣账本、在飞并发。"""
        stats = {}
        try:
            stats = self.counter.stats()
        except Exception:  # noqa: BLE001
            stats = {}
        return {
            "enabled": self.enabled,
            "counter": stats,
            "ledger": self.ledger.stats(),
            "inFlight": dict(self._in_flight),
            "policy": {
                "rpmPerUser": self.policy.rpm_per_user,
                "tpmPerUser": self.policy.tpm_per_user,
                "concurrencyPerUser": self.policy.concurrency_per_user,
                "overQuotaAction": self.policy.over_quota_action,
                "degradeModel": self.policy.degrade_model,
                "windowS": self.policy.window_s,
            },
        }


def _allow(reason: str):
    from meter_kb.quotas.policy import QuotaDecision

    return QuotaDecision(action="allow", reason=reason)


def get_gate() -> QuotaGate:
    """获取全局闸门（首次调用时构建）。"""
    global _GATE
    if _GATE is None:
        _GATE = QuotaGate()
    return _GATE


def reset_gate() -> None:
    """重置单例（测试用）。"""
    global _GATE
    _GATE = None
