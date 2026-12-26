"""内置评测数据集 loader：把仓库中的 JSON 评测集转成 HarnessSample 列表。

当前内置：
  · meter_golden_v1 —— data/eval/datasets/meter_golden_v1.v1.0.json
    兼容 camelCase（expectedAnswer / expectedDocs）与 snake_case 字段。

路径解析兼容仓库根、cwd、容器 /app 与 /app/ai-service 多候选布局。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .registry import registry
from .types import HarnessSample

_REPO_ROOT = Path(__file__).resolve().parents[2]

METER_GOLDEN_V1_FILE = "meter_golden_v1.v1.0.json"


def _candidate_dirs() -> list[Path]:
    """数据集目录候选：env / config / cwd / 仓库根 / 容器布局。"""
    dirs: list[Path] = []
    env_dir = os.environ.get("EVAL_DATASET_DIR")
    if env_dir:
        dirs.append(Path(env_dir))
    try:
        from .. import config as _config

        configured = getattr(_config, "EVAL_DATASET_DIR", None)
        if configured:
            dirs.append(Path(configured))
    except Exception:  # noqa: BLE001,S110 config 不可用时仅用静态候选
        pass
    dirs.extend(
        [
            Path("data/eval/datasets"),
            _REPO_ROOT / "data/eval/datasets",
            Path("/app/data/eval/datasets"),
            Path("/app/ai-service/data/eval/datasets"),
        ]
    )
    return dirs


def resolve_dataset_path(filename: str = METER_GOLDEN_V1_FILE) -> Path:
    """在多个候选目录中定位数据集文件；找不到抛 FileNotFoundError。"""
    fname = Path(filename)
    if fname.is_absolute() and fname.exists():
        return fname
    tried: list[str] = []
    for d in _candidate_dirs():
        p = d / filename
        tried.append(str(p))
        if p.exists() and p.is_file():
            return p
    raise FileNotFoundError(
        f"未找到评测数据集文件 {filename}；已尝试：{', '.join(tried)}"
    )


def _first(data: dict, *keys: str, default: Any = None) -> Any:
    for k in keys:
        if k in data and data[k] is not None:
            return data[k]
    return default


def _case_to_sample(case: dict, index: int, default_k: int | None = None) -> HarnessSample:
    """单条用例 dict -> HarnessSample，兼容 camelCase / snake_case。"""
    metadata: dict[str, Any] = {}
    notes = _first(case, "notes", "note", default="")
    if notes:
        metadata["notes"] = notes
    extra_meta = _first(case, "metadata", default=None)
    if isinstance(extra_meta, dict):
        metadata.update(extra_meta)
    audit = case.get("labelAudit")
    if isinstance(audit, dict):
        # 标注审计结果（scripts/fix_eval_labels.py 写入）：指标层据此剔除不可判定样本
        metadata["labelAudit"] = audit
    if default_k is not None:
        metadata.setdefault("k", int(default_k))
    return HarnessSample(
        id=str(_first(case, "id", default=f"case-{index + 1}")),
        question=str(_first(case, "question", default="") or ""),
        expected_answer=str(
            _first(case, "expected_answer", "expectedAnswer", default="") or ""
        ),
        expected_docs=list(
            _first(case, "expected_docs", "expectedDocs", default=[]) or []
        ),
        group=str(_first(case, "group", default="") or ""),
        tags=list(_first(case, "tags", default=[]) or []),
        difficulty=str(_first(case, "difficulty", default="") or ""),
        metadata=metadata,
    )


def audit_expected_docs(samples, docs_dir=None) -> dict:
    """校验样本的 ``expected_docs`` 是否真实存在于语料目录。

    数据集与语料会漂移（改文件名 / 删文档 / 换机器重建 ``data/docs``）。漂移之后
    Recall / nDCG 会永远算不满，但报告里看不出来——只剩一个偏低的数字。

    返回 ``{"checked": 样本数, "missing": {样本 id: [缺失文件名]}, "docs_dir": 路径}``。
    语料目录解析不到时 ``checked=0`` / ``missing={}``：环境缺失不该被当成数据问题。
    """
    if docs_dir is None:
        try:
            from .. import config as _config

            docs_dir = getattr(_config, "DOCS_DIR", None) or "data/docs"
        except Exception:  # noqa: BLE001 config 不可用时按默认目录
            docs_dir = "data/docs"

    root = Path(str(docs_dir))
    if not root.is_absolute():
        for candidate in (root, Path("/app") / root):
            try:
                if candidate.is_dir():
                    root = candidate
                    break
            except OSError:
                continue
    try:
        if not root.is_dir():
            return {"checked": 0, "missing": {}, "docs_dir": None}
        available = {p.name.lower() for p in root.rglob("*") if p.is_file()}
    except OSError:
        return {"checked": 0, "missing": {}, "docs_dir": None}

    missing: dict[str, list[str]] = {}
    for sample in samples or []:
        names = [
            str(n).strip()
            for n in (getattr(sample, "expected_docs", None) or [])
            if n and str(n).strip()
        ]
        if not names:
            continue
        lost = [n for n in names if Path(n).name.lower() not in available]
        if lost:
            missing[str(getattr(sample, "id", "") or "?")] = lost
    return {"checked": len(samples or []), "missing": missing, "docs_dir": str(root)}


def _load_json_dataset(path: Path, k: int | None = None) -> list[HarnessSample]:
    data = json.loads(path.read_text(encoding="utf-8"))
    raw_cases = data.get("cases") if isinstance(data, dict) else data
    if not isinstance(raw_cases, list):
        raise TypeError(f"数据集格式非法（缺少 cases 列表）：{path}")
    samples: list[HarnessSample] = []
    for i, case in enumerate(raw_cases):
        if isinstance(case, dict):
            samples.append(_case_to_sample(case, i, default_k=k))
    return samples


def load_meter_golden_v1(
    path: str | Path | None = None, k: int | None = None, **_: Any
) -> list[HarnessSample]:
    """加载电表知识库黄金评测集 v1（meter_golden_v1）。"""
    p = Path(path) if path else resolve_dataset_path(METER_GOLDEN_V1_FILE)
    return _load_json_dataset(p, k=k)


def get_dataset_version(name: str) -> str:
    """返回数据集版本号（读 JSON 的 version 字段）；无法解析时返回空串。"""
    candidates = [METER_GOLDEN_V1_FILE] if name == "meter_golden_v1" else []
    candidates.append(f"{name}.v1.0.json")
    for filename in candidates:
        try:
            p = resolve_dataset_path(filename)
            data = json.loads(p.read_text(encoding="utf-8"))
            return str(data.get("version") or "") if isinstance(data, dict) else ""
        except Exception:  # noqa: BLE001 版本号只用于展示，失败不影响评测
            continue
    return ""


def _make_loader(filename: str):
    """为同目录下自动发现的数据集生成 loader（闭包捕获文件名）。"""

    def _loader(path: str | Path | None = None, k: int | None = None, **_: Any):
        p = Path(path) if path else resolve_dataset_path(filename)
        return _load_json_dataset(p, k=k)

    return _loader


def register_builtin_datasets() -> list[str]:
    """注册内置数据集 loader：v1 显式注册，其余 *_golden_v*.json 自动发现。"""
    registered = ["meter_golden_v1"]
    registry.register_dataset(
        "meter_golden_v1",
        load_meter_golden_v1,
        "电表知识库黄金评测集 v1（data/eval/datasets/meter_golden_v1.v1.0.json）",
    )
    seen: set[str] = set()
    for d in _candidate_dirs():
        try:
            key = str(d.resolve())
        except Exception:  # noqa: BLE001
            key = str(d)
        if key in seen or not d.exists():
            continue
        seen.add(key)
        for p in sorted(d.glob("*_golden_v*.json")):
            name = p.name.split(".v", 1)[0]
            if name in registered:
                continue
            registry.register_dataset(name, _make_loader(p.name), f"自动注册：{p.name}")
            registered.append(name)
    return registered


# 模块导入时自动注册
register_builtin_datasets()
