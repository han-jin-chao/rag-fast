"""评测器：工具选择准确率、参数匹配率 / F1、完全匹配率、混淆矩阵。"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path


def _param_f1(gold: set[str], pred: set[str]) -> float:
    """参数名集合的 F1；两边都为空视为完全正确。"""
    if not gold and not pred:
        return 1.0
    if not gold or not pred:
        return 0.0
    overlap = len(gold & pred)
    if overlap == 0:
        return 0.0
    precision = overlap / len(pred)
    recall = overlap / len(gold)
    return 2 * precision * recall / (precision + recall)


def score(preds: list[dict], golds: list[dict]) -> dict:
    """对比预测与标注。

    preds 每条形如 ``{"id": ..., "tool": ..., "args": {...}}``；
    golds 每条形如 ``{"id": ..., "question": ..., "expected_tool": ..., "expected_args": {...}}``。
    """
    pred_map = {row.get("id"): row for row in preds}
    total = len(golds)
    tool_correct = 0
    param_exact = 0
    full_match = 0
    f1_sum = 0.0
    confusion: Counter[tuple[str, str]] = Counter()

    for gold in golds:
        pred = pred_map.get(gold.get("id"), {})
        expected_tool = gold.get("expected_tool", "")
        predicted_tool = pred.get("tool", "")
        expected_args = gold.get("expected_args") or {}
        predicted_args = pred.get("args") or {}

        if predicted_tool == expected_tool:
            tool_correct += 1
        else:
            confusion[(expected_tool, predicted_tool)] += 1

        if predicted_args == expected_args:
            param_exact += 1
        f1_sum += _param_f1(set(expected_args), set(predicted_args))

        if predicted_tool == expected_tool and predicted_args == expected_args:
            full_match += 1

    def ratio(value: float) -> float:
        return round(value / total, 4) if total else 0.0

    return {
        "count": total,
        "toolAccuracy": ratio(tool_correct),
        "paramExact": ratio(param_exact),
        "paramF1": ratio(f1_sum),
        "fullMatch": ratio(full_match),
        "confusion": [
            {"gold": gold, "pred": pred, "count": count}
            for (gold, pred), count in confusion.most_common(10)
        ],
    }


def load_preds(path: str | Path) -> list[dict]:
    """读取 JSONL 预测文件。"""
    target = Path(path)
    if not target.exists():
        return []
    rows: list[dict] = []
    for line in target.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def write_preds(path: str | Path, rows: list[dict]) -> Path:
    """写 JSONL 预测文件。"""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return target
