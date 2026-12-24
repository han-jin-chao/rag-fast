"""评测数据集加载。

兼容两种 JSON 形态：
  1. {"datasetId": "...", "version": "1.0", "cases": [ {...}, ... ]}
  2. 顶层直接是 list： [ {...}, ... ]

每条用例字段：id / group / question / expectedAnswer / expectedDocs。
字段缺失时容错降级（answer 兜底 expectedAnswer，docs 兜底 expectedDocs）。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from ..config import EVAL_DATASETS_DIR


@dataclass
class EvalCase:
    id: str
    group: str
    question: str
    expectedAnswer: str
    expectedDocs: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "group": self.group,
            "question": self.question,
            "expectedAnswer": self.expectedAnswer,
            "expectedDocs": list(self.expectedDocs),
        }


@dataclass
class EvalDataset:
    datasetId: str
    version: str
    cases: list[EvalCase]

    def to_dict(self) -> dict:
        return {
            "datasetId": self.datasetId,
            "version": self.version,
            "caseCount": len(self.cases),
            "groups": sorted({c.group for c in self.cases}),
        }


def _normalize_case(raw: dict, idx: int) -> EvalCase:
    return EvalCase(
        id=str(raw.get("id") or f"case-{idx:03d}"),
        group=str(raw.get("group") or raw.get("category") or "default"),
        question=str(raw.get("question") or raw.get("query") or ""),
        expectedAnswer=str(raw.get("expectedAnswer") or raw.get("answer") or raw.get("reference") or ""),
        expectedDocs=list(raw.get("expectedDocs") or raw.get("docs") or []),
    )


def parse_dataset(data, fallback_id: str = "dataset") -> EvalDataset:
    """把已解析的 JSON 对象转成 EvalDataset（兼容 dict / list 两种形态）。"""
    if isinstance(data, list):
        return EvalDataset(datasetId=fallback_id, version="0", cases=[_normalize_case(c, i) for i, c in enumerate(data)])
    if not isinstance(data, dict):
        raise ValueError(f"数据集格式不合法：期望 dict 或 list，实际 {type(data).__name__}")
    raw_cases = data.get("cases") or data.get("data") or data.get("items") or []
    dataset_id = str(data.get("datasetId") or data.get("id") or fallback_id)
    version = str(data.get("version") or data.get("datasetVersion") or "0")
    return EvalDataset(
        datasetId=dataset_id,
        version=version,
        cases=[_normalize_case(c, i) for i, c in enumerate(raw_cases)],
    )


def load_dataset_file(path: str | Path) -> EvalDataset:
    """从文件路径加载数据集。"""
    p = Path(path)
    data = json.loads(p.read_text(encoding="utf-8"))
    return parse_dataset(data, fallback_id=p.stem.split(".")[0])


def _resolve_dir(datasets_dir: str | Path | None = None) -> Path:
    base = Path(datasets_dir) if datasets_dir else Path(EVAL_DATASETS_DIR)
    if not base.is_absolute():
        # 相对路径以项目根（包目录的上一级）为基准
        base = Path(__file__).resolve().parent.parent.parent / base
    return base


def list_datasets(datasets_dir: str | Path | None = None) -> list[dict]:
    """列出数据集目录下的全部数据集（含 id / version / 用例数 / 分组）。"""
    base = _resolve_dir(datasets_dir)
    if not base.exists():
        return []
    out: list[dict] = []
    for fp in sorted(base.glob("*.json")):
        try:
            ds = load_dataset_file(fp)
            out.append({
                "datasetId": ds.datasetId,
                "version": ds.version,
                "file": fp.name,
                "caseCount": len(ds.cases),
                "groups": sorted({c.group for c in ds.cases}),
            })
        except Exception as exc:  # noqa: BLE001 单个文件坏掉不影响其它
            out.append({"file": fp.name, "error": str(exc)})
    return out


def load_dataset(dataset_id: str, datasets_dir: str | Path | None = None) -> EvalDataset:
    """按 datasetId 加载数据集：优先精确匹配文件名，其次前缀匹配。

    例如 dataset_id="ecom_golden_v1" 可命中 ecom_golden_v1.v1.0.json。
    """
    base = _resolve_dir(datasets_dir)
    if not base.exists():
        raise FileNotFoundError(f"数据集目录不存在：{base}")

    # 1) 精确：<id>.json
    exact = base / f"{dataset_id}.json"
    if exact.exists():
        return load_dataset_file(exact)

    # 2) 前缀：<id>.*.json（如 ecom_golden_v1.v1.0.json）
    candidates = sorted(base.glob(f"{dataset_id}*.json"))
    if not candidates:
        # 3) 兜底：JSON 内 datasetId 字段匹配
        for fp in sorted(base.glob("*.json")):
            try:
                ds = load_dataset_file(fp)
            except Exception:  # noqa: BLE001
                continue
            if ds.datasetId == dataset_id:
                return ds
        raise FileNotFoundError(f"未找到数据集：{dataset_id}（目录 {base}）")

    return load_dataset_file(candidates[0])


__all__ = [
    "EvalCase",
    "EvalDataset",
    "parse_dataset",
    "load_dataset_file",
    "load_dataset",
    "list_datasets",
]