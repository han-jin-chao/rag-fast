"""TPM 不再「先预占」的回归测试：被 RPM / 并发拒绝的请求不得落账 TPM。

根因：旧实现第 3 步用 ``try_acquire`` 真正扣 TPM，第 4/5 步 RPM 或并发拒绝时
直接 return，已扣的 TPM 额度没有释放 —— 被拒请求白扣 TPM，持续消耗 TPM 窗口，
正常请求随后被误拒。

修复口径：「读后落账」——TPM 先只读判断，等全部维度通过后再与 RPM 同级落账。
"""

from __future__ import annotations

import time

from meter_kb.quotas.policy import QuotaPolicy


class _RecordingCounter:
    """记录 try_acquire 调用序列的内存滑动窗口计数器。"""

    def __init__(self) -> None:
        self._events: dict[str, list[tuple[float, int]]] = {}
        self.acquired: list[tuple[str, int]] = []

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
        self.acquired.append((key, tokens))
        return {"allowed": True, "resetAfterMs": 0, "used": current + tokens}

    def acquired_keys(self) -> list[str]:
        return [key for key, _ in self.acquired]


def test_rpm_reject_does_not_acquire_tpm():
    """用例 1：RPM 已满 → reject，且不得落账 tpm。"""
    counter = _RecordingCounter()
    counter.try_acquire("rpm:u", 1, 1, 60.0)
    counter.acquired.clear()

    policy = QuotaPolicy(counter=counter, rpm_per_user=1)
    decision = policy.evaluate(user_id="u", est_tokens=500)

    assert decision.action == "reject"
    assert "tpm:u" not in counter.acquired_keys()
    assert decision.dimensions["tpm"]["used"] == 0
    assert decision.dimensions["tpm"]["limit"] == policy.tpm_per_user


def test_concurrency_reject_does_not_acquire_tpm():
    """用例 2：并发已满 → reject，且不得落账 tpm。"""
    counter = _RecordingCounter()
    policy = QuotaPolicy(counter=counter, concurrency_per_user=2)
    decision = policy.evaluate(user_id="u", est_tokens=500, in_flight=2)

    assert decision.action == "reject"
    assert "tpm:u" not in counter.acquired_keys()


def test_allow_acquires_tpm_and_rpm():
    """用例 3：全部维度通过 → tpm 与 rpm 都落账，tpm 的 tokens 等于 est_tokens。"""
    counter = _RecordingCounter()
    policy = QuotaPolicy(counter=counter)
    decision = policy.evaluate(user_id="u", est_tokens=500)

    assert decision.action == "allow"
    assert "tpm:u" in counter.acquired_keys()
    assert "rpm:u" in counter.acquired_keys()
    assert dict(counter.acquired)["tpm:u"] == 500


def test_tpm_over_limit_rejects_without_acquire():
    """用例 4：TPM 本身超限 → reject，且不得落账。"""
    counter = _RecordingCounter()
    policy = QuotaPolicy(counter=counter, tpm_per_user=100)
    decision = policy.evaluate(user_id="u", est_tokens=500)

    assert decision.action == "reject"
    assert "TPM" in decision.reason
    assert counter.acquired_keys() == []
