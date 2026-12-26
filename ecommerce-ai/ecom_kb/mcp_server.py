"""工业品电商平台 MCP Server（Model Context Protocol）。

把电商「无状态查询 / 规则类工具」封装成独立进程服务，供任意 MCP Client 跨进程 / 跨团队复用：

  · query_product       按型号查商品价格 / 库存 / 交期 / 资质
  · search_material     检索素材中台（规格书 / 图片 / 文案）
  · list_sales_logs     列出销售对话记录
  · get_sales_log       读取一条销售对话完整轮次
  · sync_product_spec   同步商品参数（商品维护）

设计要点对齐 meter_kb.mcp_server：
  1. 只暴露无状态工具，不依赖向量索引闭包，可被其它系统直接复用；
  2. 工具名与本地实现完全一致，Client 端可无缝替换本地实现，降级语义不变；
  3. 每次调用落审计（JSONL，append-only）并记录耗时；
  4. 支持 stdio（随 AI 服务部署）与 streamable_http（独立部署，端口 8766）。

运行方式：
  python -X utf8 -m ecom_kb.mcp_server                              # stdio
  python -X utf8 -m ecom_kb.mcp_server --transport http --port 8766  # 独立 HTTP
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

# 允许直接 `python ecom_kb/mcp_server.py` 运行：把项目根加入 import 路径
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from ecom_kb.config import (
    MCP_ALLOWED_HOSTS,
    MCP_AUDIT_LOG,
    MCP_AUTH_TOKEN,
    MCP_PROTOCOL_VERSION,
    MCP_SERVER_NAME,
)
from ecom_kb.guardrails import check_tool_call
from ecom_kb.tools import (
    export_sales_logs as _export_sales_logs,
    get_sales_log_tool as _get_sales_log,
    list_sales_logs_tool as _list_sales_logs,
    query_product_tool as _query_product,
    search_material_tool as _search_material,
    sync_product_spec as _sync_product_spec,
)

_audit_path = Path(MCP_AUDIT_LOG)


def _audit(record: dict) -> None:
    try:
        _audit_path.parent.mkdir(parents=True, exist_ok=True)
        with _audit_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001
        pass


def _run_tool(name: str, arguments: dict, fn) -> str:
    """统一计时 + 审计 + 异常兜底。"""
    t0 = time.perf_counter()
    try:
        result = fn()
        _audit({
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "tool": name, "ok": True,
            "ms": int((time.perf_counter() - t0) * 1000),
            "arguments": arguments,
        })
        return result
    except Exception as exc:  # noqa: BLE001
        _audit({
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "tool": name, "ok": False,
            "ms": int((time.perf_counter() - t0) * 1000),
            "arguments": arguments, "error": str(exc),
        })
        return f"【MCP 工具错误】{name}：{exc}"


def _authorize(tool_name: str, args: dict) -> tuple[dict, str]:
    """工具调用前的鉴权闸门：返回 (决策, 拒绝文案)。通过时文案为空。

    身份取自 guardrails 的上下文变量 / 环境变量（缺省 local-agent / USER）；
    被拒时把原因回给调用方，模型可据文案自我修正后重试。
    """
    decision = check_tool_call(tool_name, args)
    if decision["allowed"]:
        return decision, ""
    text = f"【鉴权拒绝】{decision['reason']}"
    if decision.get("ticket_id"):
        text += f"（审批单：{decision['ticket_id']}，批准后带 _ticket_id 重试）"
    return decision, text


mcp = FastMCP(
    MCP_SERVER_NAME,
    instructions=(
        "工业品电商平台工具服务：商品查询、素材检索、销售对话记录读取与商品参数同步。"
        f"仅提供无状态查询 / 规则能力，供 MCP Client 跨进程调用。协议版本 {MCP_PROTOCOL_VERSION}。"
    ),
)


@mcp.tool()
def query_product(model: str) -> str:
    """按型号查询商品价格、库存、交期与资质。

    Args:
        model: 商品型号，如 "DTZ1352"。
    """
    _, denied = _authorize("query_product", {"model": model})
    if denied:
        return denied
    return _run_tool("query_product", {"model": model}, lambda: _query_product(model))


@mcp.tool()
def search_material(keyword: str) -> str:
    """检索素材中台的规格书、图片与宣传文案。

    Args:
        keyword: 关键词，可匹配标题 / 内容 / 型号，如 "0.2S"。
    """
    _, denied = _authorize("search_material", {"keyword": keyword})
    if denied:
        return denied
    return _run_tool("search_material", {"keyword": keyword}, lambda: _search_material(keyword))


@mcp.tool()
def list_sales_logs() -> str:
    """列出销售对话记录（供销售考核 Agent 质检）。"""
    _, denied = _authorize("list_sales_logs", {})
    if denied:
        return denied
    return _run_tool("list_sales_logs", {}, _list_sales_logs)


@mcp.tool()
def get_sales_log(sid: str) -> str:
    """读取一条销售对话的完整轮次。

    Args:
        sid: 会话 id，如 "s-001"。
    """
    _, denied = _authorize("get_sales_log", {"sid": sid})
    if denied:
        return denied
    return _run_tool("get_sales_log", {"sid": sid}, lambda: _get_sales_log(sid))


@mcp.tool()
def sync_product_spec(model: str, param: str, value: str) -> str:
    """把参数新值同步进商品资料（商品维护 Agent 用）。

    Args:
        model: 商品型号，如 "DTZ1352"。
        param: 参数名，如 "准确度"。
        value: 新值，如 "0.5S级"。
    """
    args = {"model": model, "param": param, "value": value}
    _, denied = _authorize("sync_product_spec", args)
    if denied:
        return denied
    return _run_tool(
        "sync_product_spec",
        args,
        lambda: _sync_product_spec(model, param, value),
    )


@mcp.tool()
def export_sales_logs(format: str = "json", limit: int = 20) -> str:
    """导出销售对话记录（危险操作：需 REVIEWER 及以上 + 二次确认）。

    Args:
        format: 导出格式，json / csv / md。
        limit: 最多导出多少条，1~200。
    """
    args = {"format": format, "limit": limit}
    _, denied = _authorize("export_sales_logs", args)
    if denied:
        return denied
    return _run_tool("export_sales_logs", args, lambda: _export_sales_logs(format, limit))


@mcp.tool()
def list_tools() -> str:
    """列出本 MCP Server 当前提供的全部工具名与协议版本（治理巡检用）。"""
    _, denied = _authorize("list_tools", {})
    if denied:
        return denied
    return json.dumps(
        {
            "server": MCP_SERVER_NAME,
            "protocolVersion": MCP_PROTOCOL_VERSION,
            "tools": ["query_product", "search_material", "list_sales_logs",
                      "get_sales_log", "sync_product_spec", "export_sales_logs",
                      "list_tools"],
        },
        ensure_ascii=False,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="工业品电商平台 MCP Server")
    parser.add_argument(
        "--transport", default="stdio", choices=["stdio", "http", "streamable-http"],
        help="传输方式：stdio（默认）或 streamable-http（独立部署）",
    )
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()

    if args.transport in ("http", "streamable-http"):
        mcp.settings.host = args.host
        mcp.settings.port = args.port
        mcp.settings.streamable_http_path = "/mcp"
        mcp.settings.transport_security = TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=list(MCP_ALLOWED_HOSTS),
            allowed_origins=[],
        )
        _run_http()
    else:
        mcp.run(transport="stdio")


def _run_http() -> None:
    """HTTP 传输：挂载 Bearer 鉴权中间件后启动（未配置 token 时直连）。"""
    if not MCP_AUTH_TOKEN:
        mcp.run(transport="streamable-http")
        return
    builder = getattr(mcp, "streamable_http_app", None)
    if not callable(builder):
        # 旧版本无 app 构建入口，降级为无鉴权启动并提示
        print("[MCP] 当前 mcp 版本不支持自定义鉴权中间件，按无鉴权启动", flush=True)
        mcp.run(transport="streamable-http")
        return

    app = builder()

    @app.middleware("http")
    async def _bearer_auth(request, call_next):
        if request.url.path == "/health":
            return await call_next(request)
        if request.headers.get("authorization") != f"Bearer {MCP_AUTH_TOKEN}":
            from starlette.responses import JSONResponse
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        return await call_next(request)

    import uvicorn
    uvicorn.run(app, host=mcp.settings.host, port=mcp.settings.port)


if __name__ == "__main__":
    main()
