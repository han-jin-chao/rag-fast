"""电表 MCP Server（Model Context Protocol）。

把电表领域「规则类工具」封装成独立进程服务，供任意 MCP Client 跨进程 / 跨团队复用：

  · check_protocol_frame   校验 DL/T 645 / DL/T 698 报文（帧结构、长度域、校验和）
  · parse_protocol_frame   解析报文（地址 / 控制码 / DI / 数据域）
  · build_protocol_frame   按协议组帧（自动算长度域与校验和）
  · calc_meter_error       检定相对误差计算与合格判定

设计要点（可写进方案 / 简历）：
1. 只暴露「无状态、纯规则」工具——不依赖向量索引 / 检索器闭包，因此可被其它系统直接复用；
   检索类工具仍留在 AI 服务本地（避免把 retriever 闭包塞进独立进程）。
2. 工具名与本地 @tool 完全一致，Client 端可无缝替换本地实现，降级时语义不变。
3. 每次调用落审计（JSONL，append-only）并记录耗时，便于追踪、统计与问题定位。
4. 同时支持 stdio（随 ai-service 部署）与 streamable_http（独立部署、多团队共享）。

运行方式：
  python -X utf8 meter_kb/mcp_server.py                              # stdio（Client 拉起）
  python -X utf8 meter_kb/mcp_server.py --transport http --port 8765  # 独立 HTTP 服务
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

# 允许直接 `python meter_kb/mcp_server.py` 运行：把项目根目录加入 import 路径
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from meter_kb import protocol as protocol_rules
from meter_kb.calc import calc_meter_error as _calc_error
from meter_kb.config import MCP_ALLOWED_HOSTS, MCP_AUDIT_LOG, MCP_SERVER_NAME

# 调用审计：append-only JSONL，字段含 trace 时间戳 / 工具名 / 入参 / 耗时 / 成败
_audit_path = Path(MCP_AUDIT_LOG)


def _audit(record: dict) -> None:
    """追加一条调用审计，失败不影响主流程（审计不能拖垮工具调用）。"""
    try:
        _audit_path.parent.mkdir(parents=True, exist_ok=True)
        with _audit_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001 审计写入失败仅忽略
        pass


def _run_tool(name: str, arguments: dict, fn) -> str:
    """统一计时 + 审计 + 异常兜底，保证工具永远给模型返回可读文本。"""
    t0 = time.perf_counter()
    try:
        result = fn()
        _audit(
            {
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "tool": name,
                "ok": True,
                "ms": int((time.perf_counter() - t0) * 1000),
                "arguments": arguments,
            }
        )
        return result
    except Exception as exc:  # noqa: BLE001 规则引擎内部错误转成文本回给模型
        _audit(
            {
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "tool": name,
                "ok": False,
                "ms": int((time.perf_counter() - t0) * 1000),
                "arguments": arguments,
                "error": str(exc),
            }
        )
        return f"【MCP 工具错误】{name}：{exc}"


mcp = FastMCP(
    MCP_SERVER_NAME,
    instructions=(
        "电表领域规则工具服务：DL/T 645 / DL/T 698 报文校验、解析、组帧与电表检定误差计算。"
        "仅提供无状态纯规则能力，供 MCP Client 跨进程调用。"
    ),
)


@mcp.tool()
def check_protocol_frame(frame: str, protocol: str = "DL/T 645") -> str:
    """校验 DL/T 645 或 DL/T 698 报文是否合法（帧结构、长度域、校验和）。

    Args:
        frame: 十六进制报文字符串，可含空格或逗号，如 "68 01 00 00 00 00 00 68 11 04 33 33 34 33 16"。
        protocol: 协议类型，只能是 "DL/T 645" 或 "DL/T 698"。
    """
    return _run_tool(
        "check_protocol_frame",
        {"frame": frame, "protocol": protocol},
        lambda: protocol_rules.check_frame(frame, protocol),
    )


@mcp.tool()
def parse_protocol_frame(frame: str, protocol: str = "DL/T 645") -> str:
    """解析 DL/T 645 / DL/T 698 报文，输出地址、控制码、数据标识与数据域。

    Args:
        frame: 十六进制报文字符串，可含空格或逗号。
        protocol: 协议类型，只能是 "DL/T 645" 或 "DL/T 698"。
    """
    return _run_tool(
        "parse_protocol_frame",
        {"frame": frame, "protocol": protocol},
        lambda: protocol_rules.parse_frame(frame, protocol),
    )


@mcp.tool()
def build_protocol_frame(
    address: str, control: str = "11", data_hex: str = "", protocol: str = "DL/T 645"
) -> str:
    """按协议构造报文，自动计算长度域与校验和（当前支持 DL/T 645）。

    Args:
        address: 通信地址，12 位 BCD / 十六进制，如 "000000000001"。
        control: 控制码，1 字节十六进制，如 "11"（读数据）。
        data_hex: 数据域十六进制，如 DI "00000000"，可含空格或逗号。
        protocol: 协议类型，当前仅支持 "DL/T 645"。
    """
    return _run_tool(
        "build_protocol_frame",
        {"address": address, "control": control, "data_hex": data_hex, "protocol": protocol},
        lambda: protocol_rules.build_frame(address, control, data_hex, protocol),
    )


@mcp.tool()
def calc_meter_error(
    standard_value: float, tested_value: float, accuracy_class: str = "1.0"
) -> str:
    """计算电表检定相对误差并判定是否超差（依据 JJG 596 / GB/T 17215 简化限值）。

    Args:
        standard_value: 标准表折算出的电量 / 示值。
        tested_value: 被检表电量 / 示值。
        accuracy_class: 准确度等级，支持 0.2S / 0.5S / 0.2 / 0.5 / 1.0 / 2.0。
    """
    return _run_tool(
        "calc_meter_error",
        {
            "standard_value": standard_value,
            "tested_value": tested_value,
            "accuracy_class": accuracy_class,
        },
        lambda: _calc_error(standard_value, tested_value, accuracy_class),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="电表 MCP Server")
    parser.add_argument(
        "--transport",
        default="stdio",
        choices=["stdio", "http", "streamable-http"],
        help="传输方式：stdio（默认，Client 拉起子进程）或 streamable-http（独立部署）",
    )
    parser.add_argument("--host", default="0.0.0.0", help="HTTP 监听地址")
    parser.add_argument("--port", type=int, default=8765, help="HTTP 监听端口")
    args = parser.parse_args()

    if args.transport in ("http", "streamable-http"):
        mcp.settings.host = args.host
        mcp.settings.port = args.port
        mcp.settings.streamable_http_path = "/mcp"
        # 显式启用 DNS rebinding 防护并放行白名单 Host。
        # FastMCP 构造时 host 默认 127.0.0.1 会自带 localhost 白名单，此处监听 0.0.0.0 后
        # 容器内 Client 的 Host 为服务名，必须重新配置，否则请求被拒 421。
        mcp.settings.transport_security = TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=list(MCP_ALLOWED_HOSTS),
            allowed_origins=[],  # 服务端到端调用，无浏览器 Origin
        )
        mcp.run(transport="streamable-http")
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
