"""DL/T 645 / DL/T 698 报文规则引擎：校验 / 解析 / 组帧（不依赖模型，规则可复现）。

帧结构（DL/T 645-2007）：
    68 | A0 A1 A2 A3 A4 A5 | 68 | C | L | DATA(L 字节) | CS | 16
    - 地址 A0..A5：6 字节 BCD 码，低字节在前
    - L：数据域字节数，帧长 = L + 12
    - CS：从第一个 68 到 CS 前一字节的模 256 算术和

帧结构（DL/T 698.45，简化结构校验）：
    68 | L(2 字节小端) | C | ... | CS | 16
    - L：长度域，帧长 = L + 4
    - CS：模 256 算术和
"""

from __future__ import annotations

import re

# 控制码解读（645-2007）
_DIR = {0: "主站→终端", 1: "终端→主站"}
_FC_645 = {
    0x08: "广播校时",
    0x11: "读数据",
    0x12: "读后续数据",
    0x13: "读通信地址",
    0x14: "写数据",
    0x15: "写通信地址",
    0x16: "冻结",
    0x17: "更改通信速率",
    0x18: "修改密码",
    0x19: "最大需量清零",
    0x1A: "电表清零",
    0x1B: "事件清零",
}


def _parse_hex(frame: str) -> list[int] | None:
    """把用户粘贴的报文清洗成字节数组（容忍空格、逗号、0x、换行）。"""
    if not frame:
        return None
    text = frame.strip().lower()
    text = text.replace("0x", "").replace(",", " ").replace("，", " ")
    text = re.sub(r"[\s\-_:;|]+", "", text)
    if not text or len(text) % 2 != 0:
        return None
    try:
        return [int(text[i : i + 2], 16) for i in range(0, len(text), 2)]
    except ValueError:
        return None


def _decode_control_645(c: int) -> str:
    """控制码逐位解读：D7 方向、D6 PRM、D5 后续帧、D4~D0 功能码。"""
    bits = []
    bits.append(_DIR.get((c >> 7) & 1, f"DIR={(c >> 7) & 1}"))
    bits.append("PRM=1 启动站" if (c >> 6) & 1 else "PRM=0 从动站")
    if (c >> 5) & 1:
        bits.append("后续帧")
    fc = c & 0x1F
    name = _FC_645.get(fc, "")
    bits.append(f"功能码 0x{fc:02X}" + (f"（{name}）" if name else ""))
    return "，".join(bits)


def _format_address_645(addr_bytes: list[int]) -> str:
    """byte1..6 为低字节在前的 BCD 地址，还原成 12 位电表地址字符串。"""
    return "".join(f"{b:02X}" for b in reversed(addr_bytes))


def check_645(frame: str) -> dict:
    """校验 DL/T 645-2007 报文，返回结构化结论。"""
    data = _parse_hex(frame)
    if data is None:
        return {
            "ok": False,
            "reason": "无法解析为十六进制报文（需偶数位 hex，可含空格/逗号）",
        }
    if len(data) < 12:
        return {
            "ok": False,
            "reason": f"帧长 {len(data)} 字节，短于 645 最小帧长 12",
        }
    if data[0] != 0x68:
        return {
            "ok": False,
            "reason": f"第 1 字节应为 0x68，实际 0x{data[0]:02X}",
        }
    if data[7] != 0x68:
        return {
            "ok": False,
            "reason": f"第 8 字节应为 0x68，实际 0x{data[7]:02X}",
        }
    if data[-1] != 0x16:
        return {
            "ok": False,
            "reason": f"结束符应为 0x16，实际 0x{data[-1]:02X}",
        }

    length = data[9]
    expected = length + 12
    if len(data) != expected:
        return {
            "ok": False,
            "reason": f"长度域 L={length}，期望帧长 {expected}，实际 {len(data)}",
        }

    cs_calc = sum(data[:-2]) & 0xFF
    cs_real = data[-2]
    if cs_calc != cs_real:
        return {
            "ok": False,
            "reason": f"校验和错误：计算值 0x{cs_calc:02X}，报文值 0x{cs_real:02X}",
        }

    return {
        "ok": True,
        "protocol": "DL/T 645-2007",
        "length": len(data),
        "address": _format_address_645(data[1:7]),
        "control": f"0x{data[8]:02X}（{_decode_control_645(data[8])}）",
        "data_len": length,
        "data": " ".join(f"{b:02X}" for b in data[10 : 10 + length]),
        "checksum": f"0x{cs_real:02X} 校验通过",
    }


