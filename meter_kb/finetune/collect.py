"""数据来源采集：人工标注 golden、线上 MCP 审计、trace 库。

三类来源统一成同一种样本结构：
    {source, id, group, question, tools, args, difficulty, synthetic}

``args`` 由 ``extract_args`` 从问题文本里规则抽取（与增强数据共用同一套抽取器），
保证「问题 ↔ 参数」一致，也便于后续评测参数抽取。
"""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

from .quality import normalize_question
from .schema import load_tool_specs

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_GOLDEN = PROJECT_ROOT / "data" / "eval" / "datasets" / "agent_golden_v1.v1.0.json"
DEFAULT_AUDIT = PROJECT_ROOT / "data" / "mcp_audit.jsonl"
DEFAULT_TRACE_DB = PROJECT_ROOT / "data" / "trace.db"

# 十六进制报文：至少 5 个字节，字节间用空格 / 逗号分隔
_HEX_FRAME_RE = re.compile(r"(?:[0-9A-Fa-f]{2}[\s,，]+){4,}[0-9A-Fa-f]{2}")
# 12 位通信地址（BCD / 十六进制）
_ADDRESS_RE = re.compile(r"(?<![0-9A-Fa-f])([0-9A-Fa-f]{12})(?![0-9A-Fa-f])")
_CONTROL_RE = re.compile(r"控制码[为是：:\s]*0?[xX]?([0-9A-Fa-f]{1,2})(?![0-9A-Fa-f])")
_DATA_HEX_RE = re.compile(
    r"(?:数据标识|数据域|DI)[为是：:\s]*([0-9A-Fa-f]{4,16})(?![0-9A-Fa-f])"
)
_ACCURACY_RE = re.compile(r"(\d(?:\.\d+)?S?)\s*级")
_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
_SKILL_ID_RE = re.compile(r"\b([a-z][a-z0-9]*(?:_[a-z0-9]+)+)\b")

_FAULT_HINTS = (
    "黑屏",
    "花屏",
    "抄表失败",
    "通信失败",
    "通信中断",
    "报警",
    "死机",
    "掉电",
    "漏电",
    "跳闸",
    "时钟偏差",
    "电池欠压",
    "继电器不动作",
    "脉冲不计量",
)


def _extract_protocol(question: str) -> str:
    """从问题里判断协议，默认 DL/T 645。"""
    return "DL/T 698" if "698" in question else "DL/T 645"


def _extract_calc_args(question: str) -> dict:
    """抽取误差计算参数：先剔除准确度等级，再按出现顺序取前两个数值。"""
    accuracy_class = "1.0"
    cleaned = question
    match = _ACCURACY_RE.search(question)
    if match:
        accuracy_class = match.group(1)
        cleaned = question[: match.start()] + " " + question[match.end() :]
    numbers = [float(item) for item in _NUMBER_RE.findall(cleaned)]
    standard_value = numbers[0] if numbers else 0.0
    tested_value = numbers[1] if len(numbers) > 1 else 0.0
    return {
        "standard_value": standard_value,
        "tested_value": tested_value,
        "accuracy_class": accuracy_class,
    }


def extract_args(tool: str, question: str) -> dict:
    """按工具从问题文本里规则抽取参数（参数抽取器，baseline / tuned 共用）。"""
    text = (question or "").strip()
    if tool in ("search_meter_kb", "list_related_files"):
        return {"question": text}
    if tool == "search_fault_cases":
        match = re.search(r"Err[-\s]?\d{1,3}", text, re.IGNORECASE)
        if match:
            return {"keyword": match.group(0).replace(" ", "")}
        for hint in _FAULT_HINTS:
            if hint in text:
                return {"keyword": hint}
        return {"keyword": text[:50]}
    if tool == "compare_documents":
        return {"topic": text[:200]}
    if tool == "recommend_meter_model":
        return {"requirements": text[:300]}
    if tool in ("check_protocol_frame", "parse_protocol_frame"):
        frame_match = _HEX_FRAME_RE.search(text)
        return {
            "frame": frame_match.group(0).strip() if frame_match else "",
            "protocol": _extract_protocol(text),
        }
    if tool == "build_protocol_frame":
        address_match = _ADDRESS_RE.search(text)
        control_match = _CONTROL_RE.search(text)
        data_match = _DATA_HEX_RE.search(text)
        return {
            "address": address_match.group(1) if address_match else "",
            "control": control_match.group(1) if control_match else "11",
            "data_hex": data_match.group(1) if data_match else "",
            "protocol": _extract_protocol(text),
        }
    if tool == "calc_meter_error":
        return _extract_calc_args(text)
    if tool == "web_search":
        return {"query": text}
    if tool == "load_skill":
        skill_match = _SKILL_ID_RE.search(text)
        return {"skill_id": skill_match.group(1) if skill_match else "bid_review"}
    return {}


