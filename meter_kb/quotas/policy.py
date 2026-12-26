"""多维度配额策略：RPM / TPM / 在飞并发 / 周期 token 配额 / 模型白名单。

面试题「如何设计大模型应用的限流和配额？」的核心区分：
  · 限流（rate limit）：约束「瞬时速率」，用滑动窗口计数（RPM / TPM / 并发）；
  · 配额（quota）：约束「一个周期内的总量 / 成本」，按日 / 月累计。
两者维度不同，判定优先级也不同，本模块把它们统一到一个决策入口。

判定优先级（固定顺序）：
    模型白名单 → 周期配额 → TPM → RPM → 并发

关键细节：RPM 的「占用」必须在确定放行时才真正写入窗口，否则一个被 TPM 拒绝的请求
也会白白占用 RPM 额度（TPM 与 RPM 是不同维度，不能互相污染）。因此 RPM 先用只读的
``used()`` 判断是否超限，等全部维度都通过后再 ``try_acquire`` 落账。

纯标准库实现，不依赖任何第三方库。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .window import SlidingWindowCounter

__all__ = ["QuotaDecision", "QuotaPolicy"]


def _read_value(obj, names: tuple[str, ...]):
    """从 dict 或对象中按候选名读取第一个存在的值，全部缺失返回 None。"""
    for name in names:
        if isinstance(obj, dict):
            if name in obj:
                return obj[name]
        elif hasattr(obj, name):
            return getattr(obj, name)
    return None


def _read_bool(obj, names: tuple[str, ...]) -> bool:
    """读取布尔语义字段；取不到时退化为对象本身的真值（兼容 try_acquire 直接返回 bool）。"""
    value = _read_value(obj, names)
    if value is None:
        return bool(obj) if not isinstance(obj, dict) else False
    return bool(value)


@dataclass
class QuotaDecision:
    """一次配额判定的结果。"""

    action: str  # allow | reject | degrade
    reason: str
    retry_after_ms: int = 0
    dimensions: dict = field(default_factory=dict)  # rpm/tpm/concurrency/period 的 used/limit
    alerts: list = field(default_factory=list)  # 触发 80% 告警的维度名


class QuotaPolicy:
    """多维度配额策略：RPM / TPM / 在飞并发 / 周期 token 配额 / 模型白名单。"""

    # 周期配额超额时提示「下分钟再试」的固定等待（毫秒）
    PERIOD_RETRY_MS = 60000

    def __init__(
        self,
        *,
        rpm_per_user: int = 60,
        tpm_per_user: int = 60000,
        concurrency_per_user: int = 2,
        allowed_models: tuple[str, ...] = (),
        alert_ratio: float = 0.8,
        over_quota_action: str = "reject",
        degrade_model: str = "",
        window_s: float = 60.0,
        counter=None,
        period_usage=None,
    ):
        """初始化策略。

        :param rpm_per_user: 每用户每分钟请求数上限。
        :param tpm_per_user: 每用户每分钟 token 数上限。
        :param concurrency_per_user: 每用户同时在飞请求数上限。
        :param allowed_models: 模型白名单；为空表示不限制。
        :param alert_ratio: 告警阈值比例（used/limit 达到该值即记一条 alert）。
        :param over_quota_action: 周期配额超额时的动作，仅允许 reject / degrade，其他按 reject。
        :param degrade_model: 降级模型名；degrade 动作下必须配置才生效。
        :param window_s: 滑动窗口长度（秒）。
        :param counter: 可注入的滑动窗口计数器（默认 :class:`SlidingWindowCounter`），便于测试。
        :param period_usage: 可注入回调 ``() -> (used_tokens, limit_tokens)``，代表按日 / 月的
                             配额已用量；为 None 时不做周期配额校验。
        """
        self.rpm_per_user = max(int(rpm_per_user), 0)
        self.tpm_per_user = max(int(tpm_per_user), 0)
        self.concurrency_per_user = max(int(concurrency_per_user), 0)
        self.allowed_models = tuple(allowed_models or ())
        self.alert_ratio = float(alert_ratio)
        # 非法取值一律按 reject 处理
        self.over_quota_action = (
            over_quota_action if over_quota_action in ("reject", "degrade") else "reject"
        )
        self.degrade_model = (degrade_model or "").strip()
        self.window_s = float(window_s)
        self._counter = counter if counter is not None else SlidingWindowCounter()
        self._period_usage = period_usage

    # ------------------------------------------------------------------ #
    # 计数器适配（对注入的 counter 做防御式读取，兼容 dict / 对象 / bool 返回）
    # ------------------------------------------------------------------ #
    def _used(self, key: str, window_s: float) -> int:
        """只读获取窗口内已用量；读取失败按 0 处理。"""
        fn = getattr(self._counter, "used", None)
        if not callable(fn):
            return 0
        try:
            value = fn(key, window_s)
        except TypeError:
            try:
                value = fn(key)
            except Exception:
                return 0
        except Exception:
            return 0
        if isinstance(value, dict):
            value = value.get("used", value.get("count", 0))
        elif hasattr(value, "used"):
            value = value.used
        try:
            return max(int(value), 0)
        except (TypeError, ValueError):
            return 0

    def _acquire(self, key: str, tokens: int, limit: int, window_s: float) -> dict:
        """调用 try_acquire 并把返回归一化为 {allowed, resetAfterMs, used}。"""
        fn = getattr(self._counter, "try_acquire", None)
        if not callable(fn):
            return {"allowed": True, "resetAfterMs": 0, "used": None}
        result = fn(key, tokens, limit, window_s)
        allowed = _read_bool(result, ("allowed", "ok", "success", "permitted", "acquired"))
        reset = _read_value(
            result, ("resetAfterMs", "reset_after_ms", "retryAfterMs", "retry_after_ms")
        )
        used = _read_value(result, ("used", "count", "current"))
        try:
            reset = max(int(reset or 0), 0)
        except (TypeError, ValueError):
            reset = 0
        if used is not None:
            try:
                used = max(int(used), 0)
            except (TypeError, ValueError):
                used = None
        return {"allowed": allowed, "resetAfterMs": reset, "used": used}

    def _peek_reset_ms(self, key: str, window_s: float) -> int:
        """只读获取窗口剩余时间（毫秒）；取不到时退化为窗口长度。"""
        for name in ("reset_after_ms", "resetAfterMs", "retry_after_ms", "remaining_ms"):
            fn = getattr(self._counter, name, None)
            if not callable(fn):
                continue
            for args in ((key, window_s), (key,)):
                try:
                    return max(int(fn(*args)), 0)
                except TypeError:
                    continue
                except Exception:
                    break
        return max(int(window_s * 1000), 0)

    def _read_period(self, user_id: str = ""):
        """读取周期配额 (used, limit)；未配置或读取失败返回 None。

        回调支持两种签名：``(user_id) -> (used, limit)``（按用户维度，生产用法）
        与 ``() -> (used, limit)``（全局维度，测试/单租户用法）。
        """
        if self._period_usage is None:
            return None
        try:
            try:
                used, limit = self._period_usage(user_id)
            except TypeError:
                used, limit = self._period_usage()
        except Exception:
            return None
        return max(int(used), 0), max(int(limit), 0)

    # ------------------------------------------------------------------ #
    # 判定
    # ------------------------------------------------------------------ #
    def evaluate(
        self,
        *,
        user_id: str,
        est_tokens: int = 0,
        model: str = "",
        in_flight: int = 0,
        api_key: str = "",
    ) -> QuotaDecision:
        """按固定优先级判定：模型白名单 → 周期配额 → TPM → RPM → 并发。

        :param user_id: 用户标识。
        :param est_tokens: 本次请求预计 token 数（用于 TPM 预占）。
        :param model: 请求的模型名（用于白名单校验）。
        :param in_flight: 该用户当前在飞请求数（用于并发校验）。
        :param api_key: 备用身份（当前仅占位，便于扩展按 key 维度限流）。
        :return: :class:`QuotaDecision`
        """
        uid = str(user_id)
        model = (model or "").strip()
        dimensions: dict = {}
        alerts: list = []

        # 1) 模型白名单
        if self.allowed_models and model not in self.allowed_models:
            return QuotaDecision(
                action="reject",
                reason=f"模型 {model or '(空)'} 不在白名单内",
                dimensions=dimensions,
            )

        # 2) 周期配额（按日 / 月总量）
        period = self._read_period(user_id)
        if period is not None:
            used_p, limit_p = period
            dimensions["period"] = {"used": used_p, "limit": limit_p}
            if limit_p > 0 and used_p >= limit_p:
                if self.over_quota_action == "degrade" and self.degrade_model:
                    return QuotaDecision(
                        action="degrade",
                        reason=(
                            f"周期配额已用尽（{used_p}/{limit_p}），"
                            f"降级到 {self.degrade_model}"
                        ),
                        retry_after_ms=self.PERIOD_RETRY_MS,
                        dimensions=dimensions,
                    )
                return QuotaDecision(
                    action="reject",
                    reason=f"周期配额已用尽（{used_p}/{limit_p}）",
                    retry_after_ms=self.PERIOD_RETRY_MS,
                    dimensions=dimensions,
                )

        # 3) TPM（只读判断，先不落账）
        tpm_key = f"tpm:{uid}"
        tpm_tokens = max(1, int(est_tokens))
        tpm_used = self._used(tpm_key, self.window_s)
        dimensions["tpm"] = {"used": tpm_used, "limit": self.tpm_per_user}
        if tpm_used + tpm_tokens > self.tpm_per_user:
            return QuotaDecision(
                action="reject",
                reason=f"TPM 超限：本窗口预计 {tpm_used + tpm_tokens} / 上限 {self.tpm_per_user}",
                retry_after_ms=self._peek_reset_ms(tpm_key, self.window_s),
                dimensions=dimensions,
            )

        # 4) RPM（只读判断，先不落账）
        rpm_key = f"rpm:{uid}"
        rpm_used = self._used(rpm_key, self.window_s)
        dimensions["rpm"] = {"used": rpm_used, "limit": self.rpm_per_user}
        if rpm_used + 1 > self.rpm_per_user:
            return QuotaDecision(
                action="reject",
                reason=f"RPM 超限：本窗口已用 {rpm_used} / 上限 {self.rpm_per_user}",
                retry_after_ms=self._peek_reset_ms(rpm_key, self.window_s),
                dimensions=dimensions,
            )

        # 5) 在飞并发
        dimensions["concurrency"] = {
            "used": max(int(in_flight), 0),
            "limit": self.concurrency_per_user,
        }
        if in_flight >= self.concurrency_per_user:
            return QuotaDecision(
                action="reject",
                reason=f"并发超限：在飞 {in_flight} / 上限 {self.concurrency_per_user}",
                dimensions=dimensions,
            )

        # 全部维度通过 → 此时才真正写入 RPM / TPM 占用（先落 RPM：RPM 被拒时不会白扣 TPM）
        rpm_res = self._acquire(rpm_key, 1, self.rpm_per_user, self.window_s)
        if not rpm_res["allowed"]:
            return QuotaDecision(
                action="reject",
                reason=f"RPM 超限：本窗口已用 {rpm_used} / 上限 {self.rpm_per_user}",
                retry_after_ms=rpm_res["resetAfterMs"],
                dimensions=dimensions,
            )
        rpm_final = rpm_res["used"] if rpm_res["used"] is not None else rpm_used + 1
        dimensions["rpm"] = {"used": rpm_final, "limit": self.rpm_per_user}

        tpm_res = self._acquire(tpm_key, tpm_tokens, self.tpm_per_user, self.window_s)
        if not tpm_res["allowed"]:
            return QuotaDecision(
                action="reject",
                reason=(
                    f"TPM 超限：本窗口已用 {tpm_res['used']} / 上限 {self.tpm_per_user}"
                ),
                retry_after_ms=tpm_res["resetAfterMs"],
                dimensions=dimensions,
            )
        tpm_final = tpm_res["used"] if tpm_res["used"] is not None else tpm_used + tpm_tokens
        dimensions["tpm"] = {"used": tpm_final, "limit": self.tpm_per_user}

        # 80% 告警：对已用比例达到阈值的维度追加提示（不改变放行结果）
        for name in ("rpm", "tpm", "period"):
            dim = dimensions.get(name)
            if not dim:
                continue
            limit = dim.get("limit", 0)
            if limit > 0 and dim.get("used", 0) / limit >= self.alert_ratio:
                alerts.append(name)

        return QuotaDecision(
            action="allow",
            reason="配额充足",
            dimensions=dimensions,
            alerts=alerts,
        )

    def snapshot(self, user_id: str) -> dict:
        """当前 rpm / tpm 使用量与限制（用于 /ops/quota 展示）。"""
        uid = str(user_id)
        return {
            "rpm": {
                "used": self._used(f"rpm:{uid}", self.window_s),
                "limit": self.rpm_per_user,
            },
            "tpm": {
                "used": self._used(f"tpm:{uid}", self.window_s),
                "limit": self.tpm_per_user,
            },
        }