def check_698(frame: str) -> dict:
    """校验 DL/T 698.45 报文（长度域 2 字节小端，简化校验）。"""
    data = _parse_hex(frame)
    if data is None:
        return {
            "ok": False,
            "reason": "无法解析为十六进制报文（需偶数位 hex，可含空格/逗号）",
        }
    if len(data) < 6:
        return {
            "ok": False,
            "reason": f"帧长 {len(data)} 字节，短于 698 最小帧长 6",
        }
    if data[0] != 0x68:
        return {
            "ok": False,
            "reason": f"首字节应为 0x68，实际 0x{data[0]:02X}",
        }
    if data[-1] != 0x16:
        return {
            "ok": False,
            "reason": f"结束符应为 0x16，实际 0x{data[-1]:02X}",
        }

    length = data[1] | (data[2] << 8)
    expected = length + 4
    if len(data) != expected:
        return {
            "ok": False,
            "reason": f"长度域 L={length}，期望帧长 {expected}，实际 {len(data)}",
        }

    cs_calc = sum(data[1:-2]) & 0xFF
    cs_real = data[-2]
    if cs_calc != cs_real:
        return {
            "ok": False,
            "reason": f"校验和错误：计算值 0x{cs_calc:02X}，报文值 0x{cs_real:02X}",
        }

    return {
        "ok": True,
        "protocol": "DL/T 698.45",
        "length": len(data),
        "control": f"0x{data[3]:02X}",
        "data_len": length,
        "data": " ".join(f"{b:02X}" for b in data[4:-2]),
        "checksum": f"0x{cs_real:02X} 校验通过",
    }


def parse_645(frame: str) -> dict:
    """解析 DL/T 645 报文（先校验，再给出地址/控制码/数据域说明）。"""
    result = check_645(frame)
    if not result["ok"]:
        return result
    data = _parse_hex(frame)
    assert data is not None
    length = data[9]
    payload = data[10 : 10 + length]
    c = data[8]
    parsed = {
        "ok": True,
        "protocol": "DL/T 645-2007",
        "frame_len": len(data),
        "address": _format_address_645(data[1:7]),
        "control": f"0x{c:02X}（{_decode_control_645(c)}）",
        "data_len": length,
        "data_hex": " ".join(f"{b:02X}" for b in payload) or "（无）",
        "checksum": result["checksum"],
    }
    if len(payload) >= 4:
        di_raw = payload[:4]
        parsed["di_raw"] = " ".join(f"{b:02X}" for b in di_raw)
        parsed["di_reversed"] = " ".join(f"{b:02X}" for b in reversed(di_raw))
        if len(payload) > 4:
            parsed["data_content"] = " ".join(f"{b:02X}" for b in payload[4:])
    return parsed


def parse_698(frame: str) -> dict:
    result = check_698(frame)
    if not result["ok"]:
        return result
    data = _parse_hex(frame)
    assert data is not None
    return result