def collect_golden(path: str | Path | None = None) -> list[dict]:
    """采集人工标注的 Agent 评测用例（16 条）。"""
    target = Path(path) if path else DEFAULT_GOLDEN
    if not target.exists():
        return []
    payload = json.loads(target.read_text(encoding="utf-8"))
    cases = payload.get("cases") or payload.get("data") or []
    samples: list[dict] = []
    for case in cases:
        tools = [name for name in (case.get("expectedTools") or case.get("tools") or []) if name]
        question = case.get("question") or ""
        samples.append(
            {
                "source": "golden",
                "id": case.get("id", ""),
                "group": case.get("group", ""),
                "question": question,
                "tools": tools,
                "args": extract_args(tools[0], question) if tools else {},
                "difficulty": case.get("difficulty", "normal"),
                "synthetic": False,
                "expectedAnswer": case.get("expectedAnswer", ""),
            }
        )
    return samples


def _audit_record_to_sample(record: dict) -> dict | None:
    """把一条审计记录转成样本；不是工具调用则返回 None。"""
    name = (
        record.get("tool")
        or record.get("name")
        or record.get("tool_name")
        or record.get("toolName")
    )
    if not isinstance(name, str) or not name:
        return None
    args = (
        record.get("args")
        or record.get("arguments")
        or record.get("params")
        or record.get("input")
        or {}
    )
    if not isinstance(args, dict):
        args = {}
    question = record.get("question") or record.get("query") or ""
    if not isinstance(question, str):
        question = ""
    if not question:
        for key in ("query", "question", "keyword", "topic", "requirements", "frame", "skill_id"):
            value = args.get(key)
            if isinstance(value, str) and value.strip():
                question = value
                break
    return {
        "source": "mcp_audit",
        "id": record.get("id") or record.get("call_id") or f"audit_{name}",
        "group": "线上调用",
        "question": question,
        "tools": [name],
        "args": args,
        "difficulty": "online",
        "synthetic": False,
        "ts": record.get("ts") or record.get("timestamp") or "",
    }


def audit_stats(path: str | Path | None = None) -> dict:
    """统计审计文件：总行数、可用工具调用数、跳过数（握手 / 非 JSON）。"""
    target = Path(path) if path else DEFAULT_AUDIT
    if not target.exists():
        return {"lines": 0, "calls": 0, "skipped": 0, "exists": False}
    lines = 0
    calls = 0
    skipped = 0
    for raw in target.read_text(encoding="utf-8").splitlines():
        raw = raw.strip()
        if not raw:
            continue
        lines += 1
        try:
            record = json.loads(raw)
        except json.JSONDecodeError:
            skipped += 1
            continue
        if _audit_record_to_sample(record) is None:
            skipped += 1
        else:
            calls += 1
    return {"lines": lines, "calls": calls, "skipped": skipped, "exists": True}


def collect_mcp_audit(path: str | Path | None = None) -> list[dict]:
    """采集线上 MCP 工具调用审计；无文件 / 空文件 / 无调用事件时返回 []。"""
    target = Path(path) if path else DEFAULT_AUDIT
    if not target.exists():
        return []
    samples: list[dict] = []
    for raw in target.read_text(encoding="utf-8").splitlines():
        raw = raw.strip()
        if not raw:
            continue
        try:
            record = json.loads(raw)
        except json.JSONDecodeError:
            continue
        sample = _audit_record_to_sample(record)
        if sample is not None:
            samples.append(sample)
    return samples


