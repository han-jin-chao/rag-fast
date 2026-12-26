"""配额预扣账本测试：reserve → settle / release 的完整生命周期。

覆盖：预扣字段、按实际结算退款、超额结算、重复结算幂等、取消退还、
held 统计、过期清理、stats 汇总、多用户隔离。
"""

from __future__ import annotations

import time

from meter_kb.quotas.ledger import ReservationLedger


# --------------------------------------------------------------------------- #
# reserve
# --------------------------------------------------------------------------- #
def test_reserve_returns_expected_fields():
    ledger = ReservationLedger()
    rec = ledger.reserve("u1", 1000, model="gpt-4", scene="chat")

    assert set(rec) == {
        "id",
        "userId",
        "reserved",
        "model",
        "scene",
        "createdAt",
        "expiresAt",
        "status",
    }
    assert len(rec["id"]) == 32  # uuid4().hex
    assert rec["userId"] == "u1"
    assert rec["reserved"] == 1000
    assert rec["model"] == "gpt-4"
    assert rec["scene"] == "chat"
    assert rec["status"] == "held"
    assert rec["expiresAt"] > rec["createdAt"]


def test_reserve_allows_zero_tokens():
    ledger = ReservationLedger()
    rec = ledger.reserve("u1", 0)
    assert rec["reserved"] == 0
    assert rec["status"] == "held"
    assert ledger.held("u1") == 0


def test_reserve_ids_are_unique():
    ledger = ReservationLedger()
    ids = {ledger.reserve("u1", 10)["id"] for _ in range(20)}
    assert len(ids) == 20


# --------------------------------------------------------------------------- #
# settle
# --------------------------------------------------------------------------- #
def test_settle_refunds_difference():
    ledger = ReservationLedger()
    rec = ledger.reserve("u1", 1000)
    result = ledger.settle(rec["id"], 600)

    assert result["status"] == "settled"
    assert result["reserved"] == 1000
    assert result["actual"] == 600
    assert result["refund"] == 400
    assert result["overrun"] == 0
    # 结算后不再占用
    assert ledger.held("u1") == 0


def test_settle_overrun_when_actual_exceeds_reserved():
    ledger = ReservationLedger()
    rec = ledger.reserve("u1", 500)
    result = ledger.settle(rec["id"], 800)

    assert result["status"] == "settled"
    assert result["refund"] == 0
    assert result["overrun"] == 300
    assert ledger.stats()["overrunTokens"] == 300


def test_settle_exact_is_no_refund_no_overrun():
    ledger = ReservationLedger()
    rec = ledger.reserve("u1", 300)
    result = ledger.settle(rec["id"], 300)
    assert result["refund"] == 0
    assert result["overrun"] == 0


def test_settle_is_idempotent():
    ledger = ReservationLedger()
    rec = ledger.reserve("u1", 1000)
    first = ledger.settle(rec["id"], 700)
    second = ledger.settle(rec["id"], 700)

    # 第二次直接复用第一次的结果，不重复退款
    assert second == first
    assert second["status"] == "settled"
    stats = ledger.stats()
    assert stats["settled"] == 1
    assert stats["refundedTokens"] == 300


def test_settle_missing_returns_missing():
    ledger = ReservationLedger()
    assert ledger.settle("does-not-exist", 100) == {"status": "missing"}


# --------------------------------------------------------------------------- #
# release
# --------------------------------------------------------------------------- #
def test_release_refunds_fully():
    ledger = ReservationLedger()
    rec = ledger.reserve("u1", 900)
    result = ledger.release(rec["id"])

    assert result["status"] == "released"
    assert result["refund"] == 900
    assert ledger.held("u1") == 0
    assert ledger.stats()["released"] == 1


def test_release_missing_returns_missing():
    ledger = ReservationLedger()
    assert ledger.release("nope") == {"status": "missing"}


def test_released_reservation_cannot_be_settled():
    ledger = ReservationLedger()
    rec = ledger.reserve("u1", 100)
    ledger.release(rec["id"])
    assert ledger.settle(rec["id"], 50) == {"status": "missing"}


# --------------------------------------------------------------------------- #
# held / sweep / stats
# --------------------------------------------------------------------------- #
def test_held_aggregates_per_user():
    ledger = ReservationLedger()
    ledger.reserve("u1", 100)
    ledger.reserve("u1", 200)
    ledger.reserve("u2", 500)

    assert ledger.held("u1") == 300
    assert ledger.held("u2") == 500
    assert ledger.held("u3") == 0


def test_sweep_clears_expired_reservations():
    ledger = ReservationLedger(ttl_s=0.05)
    ledger.reserve("u1", 100)
    ledger.reserve("u1", 200)
    time.sleep(0.12)

    cleaned = ledger.sweep()
    assert cleaned == 2
    assert ledger.held("u1") == 0
    stats = ledger.stats()
    assert stats["expired"] == 2
    assert stats["held"] == 0


def test_held_auto_drops_expired():
    ledger = ReservationLedger(ttl_s=0.05)
    ledger.reserve("u1", 100)
    assert ledger.held("u1") == 100
    time.sleep(0.12)
    # held() 内部会清理过期项
    assert ledger.held("u1") == 0


def test_stats_counts():
    ledger = ReservationLedger()
    held = ledger.reserve("u1", 100)
    settled = ledger.reserve("u1", 200)
    released = ledger.reserve("u1", 300)

    ledger.settle(settled["id"], 150)  # refund 50
    ledger.release(released["id"])  # refund 300

    stats = ledger.stats()
    assert stats["held"] == 1
    assert stats["heldTokens"] == 100
    assert stats["settled"] == 1
    assert stats["released"] == 1
    assert stats["expired"] == 0
    assert stats["refundedTokens"] == 350
    assert stats["overrunTokens"] == 0

    # 未结算的 held 仍可被正常结算
    assert ledger.settle(held["id"], 100)["status"] == "settled"


def test_users_are_isolated():
    ledger = ReservationLedger()
    a = ledger.reserve("alice", 100)
    b = ledger.reserve("bob", 999)

    ledger.settle(a["id"], 100)
    assert ledger.held("alice") == 0
    assert ledger.held("bob") == 999
    assert ledger.release(b["id"])["refund"] == 999
