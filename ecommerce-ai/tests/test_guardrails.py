"""项目B guardrails 越权防护单元测试。

覆盖任务要求的 8 类场景：
  1. 白名单外工具被拒
  2. USER 调 dangerous 工具被拒（需 REVIEWER）
  3. dangerous 工具无 ticket 返回审批单、不执行
  4. 带正确 ticket 重试成功
  5. 带 ticket 但改了参数 → 拒绝（指纹不一致）
  6. read 工具 USER 可直接通过
  7. 审计文件写入且参数脱敏
  8. 空参数 / None 参数不抛异常

全部离线、确定性：审计与审批单落盘路径一律重定向到 tmp_path，不污染仓库 data/。
"""

from __future__ import annotations

import json

import pytest

from ecom_kb.guardrails import (
    GUARD_POLICIES,
    ROLE_RANK,
    ScopeError,
    apply_scope,
    build_scope,
    check_tool_call,
    consume_ticket,
    create_ticket,
    hash_args,
    mask_args,
)


@pytest.fixture
def guard_env(tmp_path, monkeypatch):
    """把审计 / 审批单落盘路径指向临时目录，并清理可能影响作用域的环境变量。"""
    import ecom_kb.guardrails.approval as approval_mod
    import ecom_kb.guardrails.audit as audit_mod

    audit_log = tmp_path / "audit.jsonl"
    approval_log = tmp_path / "approvals.jsonl"
    monkeypatch.setattr(audit_mod, "AUDIT_LOG", audit_log)
    monkeypatch.setattr(approval_mod, "APPROVAL_LOG", approval_log)
    monkeypatch.setattr(approval_mod, "GUARD_DIR", tmp_path)

    # 确保开关为默认开启，且无遗留的型号白名单
    monkeypatch.delenv("GUARDRAILS_ENABLED", raising=False)
    monkeypatch.delenv("GUARDRAILS_REQUIRE_CONFIRM", raising=False)
    monkeypatch.delenv("GUARDRAILS_ALLOWED_PRODUCTS", raising=False)
    return {"audit": audit_log, "approval": approval_log}


def _last_audit(path) -> dict:
    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    return json.loads(lines[-1])


# ---------------------------- 1.5 工具函数级接线 ---------------------------- #
def test_export_tool_blocks_user(guard_env, monkeypatch):
    """USER 直接调导出工具：必须被 guard 拦下，且不产生导出内容。"""
    from ecom_kb.tools import export_sales_logs

    monkeypatch.setenv("GUARDRAILS_ROLE", "USER")
    out = export_sales_logs("json", 5)
    assert out.startswith("[动作被拦截]")
    assert "REVIEWER" in out
    assert "已导出" not in out


def test_export_tool_requires_ticket_for_reviewer(guard_env, monkeypatch):
    """REVIEWER 无审批单：返回审批单号而不是数据。"""
    from ecom_kb.tools import export_sales_logs

    monkeypatch.setenv("GUARDRAILS_ROLE", "REVIEWER")
    out = export_sales_logs("json", 5)
    assert out.startswith("[动作被拦截]")
    assert "审批单" in out


def test_export_tool_rejects_bad_format(guard_env, monkeypatch):
    """即使通过鉴权，非法格式也要被参数校验拦下。"""
    from ecom_kb.tools import export_sales_logs

    monkeypatch.setenv("GUARDRAILS_ENABLED", "false")
    assert "不支持的导出格式" in export_sales_logs("xml", 5)
    assert "limit 必须是整数" in export_sales_logs("json", "abc")
    assert "limit 必须在 1~200" in export_sales_logs("json", 0)


# ---------------------------- 1. 白名单 ---------------------------- #
def test_unknown_tool_rejected(guard_env):
    res = check_tool_call("no_such_tool", {}, role="ADMIN")
    assert res["allowed"] is False
    assert res["level"] == "unknown"
    assert "白名单" in res["reason"]


# ---------------------------- 2. 角色权重 ---------------------------- #
def test_user_cannot_call_dangerous(guard_env):
    assert GUARD_POLICIES["export_sales_logs"]["level"] == "dangerous"
    res = check_tool_call("export_sales_logs", {}, role="USER")
    assert res["allowed"] is False
    assert "REVIEWER" in res["reason"]
    assert res["level"] == "dangerous"


# ---------------------------- 3. 无 ticket 签发审批单 ---------------------------- #
def test_dangerous_without_ticket_returns_ticket(guard_env):
    res = check_tool_call("export_sales_logs", {}, role="REVIEWER", actor="u1")
    assert res["allowed"] is False
    assert res["ticket_id"]
    assert "二次确认" in res["reason"]
    # 审批单已落盘
    assert guard_env["approval"].exists()


# ---------------------------- 4. 正确 ticket 重试成功 ---------------------------- #
def test_dangerous_with_valid_ticket_succeeds(guard_env):
    first = check_tool_call("export_sales_logs", {"scope": "all"}, role="REVIEWER", actor="u1")
    assert first["allowed"] is False
    tid = first["ticket_id"]
    assert tid

    retry = check_tool_call(
        "export_sales_logs", {"scope": "all"}, role="REVIEWER", actor="u1", ticket_id=tid
    )
    assert retry["allowed"] is True
    assert retry["reason"] == ""


