"""P0 回归：预扣（held）token 必须计入周期配额用量。

根因：预扣只写进 ReservationLedger 本地状态，周期配额校验只读 TokenStore.used，
并发 N 个请求都看到 used < limit，全部放行 → 周期配额被击穿。

覆盖：
  · Ledger.held_tokens 的求和 / settle 后剩余 / 过期剔除 / since 过滤；
  · quota_gate 周期用量 = TokenStore.used + 账本 held（真 ledger + 假 store）。
"""

from __future__ import annotations

import sys
import time
import types
from pathlib import Path

import pytest

from meter_kb.quotas.ledger import ReservationLedger

PROJECT_ROOT = Path(__file__).resolve().parent.parent
AI_SERVICE_DIR = PROJECT_ROOT / "meter-kb-platform" / "ai-service"


def _ensure_langchain_core() -> None:
    """langchain_core 是运行期重依赖，测试环境未安装，注入最小替身后再导入 token_meter。

    与 tests/test_token_meter_flush_resilience.py 的处理方式一致。
    """
    try:
        import langchain_core.callbacks  # noqa: F401

        return
    except ImportError:
        pass

    langchain_core = types.ModuleType("langchain_core")
    langchain_core.__path__ = []
    callbacks = types.ModuleType("langchain_core.callbacks")
    callbacks.BaseCallbackHandler = type("BaseCallbackHandler", (), {})
    langchain_core.callbacks = callbacks
    sys.modules["langchain_core"] = langchain_core
    sys.modules["langchain_core.callbacks"] = callbacks


_ensure_langchain_core()

# --------------------------------------------------------------------------- #
# Ledger.held_tokens
# --------------------------------------------------------------------------- #
def test_held_tokens_sums_all_held_for_user():
    ledger = ReservationLedger()
    ledger.reserve("u1", 300)
    ledger.reserve("u1", 700)
    ledger.reserve("u2", 9999)

    assert ledger.held_tokens("u1", 0.0) == 1000
    assert ledger.held_tokens("u2", 0.0) == 9999
    assert ledger.held_tokens("u3", 0.0) == 0


def test_held_tokens_excludes_settled():
    ledger = ReservationLedger()
    settled = ledger.reserve("u1", 300)
    ledger.reserve("u1", 700)

    ledger.settle(settled["id"], 250)

    assert ledger.held_tokens("u1", 0.0) == 700


def test_held_tokens_excludes_released():
    ledger = ReservationLedger()
    released = ledger.reserve("u1", 300)
    ledger.reserve("u1", 700)

    ledger.release(released["id"])

    assert ledger.held_tokens("u1", 0.0) == 700


def test_held_tokens_drops_expired():
    ledger = ReservationLedger(ttl_s=600)
    kept = ledger.reserve("u1", 700)
    expired = ledger.reserve("u1", 300)
    # 把第二笔的过期时间改到过去（模拟预扣超时未结算）
    ledger._reservations[expired["id"]]["expiresAt"] = time.time() - 1

    assert ledger.held_tokens("u1", 0.0) == 700
    # 统计前先 sweep：过期项被清理并计入 expired
    assert ledger.stats()["expired"] == 1
    assert ledger.settle(kept["id"], 700)["status"] == "settled"


def test_held_tokens_since_filter():
    ledger = ReservationLedger()
    old = ledger.reserve("u1", 400)
    recent = ledger.reserve("u1", 600)
    now = time.time()
    ledger._reservations[old["id"]]["createdAt"] = now - 120
    ledger._reservations[recent["id"]]["createdAt"] = now

    assert ledger.held_tokens("u1", now - 60) == 600
    assert ledger.held_tokens("u1", now - 300) == 1000


def test_held_tokens_since_in_future_is_zero():
    ledger = ReservationLedger()
    ledger.reserve("u1", 500)

    assert ledger.held_tokens("u1", time.time() + 3600) == 0


# --------------------------------------------------------------------------- #
# quota_gate：周期用量必须包含 held
# --------------------------------------------------------------------------- #
class _FakeStore:
    """最小 TokenStore 替身：只实现 _period_usage 需要的接口。"""

    def __init__(self, used: int, quota: int):
        self._used = used
        self._quota = quota

    def get_quota(self, user_id: str) -> dict:
        return {
            "userId": user_id,
            "used": self._used,
            "quota": self._quota,
            "period": "month",
            "period_key": "2026-12",
        }

    def period_key(self, period: str) -> str:  # noqa: ARG002 签名对齐真实实现
        return "2026-12"


@pytest.fixture
def gate_env(monkeypatch):
    """真 QuotaGate + 真 ReservationLedger + 可控 TokenStore 替身。"""
    if str(AI_SERVICE_DIR) not in sys.path:
        sys.path.insert(0, str(AI_SERVICE_DIR))

    import meter_kb.token_meter as token_meter
    from meter_kb.quotas.window import SlidingWindowCounter
    from services.quota_gate import QuotaGate

    store = _FakeStore(used=800, quota=1000)
    # quota_gate 在函数体内 from meter_kb.token_meter import get_store，改模块属性即可
    monkeypatch.setattr(token_meter, "get_store", lambda: store)

    gate = QuotaGate(counter=SlidingWindowCounter(60), ledger=ReservationLedger(ttl_s=600))
    return gate, store


def test_period_usage_includes_held_tokens(gate_env):
    gate, store = gate_env
    gate.ledger.reserve("u1", 200)

    used, limit = gate.policy._read_period("u1")

    assert limit == store._quota == 1000
    assert used == store._used + 200 == 1000


def test_period_usage_ignores_other_users_held(gate_env):
    gate, store = gate_env
    gate.ledger.reserve("u2", 500)

    used, limit = gate.policy._read_period("u1")

    assert used == store._used
    assert limit == store._quota


def test_held_tokens_block_concurrent_admit(gate_env):
    gate, store = gate_env

    # 修复前：used=800 < 1000，直接放行 → 周期配额被击穿
    decision, reservation_id = gate.admit(user_id="u1", question="hi", model="m")
    assert decision.action == "allow", decision.reason
    assert reservation_id is not None

    # 并发第二笔：账本 held 已占住额度，800 + held 触碰 1000 上限，必须拒绝
    held = gate.ledger.held_tokens("u1", 0.0)
    assert held > 0
    needed = store._quota - store._used - held
    if needed > 0:
        gate.ledger.reserve("u1", needed)

    decision2, reservation_id2 = gate.admit(user_id="u1", question="hi", model="m")

    assert decision2.action == "reject"
    assert "周期配额" in decision2.reason
    assert reservation_id2 is None


def test_period_usage_without_ledger_is_safe(monkeypatch):
    if str(AI_SERVICE_DIR) not in sys.path:
        sys.path.insert(0, str(AI_SERVICE_DIR))

    import meter_kb.token_meter as token_meter
    from services.quota_gate import _period_usage

    monkeypatch.setattr(token_meter, "get_store", lambda: _FakeStore(used=600, quota=1000))

    # 无账本实例时 held 按 0 处理，不抛异常，仍返回 TokenStore 的 used
    assert _period_usage("u1") == (600, 1000)
