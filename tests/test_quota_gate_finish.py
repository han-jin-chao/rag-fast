"""配额闸门结算回归：finish 必须幂等，且被拒请求不得递减在飞计数。

背景：`finish()` 原先无条件 `in_flight-1`，被拒请求（没有 reservation_id）也会递减；
同一请求被调用两次时还会把并发额度减成负数，使 `concurrency_per_user` 被绕过。
"""

from __future__ import annotations

import sys
import types
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
AI_SERVICE_DIR = PROJECT_ROOT / "meter-kb-platform" / "ai-service"
if str(AI_SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_DIR))


def _ensure_langchain_core() -> None:
    """token_meter 依赖 langchain_core，测试环境未安装时注入最小替身。"""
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

from meter_kb.quotas.ledger import ReservationLedger  # noqa: E402
from meter_kb.quotas.window import SlidingWindowCounter  # noqa: E402
from services.quota_gate import QuotaGate  # noqa: E402


def _make_gate() -> QuotaGate:
    return QuotaGate(counter=SlidingWindowCounter(), ledger=ReservationLedger())


def test_finish_without_reservation_keeps_in_flight():
    gate = _make_gate()
    gate._in_flight["u1"] = 1

    assert gate.finish(None, "u1") == {"status": "skipped"}
    assert gate._in_flight["u1"] == 1


def test_finish_is_idempotent_for_same_reservation():
    gate = _make_gate()
    reservation = gate.ledger.reserve("u1", 100)
    gate._in_flight["u1"] = 1

    first = gate.finish(reservation["id"], "u1", actual_tokens=60)
    second = gate.finish(reservation["id"], "u1", actual_tokens=60)

    assert first["status"] == "settled"
    assert second["status"] == "duplicate"
    assert gate._in_flight["u1"] == 0


def test_finish_release_on_failure():
    gate = _make_gate()
    reservation = gate.ledger.reserve("u1", 100)
    gate._in_flight["u1"] = 1

    result = gate.finish(reservation["id"], "u1", failed=True)

    assert result["status"] == "released"
    assert gate._in_flight["u1"] == 0


def test_admit_reconciles_stale_in_flight():
    """在飞计数残留但账本已无预扣（客户端断开未结算）时，admit 应清零并放行。

    背景：客户端断开时同步生成器的 finally 不执行，预扣与在飞计数会永久泄漏，
    把 concurrency_per_user 占满，后续请求全部 429。
    """
    gate = _make_gate()
    gate._in_flight["u1"] = gate.policy.concurrency_per_user  # 占满

    decision, reservation_id = gate.admit(user_id="u1", question="测试")

    assert decision.action == "allow"
    assert reservation_id is not None
    assert gate._in_flight["u1"] == 1


def test_admit_keeps_in_flight_when_ledger_still_holds():
    """账本仍有该用户的预扣时，不得清零在飞计数（否则并发上限被绕过）。"""
    gate = _make_gate()
    gate.ledger.reserve("u1", 100)
    gate._in_flight["u1"] = 1

    gate.admit(user_id="u1", question="测试")

    assert gate._in_flight["u1"] == 2
