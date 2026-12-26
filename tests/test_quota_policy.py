"""多维度配额策略测试：白名单 / 周期配额 / TPM / RPM / 并发 / 告警。

关键用例：被 TPM 拒绝的请求不得占用 RPM 额度（不同维度互不污染）。
为与具体窗口实现解耦，测试注入一个行为等价的内存滑动窗口计数器。
"""

from __future__ import annotations

import time

from meter_kb.quotas.policy import QuotaDecision, QuotaPolicy


class _FakeCounter:
    """测试用滑动窗口计数器：实现 used / try_acquire，语义与真实窗口一致。

    · used(key, window_s)：返回窗口内累计 token / 次数；
    · try_acquire(key, tokens, limit, window_s)：不超限才落账，返回
      {"allowed", "resetAfterMs", "used"}；超限时不动账。
    """

    def __init__(self) -> None:
        self._events: dict[str, list[tuple[float, int]]] = {}

    def _prune(self, key: str, window_s: float, now: float) -> list[tuple[float, int]]:
        events = self._events.get(key, [])
        cutoff = now - window_s
        events = [(t, n) for (t, n) in events if t > cutoff]
        self._events[key] = events
        return events

    def used(self, key: str, window_s: float = 60.0) -> int:
        now = time.time()
        return sum(n for _, n in self._prune(key, window_s, now))

    def try_acquire(
        self, key: str, tokens: int, limit: int, window_s: float = 60.0
    ) -> dict:
        now = time.time()
        events = self._prune(key, window_s, now)
        current = sum(n for _, n in events)
        if current + tokens > limit:
            oldest = min((t for t, _ in events), default=now)
            reset_ms = int(max((oldest + window_s - now) * 1000, 1))
            return {"allowed": False, "resetAfterMs": reset_ms, "used": current}
        events.append((now, tokens))
        return {"allowed": True, "resetAfterMs": 0, "used": current + tokens}


def _policy(counter: _FakeCounter | None = None, **kwargs) -> QuotaPolicy:
    return QuotaPolicy(counter=counter or _FakeCounter(), **kwargs)


# --------------------------------------------------------------------------- #
# 放行
# --------------------------------------------------------------------------- #
def test_allow_when_all_within_limits():
    policy = _policy()
    decision = policy.evaluate(user_id="u1", est_tokens=100, model="gpt-4")

    assert isinstance(decision, QuotaDecision)
    assert decision.action == "allow"
    assert "rpm" in decision.dimensions
    assert "tpm" in decision.dimensions
    assert decision.dimensions["rpm"]["limit"] == 60
    assert decision.dimensions["tpm"]["limit"] == 60000


# --------------------------------------------------------------------------- #
# RPM
# --------------------------------------------------------------------------- #
def test_rpm_exceeded_rejects():
    counter = _FakeCounter()
    policy = _policy(counter, rpm_per_user=2)
    policy.evaluate(user_id="u1")
    policy.evaluate(user_id="u1")
    decision = policy.evaluate(user_id="u1")

    assert decision.action == "reject"
    assert "RPM" in decision.reason
    assert decision.retry_after_ms > 0


def test_tpm_rejected_request_does_not_consume_rpm():
    counter = _FakeCounter()
    policy = _policy(counter, rpm_per_user=5, tpm_per_user=100)

    # est_tokens 远超 TPM 上限 → 被 TPM 拒绝
    decision = policy.evaluate(user_id="u1", est_tokens=1000)
    assert decision.action == "reject"
    assert "TPM" in decision.reason

    # 关键：RPM 未被占用
    assert counter.used("rpm:u1", 60.0) == 0


# --------------------------------------------------------------------------- #
# TPM
# --------------------------------------------------------------------------- #
def test_tpm_exceeded_rejects():
    policy = _policy(tpm_per_user=100)
    decision = policy.evaluate(user_id="u1", est_tokens=500)

    assert decision.action == "reject"
    assert "TPM" in decision.reason
    assert decision.retry_after_ms > 0


