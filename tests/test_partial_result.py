"""测试 meter_kb.partial_result 的部分结果（partial）能力。

覆盖点：
  · build_partial_result() 默认值：status="partial"，各列表为空；
  · to_dict() 可 JSON 序列化且字段齐全（status/reason/facts/evidence/timeline/
    unconfirmed/missing_evidence/next_steps/steps_used/elapsed_s）；
  · to_markdown() 含「已排查 / 未确认 / 缺失证据」小节（空列表时也保留标题）；
  · to_llm_text() 非空且包含 facts 内容；
  · finalize_message(pr) 含「为避免给出未经证实的结论」「已排查」与 steps_used 数字；
  · merge_evidence() 按 type+source+content 去重且保序；
  · summarize_evidence() 返回摘要列表：content 截断到 80 字、limit 生效；
  · 边界：None 入参、空列表、超长 content 不崩溃。

说明：该模块由并行批次实现。若尚未落盘，用 pytest.importorskip 跳过整个文件，
保证测试收集不失败。
"""

from __future__ import annotations

import json

import pytest

partial_result = pytest.importorskip("meter_kb.partial_result")

from meter_kb.partial_result import (  # noqa: E402
    PartialResult,
    build_partial_result,
    finalize_message,
    merge_evidence,
    summarize_evidence,
)

_REQUIRED_FIELDS = (
    "status",
    "reason",
    "facts",
    "evidence",
    "timeline",
    "unconfirmed",
    "missing_evidence",
    "next_steps",
    "steps_used",
    "elapsed_s",
)

_LIST_FIELDS = (
    "facts",
    "evidence",
    "timeline",
    "unconfirmed",
    "missing_evidence",
    "next_steps",
)


def _mk(**fields):
    """构造 PartialResult：优先关键字构造，失败则逐字段赋值。"""
    try:
        return build_partial_result(**fields)
    except TypeError:
        pr = build_partial_result()
        for key, value in fields.items():
            setattr(pr, key, value)
        return pr


def _ev(type_: str, source: str, content: str) -> dict:
    return {"type": type_, "source": source, "content": content}


# --------------------------------------------------------------------------- #
# 默认值 / 序列化
# --------------------------------------------------------------------------- #
def test_build_partial_result_defaults():
    pr = build_partial_result()
    assert isinstance(pr, PartialResult)
    assert pr.status == "partial"
    for field in _LIST_FIELDS:
        assert list(getattr(pr, field) or []) == [], field


def test_to_dict_json_serializable_and_complete():
    pr = build_partial_result()
    data = pr.to_dict()
    # 可 JSON 序列化
    assert json.loads(json.dumps(data, ensure_ascii=False)) == data
    for field in _REQUIRED_FIELDS:
        assert field in data, field


def test_to_dict_roundtrip_with_values():
    pr = _mk(reason="too_many_steps", facts=["事实A"], steps_used=4, elapsed_s=1.5)
    data = pr.to_dict()
    restored = json.loads(json.dumps(data, ensure_ascii=False))
    assert restored["status"] == "partial"
    assert restored["reason"] == "too_many_steps"
    assert restored["steps_used"] == 4
    assert 1.5 == pytest.approx(restored["elapsed_s"])


# --------------------------------------------------------------------------- #
# 渲染
# --------------------------------------------------------------------------- #
def test_to_markdown_has_section_titles_when_empty():
    pr = build_partial_result()
    md = pr.to_markdown()
    assert isinstance(md, str) and md.strip()
    assert "已排查" in md
    assert "未确认" in md
    # 空列表时也要保留「缺失证据」小节标题（实现用词为「缺少证据」，两者皆可）
    assert "缺少证据" in md or "缺失证据" in md


def test_to_llm_text_nonempty_with_facts():
    pr = _mk(facts=["电表需定期校准", "报文帧含起始符"])
    text = pr.to_llm_text()
    assert isinstance(text, str) and text.strip()
    assert "电表需定期校准" in text


def test_finalize_message_contains_guard_phrase_and_steps():
    pr = _mk(steps_used=3, facts=["事实1"])
    msg = finalize_message(pr)
    assert isinstance(msg, str) and msg.strip()
    assert "为避免给出未经证实的结论" in msg
    assert "已排查" in msg
    assert "3" in msg  # steps_used 数字


# --------------------------------------------------------------------------- #
# 证据合并 / 摘要
# --------------------------------------------------------------------------- #
def test_merge_evidence_dedup():
    ev1 = _ev("doc", "规程.pdf", "正文一")
    ev2 = _ev("doc", "规程.pdf", "正文一")  # 与 ev1 完全重复
    ev3 = _ev("doc", "规约.pdf", "正文二")
    merged = merge_evidence([ev1, ev2, ev3])
    assert isinstance(merged, list)
    assert len(merged) == 2


def test_merge_evidence_preserves_order():
    ev_a = _ev("doc", "A", "a")
    ev_b = _ev("doc", "B", "b")
    ev_a_dup = _ev("doc", "A", "a")
    merged = merge_evidence([ev_a, ev_b, ev_a_dup])
    assert [e["source"] for e in merged] == ["A", "B"]


def test_merge_evidence_multiple_lists_dedup_across():
    ev_a = _ev("doc", "A", "a")
    ev_b = _ev("doc", "B", "b")
    # 多份列表合并，跨列表去重
    merged = merge_evidence([ev_a], [ev_b, ev_a])
    assert [e["source"] for e in merged] == ["A", "B"]


def test_summarize_evidence_truncates_to_80():
    long_content = "长" * 500
    summary = summarize_evidence([_ev("doc", "A", long_content)])
    assert isinstance(summary, list)
    assert len(summary) == 1
    item = summary[0]
    # content 被截断到 80 字（保留 type/source 前缀）
    assert item.endswith("长" * 80)
    assert "长" * 81 not in item


def test_summarize_evidence_limit_takes_effect():
    items = [_ev("doc", f"src{i}", f"内容{i}") for i in range(10)]
    all_summary = summarize_evidence(items, limit=10)
    one_summary = summarize_evidence(items, limit=1)
    assert isinstance(all_summary, list) and isinstance(one_summary, list)
    assert len(all_summary) == 10
    assert len(one_summary) == 1


# --------------------------------------------------------------------------- #
# 边界
# --------------------------------------------------------------------------- #
def test_none_inputs_do_not_crash():
    # build_partial_result 接收 None
    pr = build_partial_result(facts=None, evidence=None)
    assert list(pr.facts or []) == []
    assert list(pr.evidence or []) == []

    merged = merge_evidence(None)
    assert isinstance(merged, list) and merged == []

    summary = summarize_evidence(None)
    assert isinstance(summary, list) and summary == []


def test_empty_lists_are_safe():
    pr = _mk(facts=[], evidence=[], timeline=[], unconfirmed=[], missing_evidence=[])
    assert pr.to_markdown().strip()
    assert merge_evidence([]) == []
    assert summarize_evidence([]) == []


def test_very_long_content_does_not_break_rendering():
    huge = "边" * 5000
    pr = _mk(facts=[huge], evidence=[_ev("doc", "A", huge)])
    assert pr.to_dict()["facts"] == [huge]
    assert pr.to_markdown()
    assert pr.to_llm_text()
    summary = summarize_evidence([_ev("doc", "A", huge)])
    assert len(summary) == 1
    assert summary[0].endswith("边" * 80)
