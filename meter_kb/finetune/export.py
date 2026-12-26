"""导出：llama-factory 格式的 SFT / DPO 数据与工具评测集。"""

from __future__ import annotations

import json
from pathlib import Path

from .build_sft import to_dpo, to_sharegpt
from .schema import ToolSpec, load_tool_specs

DATASET_NAME = "meter_kb_tool_sft"


def export_jsonl(rows: list[dict], path: str | Path) -> Path:
    """把字典列表写成 JSONL（UTF-8，不转义中文），返回写入路径。"""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return target


def build_dataset_info() -> dict:
    """llama-factory 的 dataset_info.json 片段（ShareGPT 列映射）。"""
    return {
        DATASET_NAME: {
            "file_name": "sft_train.jsonl",
            "formatting": "sharegpt",
            "columns": {
                "conversations": "conversations",
                "system": "system",
            },
            "tags": {
                "role_tag": "from",
                "content_tag": "value",
                "user_tag": "human",
                "assistant_tag": "gpt",
                "system_tag": "system",
            },
        }
    }


def export_llama_factory(
    out_dir: str | Path,
    train: list[dict],
    valid: list[dict],
    test: list[dict],
    specs: list[ToolSpec] | None = None,
) -> dict:
    """导出 sft_train/valid/test.jsonl、dataset_info.json、dpo_pairs.jsonl、tool_golden.jsonl。"""
    specs = specs or load_tool_specs()
    directory = Path(out_dir)
    directory.mkdir(parents=True, exist_ok=True)

    files: dict[str, str] = {}
    for name, rows in (("sft_train", train), ("sft_valid", valid), ("sft_test", test)):
        target = directory / f"{name}.jsonl"
        export_jsonl([to_sharegpt(sample, specs) for sample in rows], target)
        files[name] = str(target)

    info_path = directory / "dataset_info.json"
    info_path.write_text(
        json.dumps(build_dataset_info(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    files["dataset_info"] = str(info_path)

    dpo_path = directory / "dpo_pairs.jsonl"
    export_jsonl([to_dpo(sample, specs) for sample in train], dpo_path)
    files["dpo_pairs"] = str(dpo_path)

    golden = [
        sample
        for sample in list(train) + list(valid) + list(test)
        if sample.get("source") == "golden"
    ]
    golden_path = directory / "tool_golden.jsonl"
    export_jsonl(
        [
            {
                "id": sample.get("id", ""),
                "question": sample.get("question", ""),
                "expected_tool": (sample.get("tools") or [""])[0],
                "expected_args": sample.get("args") or {},
            }
            for sample in golden
        ],
        golden_path,
    )
    files["tool_golden"] = str(golden_path)
    return files
