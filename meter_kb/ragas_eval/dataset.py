"""RAGAS 评测数据集：用例 / 数据集模型、JSON 持久化与 ragas 样本转换。

只依赖标准库；目录配置来自 meter_kb.config，缺失时按 data/eval 兜底。
键名同时兼容 camelCase（前端 / evaluation.py 契约）与 snake_case（asdict 输出）。
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .. import config as _config


def _cfg_path(name: str, default: Path) -> Path:
    """读取配置路径，缺省或空值时回退到 default。"""
    value = getattr(_config, name, None)
    return Path(value) if value else default


_BASE_EVAL_DIR = _cfg_path("EVAL_DIR", Path("data/eval"))
EVAL_DIR = _BASE_EVAL_DIR
EVAL_DATASET_DIR = _cfg_path("EVAL_DATASET_DIR", _BASE_EVAL_DIR / "datasets")


def _now_iso() -> str:
    """UTC ISO8601 时间戳，用于 created_at / updated_at。"""
    return datetime.now(timezone.utc).isoformat()


@dataclass
class EvalCase:
    """单条评测用例：问题 + 期望答案 + 期望命中文件。"""

    id: str
    group: str
    question: str
    expected_answer: str = ""
    expected_docs: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    difficulty: str = "normal"  # easy | normal | hard
    notes: str = ""


@dataclass
class EvalDataset:
    """一个版本的评测数据集，持久化为单个 JSON 文件。"""

    id: str
    name: str
    version: str
    description: str = ""
    created_at: str = ""
    updated_at: str = ""
    cases: list[EvalCase] = field(default_factory=list)


# --------------------------------------------------------------------------- #
# 键名兼容工具
# --------------------------------------------------------------------------- #
def _first(data: dict, *keys, default=None):
    """按优先级取第一个存在且非 None 的键，兼容 camelCase / snake_case。"""
    for k in keys:
        if k in data and data[k] is not None:
            return data[k]
    return default


def _case_from_dict(data: dict) -> EvalCase:
    """从字典构造用例，expectedAnswer / expectedDocs 等 camelCase 键自动兼容。"""
    return EvalCase(
        id=str(_first(data, "id", default="")),
        group=str(_first(data, "group", default="通用")),
        question=str(_first(data, "question", default="")),
        expected_answer=str(_first(data, "expected_answer", "expectedAnswer", default="")),
        expected_docs=list(_first(data, "expected_docs", "expectedDocs", default=[]) or []),
        tags=list(_first(data, "tags", default=[]) or []),
        difficulty=str(_first(data, "difficulty", default="normal")),
        notes=str(_first(data, "notes", default="")),
    )


# --------------------------------------------------------------------------- #
# 读写
# --------------------------------------------------------------------------- #
def load_dataset(path: str | Path) -> EvalDataset:
    """从 JSON 文件载入数据集；缺 id 时用文件名 stem 兜底。"""
    p = Path(path)
    data = json.loads(p.read_text(encoding="utf-8"))
    raw_cases = data.get("cases") or []
    return EvalDataset(
        id=str(data.get("id") or p.stem),
        name=str(data.get("name") or ""),
        version=str(data.get("version") or "1.0"),
        description=str(data.get("description") or ""),
        created_at=str(data.get("created_at") or data.get("createdAt") or ""),
        updated_at=str(data.get("updated_at") or data.get("updatedAt") or ""),
        cases=[_case_from_dict(c) for c in raw_cases if isinstance(c, dict)],
    )


def save_dataset(ds: EvalDataset, path: str | Path | None = None) -> Path:
    """保存数据集到 JSON；path 为空时存 EVAL_DATASET_DIR/{id}.v{version}.json。

    保存会刷新 updated_at（缺 created_at 时一并补上），返回实际写入路径。
    """
    if path is None:
        path = EVAL_DATASET_DIR / f"{ds.id}.v{ds.version}.json"
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)

    ds.updated_at = _now_iso()
    if not ds.created_at:
        ds.created_at = ds.updated_at
    p.write_text(json.dumps(asdict(ds), ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def list_datasets(directory: str | Path | None = None) -> list[dict]:
    """列出目录下的数据集摘要（id/name/version/caseCount/updatedAt/path），按更新时间倒序。"""
    d = Path(directory) if directory else EVAL_DATASET_DIR
    if not d.exists():
        return []

    items: list[dict] = []
    for f in sorted(d.glob("*.json")):
        try:
            ds = load_dataset(f)
        except (OSError, ValueError):
            continue  # 损坏文件跳过，不影响列表
        items.append(
            {
                "id": ds.id,
                "name": ds.name,
                "version": ds.version,
                "caseCount": len(ds.cases),
                "updatedAt": ds.updated_at,
                "path": str(f),
            }
        )
    items.sort(key=lambda x: (x["updatedAt"] or "", x["name"] or ""), reverse=True)
    return items


def load_dataset_by_id(dataset_id: str, version: str | None = None) -> EvalDataset | None:
    """按 id（可指定版本）加载数据集；version 为空时取该 id 下最近更新的一版。"""
    if not EVAL_DATASET_DIR.exists():
        return None

    if version:
        p = EVAL_DATASET_DIR / f"{dataset_id}.v{version}.json"
        return load_dataset(p) if p.exists() else None

    best: EvalDataset | None = None
    for p in sorted(EVAL_DATASET_DIR.glob(f"{dataset_id}.v*.json")):
        try:
            ds = load_dataset(p)
        except (OSError, ValueError):
            continue
        if best is None or (ds.updated_at or "") >= (best.updated_at or ""):
            best = ds
    return best


# --------------------------------------------------------------------------- #
# 构造与转换
# --------------------------------------------------------------------------- #
def dataset_from_cases(
    cases: list[dict],
    name: str,
    dataset_id: str | None = None,
    version: str = "1.0",
) -> EvalDataset:
    """由原始 case 字典构造数据集；id 为空时对「名称 + 用例内容」做 sha1 短哈希。"""
    normalized = [asdict(_case_from_dict(c)) for c in cases if isinstance(c, dict)]
    if not dataset_id:
        raw = json.dumps({"name": name, "cases": normalized}, ensure_ascii=False, sort_keys=True)
        dataset_id = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]

    now = _now_iso()
    return EvalDataset(
        id=dataset_id,
        name=name,
        version=version,
        created_at=now,
        updated_at=now,
        cases=[_case_from_dict(c) for c in cases if isinstance(c, dict)],
    )


def cases_from_dataset(ds: EvalDataset) -> list[dict]:
    """导出为 camelCase 用例列表，字段与 evaluation.py 及前端契约一致。"""
    return [
        {
            "id": c.id,
            "group": c.group,
            "question": c.question,
            "expectedAnswer": c.expected_answer,
            "expectedDocs": list(c.expected_docs),
            "tags": list(c.tags),
            "difficulty": c.difficulty,
            "notes": c.notes,
        }
        for c in ds.cases
    ]


def to_ragas_samples(ds: EvalDataset) -> list[dict]:
    """转成 ragas 0.4 SingleTurnSample 结构的样本（检索/回答字段留空待跑测填充）。"""
    return [
        {
            "user_input": c.question,
            "reference": c.expected_answer,
            "reference_contexts": [],
            "retrieved_contexts": [],
            "response": "",
        }
        for c in ds.cases
    ]


_SLUG_RE = re.compile(r"[^0-9A-Za-z\u4e00-\u9fff]+")


def slugify(name: str) -> str:
    """生成安全文件名 / id：保留中英文数字，其余字符折叠为下划线。"""
    s = _SLUG_RE.sub("_", (name or "").strip()).strip("_")
    return s or "dataset"
