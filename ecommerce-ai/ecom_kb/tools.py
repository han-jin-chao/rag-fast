"""电商领域工具：本地 Python 函数 + LangChain Tool 包装。

设计对齐 meter_kb.tools：
  · 无状态纯规则/查询类工具（商品 / 素材 / 销售记录），可被 MCP Server 跨进程复用；
  · 检索类（知识库 RAG）仍留在 AI 服务本地，不塞进独立 MCP 进程。

MCP Server 与本地 Agent 共用同一组函数，保证降级时语义一致。
"""

from __future__ import annotations

import json

from langchain_core.tools import StructuredTool

from .guardrails import check_tool_call
from .observability import instrument_tool
from .products import list_sales_logs, query_product, search_material


def _guard(tool_name: str, args: dict) -> str | None:
    """越权校验闸门：通过返回 None；被拒返回给模型的提示文案（不抛异常）。

    身份（actor / role）由 guardrails 的上下文变量 / 环境变量决定，缺省为
    local-agent / USER；被拒时模型可据文案自我修正后重试。
    """
    res = check_tool_call(tool_name, args)
    if res["allowed"]:
        return None
    reason = res["reason"]
    if res.get("ticket_id"):
        reason = f"{reason}（审批单 {res['ticket_id']}，批准后带 _ticket_id 重试）"
    return f"[动作被拦截] {reason}"


# --------------------------------------------------------------------------- #
# 纯函数实现（无外部依赖，可测试）
# --------------------------------------------------------------------------- #
@instrument_tool("query_product")
def query_product_tool(model: str) -> str:
    """按型号查询商品价格 / 库存 / 交期 / 资质。"""
    denied = _guard("query_product", {"model": model})
    if denied:
        return denied
    p = query_product(model)
    if not p:
        return f"未找到型号 {model}，请确认型号或联系销售。"
    specs = "，".join(f"{k}: {v}" for k, v in p["specs"].items())
    return (
        f"型号：{p['model']}（{p['category']}）\n"
        f"参数：{specs}\n"
        f"单价：{p['price']} 元\n库存：{p['stock']} 只\n交期：{p['lead_time']}\n"
        f"资质：{'、'.join(p['certs']) or '无'}"
    )


@instrument_tool("search_material")
def search_material_tool(keyword: str) -> str:
    """检索素材中台的规格书 / 图片 / 文案。"""
    denied = _guard("search_material", {"keyword": keyword})
    if denied:
        return denied
    items = search_material(keyword)
    if not items:
        return f"素材库暂无与「{keyword}」相关的素材。"
    lines = [f"[{m['kind']}] {m['title']}（{m['model']}）：{m['content']}" for m in items]
    return "\n".join(lines)


@instrument_tool("list_sales_logs")
def list_sales_logs_tool() -> str:
    """列出销售对话记录（供销售考核 Agent 质检）。"""
    denied = _guard("list_sales_logs", {})
    if denied:
        return denied
    logs = list_sales_logs()
    if not logs:
        return "暂无销售对话记录。"
    return "\n".join(f"{s['sid']}｜客户：{s['customer']}｜销售：{s['sales']}｜{len(s['turns'])} 轮"
                     for s in logs)


@instrument_tool("get_sales_log")
def get_sales_log_tool(sid: str) -> str:
    """读取一条销售对话的完整轮次。"""
    denied = _guard("get_sales_log", {"sid": sid})
    if denied:
        return denied
    for s in list_sales_logs():
        if s["sid"] == sid:
            turns = "\n".join(f"  {t['role']}: {t['content']}" for t in s["turns"])
            return f"{s['sid']}｜{s['customer']}｜销售：{s['sales']}\n{turns}"
    return f"未找到会话 {sid}。"


@instrument_tool("sync_product_spec")
def sync_product_spec(model: str, param: str, value: str) -> str:
    """商品维护：把某参数的新值同步进商品资料（骨架写回内存，后续可落库）。"""
    denied = _guard("sync_product_spec", {"model": model, "param": param, "value": value})
    if denied:
        return denied
    from .products import PRODUCTS

    p = PRODUCTS.get(model.upper())
    if not p:
        return f"未找到型号 {model}，无法同步。"
    old = p.specs.get(param, "（原无此参数）")
    p.specs[param] = value
    return f"已同步 {model}.{param}：{old} → {value}"