def parse_frame(frame: str, protocol: str = "DL/T 645") -> str:
    """按协议解析报文，输出中文结构化结果。"""
    key = (protocol or "").strip().upper().replace(" ", "")
    if "698" in key:
        result = parse_698(frame)
    elif "645" in key or not key:
        result = parse_645(frame)
    else:
        return f"暂不支持的协议 {protocol}，当前支持 DL/T 645 与 DL/T 698"
    if not result["ok"]:
        return f"【报文解析失败】{result['reason']}\n原始报文: {frame}"
    lines = [f"【{result['protocol']} 报文解析】"]
    labels = {
        "frame_len": "帧长（字节）",
        "address": "通信地址",
        "control": "控制码",
        "data_len": "长度域 L",
        "data_hex": "数据域（原始）",
        "di_raw": "数据标识 DI（报文顺序）",
        "di_reversed": "数据标识 DI（倒序显示）",
        "data_content": "数据内容（原始 hex）",
        "data": "数据域（原始）",
        "checksum": "校验和",
    }
    for key_name, label in labels.items():
        if key_name in result:
            lines.append(f"- {label}: {result[key_name]}")
    if "di_raw" in result:
        lines.append(
            "- 说明：DI 具体含义请对照 DL/T 645 数据标识表；解析仅还原帧结构，未臆测标识含义。"
        )
    return "\n".join(lines)


def build_645_frame(address: str, control: str = "11", data_hex: str = "") -> str:
    """构造 DL/T 645 帧（地址 12 位 BCD，控制码 1 字节 hex，数据域 hex 可空）。"""
    addr = re.sub(r"[\s\-_:;|]", "", str(address or ""))
    if not re.fullmatch(r"[0-9A-Fa-f]{12}", addr):
        raise ValueError("通信地址必须是 12 位十六进制/BCD 字符（如 000000000001）")
    addr_bytes = [int(addr[i : i + 2], 16) for i in range(0, 12, 2)][::-1]
    ctrl_hex = re.sub(r"^0[xX]", "", str(control or "11").strip())
    if not re.fullmatch(r"[0-9A-Fa-f]{1,2}", ctrl_hex):
        raise ValueError("控制码必须是 1 字节十六进制（如 11 表示读数据）")
    c = int(ctrl_hex, 16)
    payload = _parse_hex(data_hex) if data_hex and data_hex.strip() else []
    if payload is None:
        raise ValueError("数据域必须是偶数位十六进制字符串（可为空）")
    if len(payload) > 255:
        raise ValueError(f"数据域 {len(payload)} 字节超过长度域上限 255")
    body = [0x68] + addr_bytes + [0x68, c, len(payload)] + payload
    cs = sum(body) & 0xFF
    frame_bytes = body + [cs, 0x16]
    return " ".join(f"{b:02X}" for b in frame_bytes)


def build_frame(
    address: str, control: str = "11", data_hex: str = "", protocol: str = "DL/T 645"
) -> str:
    """按协议构造报文并返回中文说明；当前支持 DL/T 645。"""
    key = (protocol or "").strip().upper().replace(" ", "")
    if "698" in key:
        return "暂不支持构造 DL/T 698 报文；当前支持 DL/T 645 组帧（control 默认 11 读数据，data_hex 填 4 字节 DI）。"
    try:
        frame = build_645_frame(address, control, data_hex)
    except ValueError as exc:
        return f"【报文构造失败】{exc}"
    ctrl_hex = re.sub(r"^0[xX]", "", str(control or "11").strip())
    ctrl_disp = f"0x{int(ctrl_hex, 16):02X}"
    payload_len = len(_parse_hex(data_hex) or [])
    return (
        "【DL/T 645 报文构造成功】\n"
        f"- 帧内容: {frame}\n"
        f"- 地址: {address}（低字节在前发送）\n"
        f"- 控制码: {ctrl_disp}\n"
        f"- 数据域长度 L: {payload_len}"
    )


def check_frame(frame: str, protocol: str = "DL/T 645") -> str:
    """按协议类型分发校验，输出中文结论（供 Agent 直接引用）。"""
    key = (protocol or "").strip().upper().replace(" ", "")
    if "698" in key:
        result = check_698(frame)
    elif "645" in key or not key:
        result = check_645(frame)
    else:
        return f"暂不支持的协议 {protocol}，当前支持 DL/T 645 与 DL/T 698"
    if result["ok"]:
        lines = [f"【{result['protocol']} 报文校验通过】"]
        for k, v in result.items():
            if k in ("ok", "protocol"):
                continue
            lines.append(f"- {k}: {v}")
        return "\n".join(lines)
    return f"【报文校验未通过】{result['reason']}\n原始报文: {frame}"