# ---------------------------- 5. 指纹不一致拒绝 ---------------------------- #
def test_ticket_with_changed_args_rejected(guard_env):
    first = check_tool_call("export_sales_logs", {"scope": "all"}, role="REVIEWER")
    tid = first["ticket_id"]
    assert tid

    retry = check_tool_call(
        "export_sales_logs", {"scope": "only-mine"}, role="REVIEWER", ticket_id=tid
    )
    assert retry["allowed"] is False
    assert "不一致" in retry["reason"]


def test_ticket_single_use(guard_env):
    """审批单一次性：同一 ticket 二次使用应被拒（防重放）。"""
    first = check_tool_call("export_sales_logs", {"scope": "all"}, role="REVIEWER")
    tid = first["ticket_id"]
    assert check_tool_call(
        "export_sales_logs", {"scope": "all"}, role="REVIEWER", ticket_id=tid
    )["allowed"] is True
    assert check_tool_call(
        "export_sales_logs", {"scope": "all"}, role="REVIEWER", ticket_id=tid
    )["allowed"] is False


# ---------------------------- 6. read 工具 USER 直通 ---------------------------- #
def test_read_tool_user_allowed(guard_env):
    res = check_tool_call("query_product", {"model": "DTZ1352"}, role="USER")
    assert res["allowed"] is True
    assert res["level"] == "read"
    assert ROLE_RANK["USER"] == 0


def test_read_tool_injects_max_results(guard_env):
    """USER 作用域应下发 _max_results 元数据（不影响工具签名）。"""
    scope = build_scope("USER")
    out = apply_scope("query_product", {"model": "DTZ1352"}, scope)
    assert out["_max_results"] == scope["max_results"]


def test_scope_rejects_out_of_range_product(monkeypatch):
    """型号白名单外 → ScopeError。"""
    scope = {"allowed_products": ["DTZ1352"], "allow_export": False, "max_results": 10}
    with pytest.raises(ScopeError):
        apply_scope("query_product", {"model": "XXXX"}, scope)
    # 白名单内正常通过
    assert apply_scope("query_product", {"model": "DTZ1352"}, scope)["model"] == "DTZ1352"


# ---------------------------- 7. 审计写入 + 脱敏 ---------------------------- #
def test_audit_written_and_masked(guard_env):
    res = check_tool_call(
        "search_material",
        {
            "keyword": "0.2S",
            "contact_phone": "13812345670",
            "email": "zhangsan@example.com",
            "api_key": "pk-secret-123",
        },
        role="USER",
        actor="alice",
    )
    assert res["allowed"] is True

    entry = _last_audit(guard_env["audit"])
    assert entry["tool"] == "search_material"
    assert entry["allowed"] is True
    assert entry["actor"] == "alice"
    # 脱敏断言
    masked = entry["args"]
    assert masked["contact_phone"] == "138****5670"
    assert masked["email"] == "z***@example.com"
    assert masked["api_key"] == "***"
    # 原文不得落盘
    raw = guard_env["audit"].read_text(encoding="utf-8")
    assert "13812345670" not in raw
    assert "zhangsan@example.com" not in raw
    assert "pk-secret-123" not in raw


def test_mask_args_recursive():
    out = mask_args({"a": {"token": "abc", "note": "call 13900001111"}, "b": ["x@y.com"]})
    assert out["a"]["token"] == "***"
    assert out["a"]["note"] == "call 139****1111"
    assert out["b"][0] == "x***@y.com"


# ---------------------------- 8. 空 / None 参数不抛异常 ---------------------------- #
@pytest.mark.parametrize("args", [None, {}, {"model": ""}, {"model": None}])
def test_empty_args_no_exception(guard_env, args):
    res = check_tool_call("query_product", args, role="USER")
    assert res["allowed"] is False
    assert isinstance(res["reason"], str)


def test_none_tool_name_no_exception(guard_env):
    res = check_tool_call(None, None, role="USER")
    assert res["allowed"] is False


def test_args_non_dict_no_exception(guard_env):
    """非 dict 参数（字符串 / 列表）应被兜底为空参处理。"""
    res = check_tool_call("search_material", "not-a-dict", role="USER")
    assert res["allowed"] is False


# ---------------------------- 审批单单元行为 ---------------------------- #
def test_hash_args_stable():
    assert hash_args({"a": 1, "b": 2}) == hash_args({"b": 2, "a": 1})
    assert hash_args({"a": 1}) != hash_args({"a": 2})


def test_consume_ticket_mismatch_tool(guard_env):
    tid = create_ticket("export_sales_logs", {"scope": "all"}, "u1")
    ok, why = consume_ticket(tid, "sync_product_spec", {"scope": "all"})
    assert ok is False
    assert "不一致" in why


def test_consume_ticket_unknown(guard_env):
    ok, why = consume_ticket("deadbeef", "export_sales_logs", {})
    assert ok is False
    assert "不存在" in why


def test_policy_table_covers_real_tools():
    """策略表须覆盖 tools.py / mcp_server.py 的真实工具名。"""
    for name in (
        "query_product",
        "search_material",
        "list_sales_logs",
        "get_sales_log",
        "sync_product_spec",
        "list_tools",
    ):
        assert name in GUARD_POLICIES
    assert GUARD_POLICIES["sync_product_spec"]["level"] == "write"
