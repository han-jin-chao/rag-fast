"""测试 meter_kb.rag_guard.intent_taxonomy：7 类意图契约 / 互斥自检 / 规则打分分类 / 黄金集准确率。

覆盖：
  · INTENT_SPECS 长度=7、key 唯一、name 与契约一致；
  · validate_taxonomy().ok is True 且 issues 为空；
  · 每类都有 definition/triggers/action/priority，priority 唯一，含兜底类 OUT_OF_DOMAIN；
  · classify 覆盖 7 类代表样例（含易混边界对）；
  · 并列最高分取 priority 小者；
  · explain 返回非空且含类名；
  · taxonomy_table 含 7 行；
  · 加载黄金集 24 条，分类准确率 ≥ 0.9（实测应为 1.0）。

黄金集路径：data/eval/datasets/intent_golden_v1.v1.0.json。
LLM 兜底通过 monkeypatch _llm_classify 置空，保证离线可复现。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

it = pytest.importorskip("meter_kb.rag_guard.intent_taxonomy")

GOLDEN_PATH = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "eval"
    / "datasets"
    / "intent_golden_v1.v1.0.json"
)

EXPECTED_NAMES = {
    "故障排查",
    "协议解析",
    "误差计算",
    "选型推荐",
    "技能执行",
    "知识问答",
    "域外闲聊",
}


# --------------------------------------------------------------------------- #
# 契约结构
# --------------------------------------------------------------------------- #
def test_specs_count_and_keys():
    assert len(it.INTENT_SPECS) == 7
    keys = [s["key"] for s in it.INTENT_SPECS]
    assert len(keys) == len(set(keys))
    assert it.INTENT_KEYS == keys


def test_specs_names():
    names = {s["name"] for s in it.INTENT_SPECS}
    assert names == EXPECTED_NAMES


def test_validate_taxonomy_ok():
    res = it.validate_taxonomy()
    assert res["ok"] is True
    assert res["issues"] == []


def test_specs_fields_complete():
    for s in it.INTENT_SPECS:
        assert s["definition"]
        assert s["triggers"]
        assert s["action"]
        assert isinstance(s["priority"], int)


def test_priority_unique_and_fallback():
    priorities = [s["priority"] for s in it.INTENT_SPECS]
    assert len(priorities) == len(set(priorities))
    keys = {s["key"] for s in it.INTENT_SPECS}
    assert "OUT_OF_DOMAIN" in keys
    assert it.DEFAULT_INTENT in keys


# --------------------------------------------------------------------------- #
# classify：7 类代表样例
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "question, expected",
    [
        ("RS485 连不上怎么办", "FAULT_DIAGNOSIS"),
        ("DL/T 645 帧格式", "PROTOCOL_PARSE"),
        ("0.5S 级误差限", "ERROR_CALC"),
        ("居民用户该选多大电流的表", "MODEL_SELECT"),
        ("帮我导出上月检定记录", "SKILL_EXEC"),
        ("电表误差怎么算", "ERROR_CALC"),
        ("1加1等于几", "OUT_OF_DOMAIN"),
    ],
)
def test_classify_cases(question, expected):
    res = it.classify(question)
    assert res["key"] == expected
    assert res["name"] == it.spec(expected)["name"]


def test_classify_tie_priority():
    # 「跳闸」(FAULT, 0.7) 与「超差」(ERROR, 0.7) 并列，取 priority 更小的故障排查
    res = it.classify("跳闸超差")
    assert res["key"] == "FAULT_DIAGNOSIS"


# --------------------------------------------------------------------------- #
# explain / taxonomy_table
# --------------------------------------------------------------------------- #
def test_explain():
    text = it.explain("电表显示 Err-08 是什么故障")
    assert text
    assert "故障排查" in text


def test_taxonomy_table_rows():
    table = it.taxonomy_table()
    rows = [ln for ln in table.splitlines() if ln.startswith("|") and "---" not in ln]
    assert len(rows) == 8  # 表头 + 7 类


# --------------------------------------------------------------------------- #
# 黄金集准确率
# --------------------------------------------------------------------------- #
def test_golden_accuracy(monkeypatch):
    monkeypatch.setattr(it, "_llm_classify", lambda q: None)
    data = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    cases = data["cases"]
    assert len(cases) == 24
    correct = 0
    for case in cases:
        res = it.classify(case["question"])
        if res["key"] == case["expected_intent"]:
            correct += 1
    accuracy = correct / len(cases)
    assert accuracy >= 0.9, f"黄金集准确率 {accuracy:.3f} < 0.9"