def trace_stats(db_path: str | Path | None = None) -> dict:
    """统计 trace 库行数与含工具调用的行数。"""
    target = Path(db_path) if db_path else DEFAULT_TRACE_DB
    if not target.exists():
        return {"rows": 0, "withCalls": 0, "exists": False}
    connection = sqlite3.connect(f"file:{target}?mode=ro", uri=True)
    try:
        rows = connection.execute("SELECT id, question, spans_json FROM traces").fetchall()
    finally:
        connection.close()
    with_calls = 0
    for _, _, spans_json in rows:
        if _parse_spans(spans_json):
            with_calls += 1
    return {"rows": len(rows), "withCalls": with_calls, "exists": True}


def _parse_spans(spans_json: str | list) -> list[tuple[str, dict]]:
    """解析 spans_json，返回 [(工具名, 参数)]。"""
    if isinstance(spans_json, str):
        try:
            spans = json.loads(spans_json or "[]")
        except json.JSONDecodeError:
            return []
    else:
        spans = spans_json
    if not isinstance(spans, list):
        return []
    calls: list[tuple[str, dict]] = []
    for span in spans:
        if not isinstance(span, dict):
            continue
        name = span.get("tool") or span.get("name") or span.get("tool_name")
        if not name:
            data = span.get("data")
            if isinstance(data, dict):
                name = data.get("tool") or data.get("name")
        if not isinstance(name, str) or not name:
            continue
        args = span.get("args") or span.get("input") or span.get("arguments") or {}
        calls.append((name, args if isinstance(args, dict) else {}))
    return calls


def collect_traces(db_path: str | Path | None = None) -> list[dict]:
    """读取 trace 库，解析 spans_json 里的工具调用；无数据返回 []。"""
    target = Path(db_path) if db_path else DEFAULT_TRACE_DB
    if not target.exists():
        return []
    connection = sqlite3.connect(f"file:{target}?mode=ro", uri=True)
    try:
        rows = connection.execute(
            "SELECT id, question, spans_json FROM traces ORDER BY id"
        ).fetchall()
    finally:
        connection.close()

    samples: list[dict] = []
    for trace_id, question, spans_json in rows:
        calls = _parse_spans(spans_json)
        if not calls:
            continue
        samples.append(
            {
                "source": "traces",
                "id": f"trace-{trace_id}",
                "group": "线上轨迹",
                "question": question or "",
                "tools": [name for name, _ in calls],
                "args": calls[0][1],
                "difficulty": "online",
                "synthetic": False,
            }
        )
    return samples


def _dedup_key(sample: dict) -> tuple[str, tuple[str, ...]]:
    """合并去重键：同 question + 同 tools 视为重复。"""
    normalized = normalize_question(sample.get("question", ""))
    if not normalized:
        normalized = "args:" + json.dumps(
            sample.get("args") or {}, ensure_ascii=False, sort_keys=True
        )
    return normalized, tuple(sample.get("tools") or [])


def collect_all(
    golden_path: str | Path | None = None,
    audit_path: str | Path | None = None,
    trace_db: str | Path | None = None,
) -> tuple[list[dict], dict]:
    """合并三类来源并按（问题 + 工具）去重，golden 优先保留。

    返回 (样本列表, 来源统计)。
    """
    golden = collect_golden(golden_path)
    audit = collect_mcp_audit(audit_path)
    traces = collect_traces(trace_db)

    merged: list[dict] = []
    seen: set[tuple[str, tuple[str, ...]]] = set()
    dropped = 0
    for sample in golden + audit + traces:
        key = _dedup_key(sample)
        if key in seen:
            dropped += 1
            continue
        seen.add(key)
        merged.append(sample)

    stats = {
        "golden": len(golden),
        "mcp_audit": len(audit),
        "traces": len(traces),
        "total": len(merged),
        "dropped": dropped,
        "audit": audit_stats(audit_path),
        "trace": trace_stats(trace_db),
    }
    return merged, stats


def tool_names() -> list[str]:
    """当前白名单工具名（按名称排序）。"""
    return [spec.name for spec in load_tool_specs()]
