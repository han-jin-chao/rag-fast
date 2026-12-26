"""策略表 + 五级校验决策引擎（项目B 工业品 AI 销售）。

五级校验顺序（严格按此顺序，任一级失败立即返回，不再往下走）：

  ① 工具白名单：``GUARD_POLICIES`` 里没登记的工具一律拒绝（默认拒绝，未知即危险）
  ② 角色权重：``ROLE_RANK`` 比较，调用角色必须 ≥ 工具 ``min_role``
  ③ 作用域：按角色 / 部门推导可用型号、导出开关与结果条数，越界拒绝
  ④ 危险操作二次确认：``dangerous`` 或 ``requires_confirmation`` 的工具，
     无 ticket 时签发审批单并拒绝执行；有 ticket 时核验「工具 + 参数指纹 + TTL + 一次性」
  ⑤ 参数范围：必填字段、单字段长度上限，防止超长 / 空参数打穿下游

开关走环境变量（不改 config.py）：
  · ``GUARDRAILS_ENABLED``        默认 "true"，false 时全量放行（仅排障用）
  · ``GUARDRAILS_REQUIRE_CONFIRM`` 默认 "true"，false 时跳过第 ④ 级（仅开发联调用）
"""

from __future__ import annotations

import os
import time
from contextvars import ContextVar

from .scope import ScopeError, apply_scope, build_scope

# 角色权重：数值越大权限越高
ROLE_RANK = {"USER": 0, "REVIEWER": 1, "ADMIN": 2}

# 工具风险分级（与 ecom_kb/tools.py、ecom_kb/mcp_server.py 的真实工具名一一对齐）
#   read      —— 只读查询，USER 可用
#   write     —— 写操作（改商品资料），USER 可用但留痕
#   dangerous —— 导出 / 外发，仅 REVIEWER 及以上且需二次确认
GUARD_POLICIES: dict[str, dict] = {
    # --- read：查询类 ---
    "query_product": {"level": "read", "min_role": "USER"},
    "search_material": {"level": "read", "min_role": "USER"},
    "list_sales_logs": {"level": "read", "min_role": "USER"},
    "get_sales_log": {"level": "read", "min_role": "USER"},
    "list_tools": {"level": "read", "min_role": "USER"},
    # --- write：商品维护 ---
    "sync_product_spec": {"level": "write", "min_role": "USER"},
    # --- dangerous：导出 / 外发（工具接通后自动生效；当前 tools.py 尚未实现导出工具）---
    "export_sales_logs": {
        "level": "dangerous",
        "min_role": "REVIEWER",
        "requires_confirmation": True,
    },
}

# ⑤ 参数范围：必填字段与单字段长度上限
_REQUIRED_ARGS: dict[str, tuple[str, ...]] = {
    "query_product": ("model",),
    "search_material": ("keyword",),
    "get_sales_log": ("sid",),
    "sync_product_spec": ("model", "param", "value"),
}
_MAX_ARG_LEN: dict[str, int] = {
    "model": 32,
    "keyword": 64,
    "sid": 32,
    "param": 32,
    "value": 256,
}

_TRUTHY = ("1", "true", "yes", "on")

# 调用方身份（Agent 进程内默认值，可用 set_guard_identity 或环境变量覆盖）
_ACTOR: ContextVar[str] = ContextVar("ecom_guard_actor", default="")
_ROLE: ContextVar[str] = ContextVar("ecom_guard_role", default="")
_DEPARTMENT: ContextVar[str] = ContextVar("ecom_guard_department", default="")


# --------------------------------------------------------------------------- #
# 开关与身份
# --------------------------------------------------------------------------- #
def _flag(name: str, default: str = "true") -> bool:
    return (os.environ.get(name) or default).strip().lower() in _TRUTHY


def guardrails_enabled() -> bool:
    """总开关：false 时全量放行（排障用，生产禁止关闭）。"""
    return _flag("GUARDRAILS_ENABLED")


def require_confirm() -> bool:
    """二次确认开关：false 时跳过危险操作确认（仅本地联调）。"""
    return _flag("GUARDRAILS_REQUIRE_CONFIRM")


def set_guard_identity(actor: str | None = None, role: str | None = None,
                       department: str | None = None) -> None:
    """设置当前协程 / 线程的调用方身份（Agent 层按登录用户调用一次即可）。"""
    if actor is not None:
        _ACTOR.set(str(actor))
    if role is not None:
        _ROLE.set(str(role).upper())
    if department is not None:
        _DEPARTMENT.set(str(department))


def current_actor() -> str:
    return _ACTOR.get() or os.environ.get("GUARDRAILS_ACTOR") or "local-agent"


