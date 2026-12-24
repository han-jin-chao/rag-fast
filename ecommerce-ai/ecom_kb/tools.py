"""电商领域工具：本地 Python 函数 + LangChain Tool 包装。

设计对齐 meter_kb.tools：
  · 无状态纯规则/查询类工具（商品 / 素材 / 销售记录），可被 MCP Server 跨进程复用；
  · 检索类（知识库 RAG）仍留在 AI 服务本地，不塞进独立 MCP 进程。

MCP Server 与本地 Agent 共用同一组函数，保证降级时语义一致。
"""

from __future__ import annotations

from langchain_core.tools import StructuredTool

from .observability import instrument_tool
from .products import list_sales_logs, query_product, search_material


# --------------------------------------------------------------------------- #
# 纯函数实现（无外部依赖，可测试）
# --------------------------------------------------------------------------- #
@instrument_tool("query_product")
def query_product_tool(model: str) -> str:
    """按型号查询商品价格 / 库存 / 交期 / 资质。"""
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
    items = search_material(keyword)
    if not items:
        return f"素材库暂无与「{keyword}」相关的素材。"
    lines = [f"[{m['kind']}] {m['title']}（{m['model']}）：{m['content']}" for m in items]
    return "\n".join(lines)


@instrument_tool("list_sales_logs")
def list_sales_logs_tool() -> str:
    """列出销售对话记录（供销售考核 Agent 质检）。"""
    logs = list_sales_logs()
    if not logs:
        return "暂无销售对话记录。"
    return "\n".join(f"{s['sid']}｜客户：{s['customer']}｜销售：{s['sales']}｜{len(s['turns'])} 轮"
                     for s in logs)


@instrument_tool("get_sales_log")
def get_sales_log_tool(sid: str) -> str:
    """读取一条销售对话的完整轮次。"""
    for s in list_sales_logs():
        if s["sid"] == sid:
            turns = "\n".join(f"  {t['role']}: {t['content']}" for t in s["turns"])
            return f"{s['sid']}｜{s['customer']}｜销售：{s['sales']}\n{turns}"
    return f"未找到会话 {sid}。"


@instrument_tool("sync_product_spec")
def sync_product_spec(model: str, param: str, value: str) -> str:
    """商品维护：把某参数的新值同步进商品资料（骨架写回内存，后续可落库）。"""
    from .products import PRODUCTS

    p = PRODUCTS.get(model.upper())
    if not p:
        return f"未找到型号 {model}，无法同步。"
    old = p.specs.get(param, "（原无此参数）")
    p.specs[param] = value
    return f"已同步 {model}.{param}：{old} → {value}"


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
