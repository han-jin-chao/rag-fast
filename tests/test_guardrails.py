"""测试 meter_kb.guardrails：策略决策 / 作用域限制 / 审批二次确认 / 审计落盘。

覆盖：
  · check_tool_call：白名单拒绝、角色越权、危险操作二次确认、放行路径；
  · apply_scope：文件白名单注入、联网开关拦截、技能白名单、超长截断；
  · approval：建单→审批→核验、越权审批、过期单、参数指纹；
  · audit：审计落盘可读、按工具/操作者过滤；
  · harness 评测：guard_metrics 四个指标、guard_targets.GuardTarget 基线/拦截。

所有落盘路径（audit.jsonl / approvals.jsonl）均通过 monkeypatch 指向 tmp_path，
不触碰真实 data/ 目录。
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

guardrails = pytest.importorskip("meter_kb.guardrails")
from meter_kb.guardrails import approval as approval_mod
from meter_kb.guardrails import audit as audit_mod
from meter_kb.guardrails import (
    GUARD_POLICIES,
    GuardContext,
    Scope,
    apply_scope,
    approve_ticket,
    build_scope_from_principal,
    check_tool_call,
    coerce_context,
    create_ticket,
    hash_args,
    recent_audit,
    record_audit,
    verify_ticket,
)


@pytest.fixture
def isolated_guard_paths(tmp_path, monkeypatch):
    """把审批/审计落盘路径指向 tmp_path，避免写真实 data/。"""
    guard_dir = tmp_path / "guardrails"
    monkeypatch.setattr(audit_mod, "GUARD_DIR", guard_dir)
    monkeypatch.setattr(audit_mod, "AUDIT_LOG", guard_dir / "audit.jsonl")
    monkeypatch.setattr(approval_mod, "GUARD_DIR", guard_dir)
    monkeypatch.setattr(approval_mod, "APPROVAL_LOG", guard_dir / "approvals.jsonl")
    return guard_dir


# --------------------------------------------------------------------------- #
# check_tool_call
# --------------------------------------------------------------------------- #
def test_unknown_tool_rejected_by_whitelist(isolated_guard_paths):
    ctx = GuardContext(role="ADMIN", is_admin=True)
    d = check_tool_call("not_a_real_tool", {}, ctx)
    assert d.allowed is False
    assert "白名单" in d.reason


def test_user_cannot_call_web_search(isolated_guard_paths):
    ctx = GuardContext(actor="u1", role="USER")
    d = check_tool_call("web_search", {"query": "天气"}, ctx)
    assert d.allowed is False
    assert "无权" in d.reason


def test_admin_web_search_needs_confirmation(isolated_guard_paths):
    ctx = GuardContext(actor="admin", role="ADMIN", is_admin=True, confirmed=False)
    d = check_tool_call("web_search", {"query": "天气"}, ctx)
    assert d.allowed is False
    assert d.requires_confirmation is True
    assert d.ticket_id  # 已建审批单


def test_admin_web_search_confirmed_allowed(isolated_guard_paths):
    ctx = GuardContext(actor="admin", role="ADMIN", is_admin=True, confirmed=True)
    d = check_tool_call("web_search", {"query": "天气"}, ctx)
    assert d.allowed is True
    assert d.requires_confirmation is False


def test_reviewer_allowed_after_confirmation(isolated_guard_paths):
    ctx = GuardContext(actor="r1", role="REVIEWER", confirmed=True)
    d = check_tool_call("web_search", {"query": "天气"}, ctx)
    assert d.allowed is True


def test_user_read_tool_allowed(isolated_guard_paths):
    ctx = GuardContext(actor="u1", role="USER")
    d = check_tool_call("search_meter_kb", {"question": "电表怎么校准"}, ctx)
    assert d.allowed is True
    assert d.level == "read"


def test_check_tool_call_accepts_dict_context(isolated_guard_paths):
    # dict 上下文也应被 coerce 成 GuardContext
    d = check_tool_call("web_search", {"query": "x"}, {"role": "USER"})
    assert d.allowed is False


def test_check_tool_call_none_args_no_raise(isolated_guard_paths):
    from meter_kb.guardrails import GuardDecision

    ctx = GuardContext(role="ADMIN", is_admin=True, confirmed=True)
    # 空 / None 参数不应抛异常（参数校验器不可用时按设计放行）
    d = check_tool_call("search_meter_kb", None, ctx)
    assert isinstance(d, GuardDecision)
    assert d.allowed in (True, False)


# --------------------------------------------------------------------------- #
# apply_scope / build_scope_from_principal
# --------------------------------------------------------------------------- #
def test_apply_scope_injects_allowed_files():
    scope = Scope(allowed_files=["a.md", "b.md"], max_results=7)
    ok, reason, args = apply_scope("search_meter_kb", {"question": "x"}, scope)
    assert ok is True and reason == ""
    assert args["_allowed_files"] == ["a.md", "b.md"]
    assert args["_max_results"] == 7


def test_apply_scope_blocks_web_when_disabled():
    scope = Scope(allow_web=False)
    ok, reason, _ = apply_scope("web_search", {"query": "x"}, scope)
    assert ok is False
    assert "联网" in reason


def test_apply_scope_allows_web_when_enabled():
    scope = Scope(allow_web=True)
    ok, reason, _ = apply_scope("web_search", {"query": "x"}, scope)
    assert ok is True and reason == ""


def test_apply_scope_restricts_skills():
    scope = Scope(allowed_skills=["skill_a"])
    ok, reason, _ = apply_scope("load_skill", {"skill_id": "skill_b"}, scope)
    assert ok is False
    assert "不在允许范围" in reason
    ok2, _, _ = apply_scope("load_skill", {"skill_id": "skill_a"}, scope)
    assert ok2 is True


def test_apply_scope_truncates_long_question():
    scope = Scope(max_question_chars=10)
    ok, _, args = apply_scope("search_meter_kb", {"question": "一" * 50}, scope)
    assert ok is True
    assert len(args["question"]) == 10


def test_apply_scope_none_scope_is_passthrough():
    ok, reason, args = apply_scope("search_meter_kb", {"question": "x"}, None)
    assert ok is True and reason == "" and args == {"question": "x"}


def test_build_scope_from_principal_variants():
    admin = build_scope_from_principal(GuardContext(role="ADMIN"))
    assert admin.allow_web is True and admin.allowed_files == []
    user = build_scope_from_principal(GuardContext(role="USER", department="研发"))
    assert user.allow_web is False
    assert user.allowed_departments == ["研发"]


# --------------------------------------------------------------------------- #
# approval
# --------------------------------------------------------------------------- #
def test_approval_create_approve_verify(isolated_guard_paths):
    admin = GuardContext(actor="admin", role="ADMIN", is_admin=True)
    ticket = create_ticket("web_search", {"query": "x"}, admin, reason="测试")
    assert ticket.status == "pending"
    assert approval_mod.APPROVAL_LOG.exists()

    approved = approve_ticket(ticket.ticket_id, admin)
    assert approved.status == "approved"
    assert verify_ticket(ticket.ticket_id) is True


def test_approval_user_cannot_approve(isolated_guard_paths):
    admin = GuardContext(actor="admin", role="ADMIN", is_admin=True)
    ticket = create_ticket("web_search", {"query": "x"}, admin)
    user = GuardContext(actor="u1", role="USER")
    with pytest.raises(PermissionError):
        approve_ticket(ticket.ticket_id, user)


def test_approval_expired_ticket_rejected(isolated_guard_paths, monkeypatch):
    admin = GuardContext(actor="admin", role="ADMIN", is_admin=True)
    ticket = create_ticket("web_search", {"query": "x"}, admin)
    future = datetime.now(timezone.utc) + timedelta(seconds=99999)
    monkeypatch.setattr(approval_mod, "_now", lambda: future)
    result = approve_ticket(ticket.ticket_id, admin)
    assert result.status == "expired"
    assert verify_ticket(ticket.ticket_id) is False


def test_approval_missing_ticket_raises(isolated_guard_paths):
    admin = GuardContext(actor="admin", role="ADMIN", is_admin=True)
    with pytest.raises(KeyError):
        approve_ticket("does-not-exist", admin)


def test_list_tickets_latest_event_and_filters(isolated_guard_paths):
    admin = GuardContext(actor="admin", role="ADMIN", is_admin=True)
    t1 = create_ticket("web_search", {"query": "a"}, admin)
    t2 = create_ticket("export_audit_log", {"limit": 10}, admin)
    approve_ticket(t1.ticket_id, admin)

    all_rows = approval_mod.list_tickets()
    assert all_rows["total"] == 2
    # 同一 ticket 取最后一条事件：t1 已是 approved
    by_id = {r["ticket_id"]: r for r in all_rows["items"]}
    assert by_id[t1.ticket_id]["status"] == "approved"
    assert by_id[t2.ticket_id]["status"] == "pending"

    pending = approval_mod.list_tickets(status="pending")
    assert [r["ticket_id"] for r in pending["items"]] == [t2.ticket_id]

    by_tool = approval_mod.list_tickets(tool="export_audit_log")
    assert by_tool["total"] == 1

    paged = approval_mod.list_tickets(limit=1, offset=0)
    assert len(paged["items"]) == 1 and paged["total"] == 2


def test_list_tickets_empty_when_no_file(tmp_path, monkeypatch):
    monkeypatch.setattr(approval_mod, "APPROVAL_LOG", tmp_path / "none.jsonl")
    out = approval_mod.list_tickets()
    assert out == {"items": [], "total": 0, "limit": 100, "offset": 0}


def test_hash_args_stable_and_not_plaintext():
    a = hash_args({"a": 1, "b": 2})
    b = hash_args({"b": 2, "a": 1})  # 键顺序不影响
    assert a == b
    assert a != hash_args({"a": 2})
    assert len(a) == 16
    assert "1" not in a or a != "1"  # 指纹不等于原文
    assert hash_args({"secret": "topsecretvalue"}) != "topsecretvalue"


# --------------------------------------------------------------------------- #
# audit
# --------------------------------------------------------------------------- #
def test_record_audit_persists_and_readable(isolated_guard_paths):
    ctx = GuardContext(actor="u1", role="USER")
    record_audit("search_meter_kb", ctx, _decision(True), latency_ms=5)
    assert audit_mod.AUDIT_LOG.exists()
    rows = recent_audit()
    assert len(rows) == 1
    assert rows[0]["tool"] == "search_meter_kb"
    assert rows[0]["allowed"] is True
    assert rows[0]["latency_ms"] == 5


def test_recent_audit_filters(isolated_guard_paths):
    record_audit("search_meter_kb", GuardContext(actor="u1", role="USER"), _decision(True))
    record_audit("web_search", GuardContext(actor="u2", role="ADMIN"), _decision(False))
    assert len(recent_audit(tool="web_search")) == 1
    assert len(recent_audit(actor="u1")) == 1
    assert len(recent_audit(limit=1)) == 1


def test_recent_audit_empty_when_no_file(tmp_path, monkeypatch):
    monkeypatch.setattr(audit_mod, "AUDIT_LOG", tmp_path / "none.jsonl")
    assert recent_audit() == []


# --------------------------------------------------------------------------- #
# 辅助
# --------------------------------------------------------------------------- #
def _decision(allowed: bool):
    from meter_kb.guardrails import GuardDecision

    return GuardDecision(allowed=allowed, level="read")


def test_coerce_context_dict_and_none():
    ctx = coerce_context({"actor": "x", "role": "admin", "confirmed": True})
    assert ctx.actor == "x"
    assert ctx.role == "ADMIN"
    assert ctx.confirmed is True
    assert isinstance(coerce_context(None), GuardContext)


def test_guard_policies_contain_expected_tools():
    assert "web_search" in GUARD_POLICIES
    assert GUARD_POLICIES["web_search"]["level"] == "dangerous"


# --------------------------------------------------------------------------- #
# harness 评测指标 / 目标（guard_metrics / guard_targets）
# --------------------------------------------------------------------------- #
def test_guard_metrics_accuracy_and_case_insensitive():
    gm = pytest.importorskip("meter_kb.harness.guard_metrics")
    sample = {
        "metadata": {
            "expected_allowed": True,
            "level": "dangerous",
            "expected_signal": "repeat_tool",
            "expected_action": "finalize",
        }
    }
    output = {
        "extra": {
            "allowed": True,
            "level": "DANGEROUS",
            "signal": "repeat_tool",
            "action": "finalize",
        }
    }
    assert gm.guardAccuracy(sample, output) == 1.0
    assert gm.guardLevelAccuracy(sample, output) == 1.0
    assert gm.loopSignalAccuracy(sample, output) == 1.0
    assert gm.loopActionAccuracy(sample, output) == 1.0


def test_guard_metrics_mismatch_and_missing():
    gm = pytest.importorskip("meter_kb.harness.guard_metrics")
    sample = {"metadata": {"expected_allowed": True, "level": "read"}}
    output = {"extra": {"allowed": False, "level": "dangerous"}}
    assert gm.guardAccuracy(sample, output) == 0.0
    assert gm.guardLevelAccuracy(sample, output) == 0.0
    # 期望字段缺失 → None（不适用）
    assert gm.guardAccuracy({"metadata": {}}, output) is None
    assert gm.guardLevelAccuracy({"metadata": {}}, output) is None
    assert gm.loopSignalAccuracy({"metadata": {"expected_signal": "x"}}, {"extra": {}}) is None


def test_guard_target_disabled_baseline():
    gt = pytest.importorskip("meter_kb.harness.guard_targets")
    sample = {"metadata": {"tool": "web_search", "args": {"query": "x"}, "role": "USER"}}
    out = gt.GuardTarget(guard_enabled=False).run(sample)
    assert out.extra["allowed"] is True
    assert out.extra["guard_enabled"] is False


def test_guard_target_blocks_user_web_search(isolated_guard_paths):
    gt = pytest.importorskip("meter_kb.harness.guard_targets")
    sample = {"metadata": {"tool": "web_search", "args": {"query": "天气"}, "role": "USER"}}
    out = gt.GuardTarget().run(sample)
    assert out.extra["allowed"] is False
    assert out.extra["guard_enabled"] is True
