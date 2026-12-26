"""操作作用域：按角色 / 部门推导可用型号、导出开关与结果条数，并裁剪参数。

纯标准库。``apply_scope`` 返回**新**参数字典，不修改调用方传入的 args；
越界即抛 ``ScopeError``，由 policy 层转成「拒绝 + 原因」。
"""

from __future__ import annotations

import os

# 需要校验授权型号的商品类工具
_PRODUCT_TOOLS = {"query_product"}
# 需要下发结果条数上限的查询类工具
_LIMITED_TOOLS = {"query_product", "search_material", "list_sales_logs"}
# 导出 / 外发类工具：受 allow_export 开关约束
_EXPORT_TOOLS = {"export_sales_logs"}

_TRUTHY = ("1", "true", "yes", "on")


class ScopeError(ValueError):
    """作用域校验失败（越界型号、无导出权限等）。"""


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name) or default)
    except (TypeError, ValueError):
        return default


def _env_products(department: str = "") -> list[str]:
    """授权型号白名单：优先按部门键 ``GUARDRAILS_ALLOWED_PRODUCTS_<部门>``，否则取全局键。

    取值为逗号分隔的型号串；空表示不限制。
    """
    raw = ""
    if department:
        raw = os.environ.get(f"GUARDRAILS_ALLOWED_PRODUCTS_{department.upper()}", "")
    raw = raw or os.environ.get("GUARDRAILS_ALLOWED_PRODUCTS", "")
    return [item.strip().upper() for item in raw.split(",") if item.strip()]


def build_scope(role: str, department: str | None = None) -> dict:
    """按角色推导作用域：ADMIN 全量、REVIEWER 可导出、USER 受限且禁止导出。"""
    role_name = str(role or "USER").upper()
    dept = str(department or "")
    if role_name == "ADMIN":
        return {
            "allowed_products": [],
            "allow_export": True,
            "max_results": _env_int("GUARDRAILS_MAX_RESULTS_ADMIN", 50),
        }
    if role_name == "REVIEWER":
        return {
            "allowed_products": [],
            "allow_export": True,
            "max_results": _env_int("GUARDRAILS_MAX_RESULTS_REVIEWER", 30),
        }
    return {
        "allowed_products": _env_products(dept),
        "allow_export": False,
        "max_results": _env_int("GUARDRAILS_MAX_RESULTS", 10),
    }


def apply_scope(tool_name: str, args, scope) -> dict:
    """校验并裁剪参数，返回新参数字典；越界抛 ``ScopeError``。

    - 商品类工具：``allowed_products`` 非空时型号必须在白名单内；
    - 导出类工具：``allow_export=False`` 直接拒绝；
    - 查询类工具：注入 ``_max_results`` 供下游限量（不影响工具签名，纯元数据）。
    """
    new_args = dict(args) if isinstance(args, dict) else {}
    if not isinstance(scope, dict) or not scope:
        return new_args

    allowed = [str(m).strip().upper() for m in (scope.get("allowed_products") or []) if str(m).strip()]
    if tool_name in _PRODUCT_TOOLS and allowed:
        model = str(new_args.get("model") or "").strip().upper()
        if model and model not in allowed:
            raise ScopeError(f"型号 {model} 不在当前角色 / 部门授权范围内")

    if tool_name in _EXPORT_TOOLS and not scope.get("allow_export"):
        raise ScopeError("当前角色不允许导出 / 外发数据（需 REVIEWER 及以上）")

    try:
        max_results = int(scope.get("max_results") or 0)
    except (TypeError, ValueError):
        max_results = 0
    if max_results > 0 and tool_name in _LIMITED_TOOLS:
        new_args["_max_results"] = max_results

    return new_args