@instrument_tool("export_sales_logs")
def export_sales_logs(format: str = "json", limit: int = 20) -> str:
    """导出销售对话记录（危险操作：需 REVIEWER 及以上 + 二次确认）。

    导出的数据会离开系统边界，因此走 guardrails 的 dangerous 分级：
    无审批单时返回审批单号，批准后带 `_ticket_id` 重试才真正导出。
    """
    args = {"format": format, "limit": limit}
    denied = _guard("export_sales_logs", args)
    if denied:
        return denied
    fmt = (format or "json").strip().lower()
    if fmt not in ("json", "csv", "md"):
        return "不支持的导出格式，仅支持 json / csv / md。"
    try:
        size = int(limit)
    except (TypeError, ValueError):
        return "limit 必须是整数。"
    if size <= 0 or size > 200:
        return "limit 必须在 1~200 之间。"

    logs = list_sales_logs()[:size]
    if not logs:
        return "暂无销售对话记录，未导出。"
    rows = [
        {
            "sid": s["sid"],
            "customer": s["customer"],
            "sales": s["sales"],
            "turns": len(s["turns"]),
        }
        for s in logs
    ]
    if fmt == "json":
        body = json.dumps(rows, ensure_ascii=False, indent=2)
    elif fmt == "csv":
        body = "sid,customer,sales,turns\n" + "\n".join(
            f"{r['sid']},{r['customer']},{r['sales']},{r['turns']}" for r in rows
        )
    else:
        body = "| sid | 客户 | 销售 | 轮次 |\n| --- | --- | --- | --- |\n" + "\n".join(
            f"| {r['sid']} | {r['customer']} | {r['sales']} | {r['turns']} |" for r in rows
        )
    return f"已导出 {len(rows)} 条销售记录（{fmt}）：\n{body}"


# --------------------------------------------------------------------------- #
# LangChain Tool 包装（本地 Agent 使用；MCP Server 复用上方同名纯函数）
# --------------------------------------------------------------------------- #
def build_local_tools() -> list[StructuredTool]:
    """构造本地工具集（MCP 不可用时的降级实现）。"""
    return [
        StructuredTool.from_function(
            func=query_product_tool,
            name="query_product",
            description="按型号查询商品价格、库存、交期与资质。",
        ),
        StructuredTool.from_function(
            func=search_material_tool,
            name="search_material",
            description="检索素材中台的规格书、图片与宣传文案。",
        ),
        StructuredTool.from_function(
            func=list_sales_logs_tool,
            name="list_sales_logs",
            description="列出销售对话记录，供销售考核质检。",
        ),
        StructuredTool.from_function(
            func=get_sales_log_tool,
            name="get_sales_log",
            description="读取一条销售对话的完整轮次。",
        ),
        StructuredTool.from_function(
            func=sync_product_spec,
            name="sync_product_spec",
            description="把参数新值同步进商品资料（商品维护 Agent 用）。",
        ),
        StructuredTool.from_function(
            func=export_sales_logs,
            name="export_sales_logs",
            description=(
                "导出销售对话记录（json/csv/md，最多 200 条）。"
                "危险操作：需 REVIEWER 及以上角色并完成二次确认。"
            ),
        ),
    ]


# 供 MCP Server / Client 共用的降级映射（同名同语义）
LOCAL_FALLBACK = {
    "query_product": lambda a: query_product_tool(str(a.get("model") or "")),
    "search_material": lambda a: search_material_tool(str(a.get("keyword") or "")),
    "list_sales_logs": lambda a: list_sales_logs_tool(),
    "get_sales_log": lambda a: get_sales_log_tool(str(a.get("sid") or "")),
    "sync_product_spec": lambda a: sync_product_spec(
        str(a.get("model") or ""), str(a.get("param") or ""), str(a.get("value") or "")
    ),
    "export_sales_logs": lambda a: export_sales_logs(
        str(a.get("format") or "json"), a.get("limit", 20)
    ),
}

__all__ = [
    "query_product_tool",
    "search_material_tool",
    "list_sales_logs_tool",
    "get_sales_log_tool",
    "sync_product_spec",
    "build_local_tools",
    "LOCAL_FALLBACK",
]
