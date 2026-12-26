"""评测数据集加载：支持 JSON（cases 列表 / 顶层数组）与 JSONL，校验 expected_docs 存在性。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .types import EvalCase


def _load_json(path: Path) -> list[Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("cases", "data", "items"):
            value = data.get(key)
            if isinstance(value, list):
                return value
        raise ValueError(f"数据集格式非法（缺少 cases 列表）：{path}")
    raise ValueError(f"数据集格式非法（期望对象或数组）：{path}")


def _load_jsonl(path: Path) -> list[Any]:
    items: list[Any] = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        text = line.strip()
        if not text:
            continue
        try:
            items.append(json.loads(text))
        except ValueError as exc:
            raise ValueError(f"JSONL 第 {lineno} 行解析失败：{exc}") from exc
    return items


def _to_case(raw: Any, index: int) -> EvalCase:
    if not isinstance(raw, dict):
        raise ValueError(f"第 {index + 1} 条用例必须是对象，实际 {type(raw).__name__}")
    case_id = str(raw.get("id") or raw.get("case_id") or f"case-{index + 1}")
    docs = raw.get("expected_docs", raw.get("expectedDocs"))
    if not isinstance(docs, list) or not [d for d in docs if str(d).strip()]:
        raise ValueError(f"用例 {case_id} 缺少 expected_docs（必须是非空列表）")
    question = str(raw.get("question") or raw.get("query") or "").strip()
    if not question:
        raise ValueError(f"用例 {case_id} 缺少 question")
    return EvalCase(
        id=case_id,
        question=question,
        expected_docs=[str(d).strip() for d in docs if str(d).strip()],
        expected_answer=str(
            raw.get("expected_answer") or raw.get("expectedAnswer") or raw.get("answer") or ""
        ),
        group=str(raw.get("group") or raw.get("category") or "default"),
    )


def load_dataset(path: str | Path) -> list[EvalCase]:
    """加载数据集文件；JSON / JSONL 自动识别，expected_docs 缺失即抛 ValueError。"""
    file_path = Path(path)
    if not file_path.is_file():
        raise FileNotFoundError(f"数据集文件不存在：{file_path}")
    suffix = file_path.suffix.lower()
    if suffix in (".jsonl", ".ndjson"):
        raw_items = _load_jsonl(file_path)
    elif suffix == ".json":
        raw_items = _load_json(file_path)
    else:
        raise ValueError(f"不支持的数据集格式：{suffix or '(无扩展名)'}（支持 .json / .jsonl）")
    if not raw_items:
        raise ValueError(f"数据集为空：{file_path}")
    return [_to_case(item, i) for i, item in enumerate(raw_items)]