# --------------------------------------------------------------------------- #
# 周期配额
# --------------------------------------------------------------------------- #
def test_period_quota_exceeded_rejects():
    policy = _policy(period_usage=lambda: (1000, 1000))
    decision = policy.evaluate(user_id="u1")

    assert decision.action == "reject"
    assert "周期配额" in decision.reason
    assert decision.retry_after_ms == 60000


def test_period_quota_exceeded_degrades():
    policy = _policy(
        period_usage=lambda: (1000, 1000),
        over_quota_action="degrade",
        degrade_model="small-model",
    )
    decision = policy.evaluate(user_id="u1")

    assert decision.action == "degrade"
    assert "small-model" in decision.reason


def test_period_quota_degrade_without_model_falls_back_to_reject():
    policy = _policy(
        period_usage=lambda: (1000, 1000),
        over_quota_action="degrade",
        degrade_model="",
    )
    decision = policy.evaluate(user_id="u1")

    assert decision.action == "reject"


def test_invalid_over_quota_action_behaves_as_reject():
    policy = _policy(
        period_usage=lambda: (1000, 1000),
        over_quota_action="whatever",
        degrade_model="small-model",
    )
    assert policy.over_quota_action == "reject"
    assert policy.evaluate(user_id="u1").action == "reject"


# --------------------------------------------------------------------------- #
# 模型白名单
# --------------------------------------------------------------------------- #
def test_model_not_in_allowlist_rejects():
    policy = _policy(allowed_models=("gpt-4", "gpt-4o"))
    decision = policy.evaluate(user_id="u1", model="claude")

    assert decision.action == "reject"
    assert "白名单" in decision.reason


def test_model_in_allowlist_allows():
    policy = _policy(allowed_models=("gpt-4", "gpt-4o"))
    decision = policy.evaluate(user_id="u1", model="gpt-4")

    assert decision.action == "allow"


def test_empty_allowlist_means_no_restriction():
    policy = _policy(allowed_models=())
    assert policy.evaluate(user_id="u1", model="any-model").action == "allow"


# --------------------------------------------------------------------------- #
# 告警
# --------------------------------------------------------------------------- #
def test_alert_at_80_percent_still_allows():
    counter = _FakeCounter()
    policy = _policy(counter, rpm_per_user=5)

    # 先用掉 4 次，第 5 次达到 100%（≥80%）触发告警但仍放行
    for _ in range(4):
        assert policy.evaluate(user_id="u1").action == "allow"
    decision = policy.evaluate(user_id="u1")

    assert decision.action == "allow"
    assert "rpm" in decision.alerts


def test_no_alert_below_threshold():
    policy = _policy(rpm_per_user=100)
    decision = policy.evaluate(user_id="u1")
    assert decision.action == "allow"
    assert decision.alerts == []


# --------------------------------------------------------------------------- #
# 并发
# --------------------------------------------------------------------------- #
def test_concurrency_exceeded_rejects():
    policy = _policy(concurrency_per_user=2)
    decision = policy.evaluate(user_id="u1", in_flight=2)

    assert decision.action == "reject"
    assert "并发" in decision.reason


# --------------------------------------------------------------------------- #
# snapshot
# --------------------------------------------------------------------------- #
def test_snapshot_returns_used_and_limit():
    counter = _FakeCounter()
    policy = _policy(counter, rpm_per_user=10, tpm_per_user=1000)

    policy.evaluate(user_id="u1", est_tokens=200)
    snap = policy.snapshot("u1")

    assert snap["rpm"] == {"used": 1, "limit": 10}
    assert snap["tpm"] == {"used": 200, "limit": 1000}


def test_snapshot_empty_user_is_zero():
    policy = _policy(rpm_per_user=10, tpm_per_user=1000)
    snap = policy.snapshot("nobody")

    assert snap["rpm"]["used"] == 0
    assert snap["tpm"]["used"] == 0
