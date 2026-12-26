"""MCP 工具清单：静态解析 mcp_server.py 注册的工具，不启动 Server、不连进程。

回应面经第 12 题「用到了哪些 MCP」。

为什么用 AST 而不是启动 Server：
  · Server 是 stdio 子进程，启动它需要 python + mcp 包，面试机/纯标准库环境不一定具备；
  · 工具清单是「代码事实」，静态解析即可得到，且能同时给出参数签名与实现行号，便于讲实现。
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

_PKG_DIR = Path(__file__).resolve().parent
_SERVER_FILE = _PKG_DIR.parent / "mcp_server.py"
_CLIENT_FILE = _PKG_DIR.parent / "mcp_client.py"
_REQUIREMENTS = _PKG_DIR.parents[1] / "meter-kb-platform" / "ai-service" / "requirements.txt"

try:  # 配置段是纯标准库，可安全导入
    from ..config import MCP_CALL_TIMEOUT, MCP_CONNECT_TIMEOUT, MCP_SERVER_NAME, MCP_TRANSPORT
except Exception:  # noqa: BLE001
    MCP_SERVER_NAME = "meter-kb-tools"
    MCP_TRANSPORT = "stdio"
    MCP_CONNECT_TIMEOUT = 15.0
    MCP_CALL_TIMEOUT = 30.0


def _is_mcp_tool_decorator(dec: ast.expr) -> bool:
    """识别 @mcp.tool() / @mcp.tool / @tool 三种写法。"""
    if isinstance(dec, ast.Call):
        dec = dec.func
    if isinstance(dec, ast.Attribute):
        return dec.attr == "tool"
    if isinstance(dec, ast.Name):
        return dec.id == "tool"
    return False


def _protocol_version() -> str | None:
    """从 requirements.txt 读 mcp==x.y.z，读不到返回 None。"""
    try:
        text = _REQUIREMENTS.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None
    m = re.search(r"^\s*mcp==([0-9][^\s#]*)", text, re.MULTILINE)
    return m.group(1) if m else None


def _client_fallback_tools() -> list[str]:
    """静态解析 mcp_client.py 里 _LOCAL_FALLBACK 的键（MCP 不可用时的本地降级工具）。"""
    try:
        source = _CLIENT_FILE.read_text(encoding="utf-8", errors="ignore")
        tree = ast.parse(source)
    except (OSError, SyntaxError):
        return []
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "_LOCAL_FALLBACK":
                    if isinstance(node.value, ast.Dict):
                        return [
                            k.value
                            for k in node.value.keys
                            if isinstance(k, ast.Constant) and isinstance(k.value, str)
                        ]
    return []


def list_mcp_servers() -> list[dict]:
    """返回 MCP Server 清单：name / transport / tools / auth / 文件位置。"""
    tools: list[dict] = []
    try:
        source = _SERVER_FILE.read_text(encoding="utf-8", errors="ignore")
        tree = ast.parse(source)
        for node in tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if not any(_is_mcp_tool_decorator(d) for d in node.decorator_list):
                continue
            doc = ast.get_docstring(node) or ""
            tools.append(
                {
                    "name": node.name,
                    "params": [a.arg for a in node.args.args],
                    "description": doc.splitlines()[0] if doc else "",
                    "lineno": node.lineno,
                }
            )
    except (OSError, SyntaxError) as exc:
        return [
            {
                "name": MCP_SERVER_NAME,
                "transport": MCP_TRANSPORT,
                "tools": [],
                "auth": "解析失败",
                "error": f"{type(exc).__name__}: {exc}",
            }
        ]

    auth = (
        "stdio：无鉴权（本地子进程信任）"
        if MCP_TRANSPORT == "stdio"
        else "streamable_http：DNS rebinding Host 白名单 + 内网部署（见 config.MCP_ALLOWED_HOSTS）"
    )
    return [
        {
            "name": MCP_SERVER_NAME,
            "transport": MCP_TRANSPORT,
            "tools": tools,
            "auth": auth,
            "timeouts": {"connect_s": MCP_CONNECT_TIMEOUT, "call_s": MCP_CALL_TIMEOUT},
            "protocol": f"mcp=={_protocol_version()}" if _protocol_version() else "mcp（版本未在 requirements 中锁定）",
            "server_file": str(_SERVER_FILE),
            "client_file": str(_CLIENT_FILE),
            "client_fallbacks": _client_fallback_tools(),
        }
    ]


def mcp_report() -> str:
    """输出 Markdown MCP 清单报告。"""
    servers = list_mcp_servers()
    lines = ["## MCP 工具清单", ""]
    for s in servers:
        lines.append(f"### {s['name']}")
        lines.append("")
        lines.append(f"- 传输：`{s['transport']}`　协议：{s.get('protocol', '-')}")
        lines.append(f"- 鉴权：{s.get('auth', '-')}")
        lines.append(f"- Server 实现：`{s.get('server_file', '-')}`")
        if s.get("error"):
            lines.append(f"- 解析错误：{s['error']}")
        lines.append("")
        tools = s.get("tools") or []
        if tools:
            lines.append("| 工具 | 参数 | 说明 | 实现行 |")
            lines.append("| --- | --- | --- | --- |")
            for t in tools:
                params = ", ".join(t["params"]) or "无"
                lines.append(f"| `{t['name']}` | {params} | {t['description']} | L{t['lineno']} |")
        else:
            lines.append("（未解析到工具）")
        fallbacks = s.get("client_fallbacks") or []
        if fallbacks:
            lines.append("")
            lines.append(f"- Client 本地降级工具（断连时同语义兜底）：{', '.join(f'`{n}`' for n in fallbacks)}")
        lines.append("")
    lines.append(
        "说明：MCP 只承载「无状态纯规则」能力（报文校验/解析/组帧、检定误差计算）；"
        "检索类工具仍留在 AI 服务本地，避免把 retriever 闭包塞进独立进程。"
    )
    return "\n".join(lines)


if __name__ == "__main__":  # pragma: no cover - 手动演示
    print(mcp_report())