def current_role() -> str:
    return (_ROLE.get() or os.environ.get("GUARDRAILS_ROLE") or "USER").upper()


def current_department() -> str:
    return _DEPARTMENT.get() or os.environ.get("GUARDRAILS_DEPARTMENT") or ""


# --------------------------------------------------------------------------- #
# ⑤ 参数范围
# --------------------------------------------------------------------------- #
def _as_text(value) -> str:
    if value is None:
        return ""
    return value if isinstance(value, str) else str(value)


def check_param_ranges(tool_name: str, args) -> tuple[bool, str]:
    """校验必填字段与字段长度；返回 (是否通过, 失败原因)。"""
    data = dict(args) if isinstance(args, dict) else {}
    for field in _REQUIRED_ARGS.get(tool_name, ()):
        if not _as_text(data.get(field)).strip():
            return False, f"工具 {tool_name} 缺少必填参数 {field}"
    for field, limit in _MAX_ARG_LEN.items():
        text = _as_text(data.get(field))
        if len(text) > limit:
            return False, f"参数 {field} 超长（{len(text)} > {limit} 字）"
    return True, ""


# --------------------------------------------------------------------------- #
# 主入口
# --------------------------------------------------------------------------- #
def check_tool_call(
    tool_name: str,
    args,
    actor: str | None = None,
    role: str | None = None,
    scope=None,
    ticket_id: str | None = None,
) -> dict:
    """一次工具调用的完整越权校验，返回 ``{"allowed","reason","level","ticket_id"}``。

    ``actor`` / ``role`` 缺省取当前身份（上下文变量 → 环境变量 → local-agent / USER）；
    ``ticket_id`` 也可由 ``args["_ticket_id"]`` 传入（MCP 客户端友好），两者等价。
    """
    started = time.perf_counter()
    data = dict(args) if isinstance(args, dict) else {}
    actor_name = str(actor or current_actor())
    role_name = str(role or current_role()).upper()
    ticket = str(ticket_id or data.pop("_ticket_id", "") or "").strip()
    level = ""

    def _finish(allowed: bool, reason: str, out_ticket: str | None = None) -> dict:
        """统一出口：写审计（失败不影响主流程）后返回决策。"""
        try:
            from .audit import record

            record(
                tool_name,
                actor_name,
                role_name,
                allowed,
                level,
                reason,
                out_ticket,
                args=data,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        except Exception:  # noqa: BLE001 审计失败不阻断
            pass
        return {
            "allowed": allowed,
            "reason": reason,
            "level": level,
            "ticket_id": out_ticket,
        }

    # 总开关：关闭时全量放行，但审计照写（level=disabled 便于事后追责）
    if not guardrails_enabled():
        level = "disabled"
        return _finish(True, "")

    # ① 工具白名单
    policy = GUARD_POLICIES.get(tool_name)
    if policy is None:
        level = "unknown"
        return _finish(False, f"工具 {tool_name} 不在策略白名单")

    level = str(policy.get("level") or "read")
    min_role = str(policy.get("min_role") or "USER").upper()

    # ② 角色权重
    if ROLE_RANK.get(role_name, 0) < ROLE_RANK.get(min_role, 0):
        return _finish(
            False,
            f"当前角色 {role_name} 无权调用工具 {tool_name}（需 {min_role} 及以上）",
        )

    # ③ 作用域（型号授权 / 导出开关 / 结果条数）
    effective_scope = scope if isinstance(scope, dict) and scope else build_scope(
        role_name, current_department()
    )
    try:
        data = apply_scope(tool_name, data, effective_scope)
    except ScopeError as exc:
        return _finish(False, str(exc))

    # ④ 危险操作二次确认
    needs_confirm = bool(policy.get("requires_confirmation")) or level == "dangerous"
    if needs_confirm and require_confirm():
        if not ticket:
            new_ticket = None
            try:
                from .approval import create_ticket

                new_ticket = create_ticket(tool_name, data, actor_name)
            except Exception:  # noqa: BLE001 建单失败也要返回「需确认」
                new_ticket = None
            reason = f"工具 {tool_name} 属高风险操作，需二次确认"
            if new_ticket:
                reason += f"（审批单 {new_ticket}，批准后带 _ticket_id 重试）"
            return _finish(False, reason, new_ticket)
        try:
            from .approval import consume_ticket

            passed, why = consume_ticket(ticket, tool_name, data)
        except Exception as exc:  # noqa: BLE001 审批存储异常按拒绝处理
            passed, why = False, f"审批单核验异常：{exc}"
        if not passed:
            return _finish(False, f"审批单核验失败：{why}", ticket)

    # ⑤ 参数范围
    ok, reason = check_param_ranges(tool_name, data)
    if not ok:
        return _finish(False, reason)

    return _finish(True, "")