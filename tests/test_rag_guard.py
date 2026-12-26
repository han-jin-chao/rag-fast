"""测试 meter_kb.rag_guard：意图识别 / 术语识别+人工确认 / 防幻觉校验 / 内容审核。

覆盖：
  · classify_intent：故障排查 / 协议解析 / 误差计算 / 选型推荐 / 域外闲聊 等样例；
  · rewrite_query 追加意图扩展词；detect_intent_mismatch 错配检测；
  · extract_terms 术语识别、needs_human_review 低置信判定、apply_human_decision 合并；
  · verify_answer 四层校验（引用 / 句子支撑 / 数字 / 拒答）与 guard_answer 降级；
  · review_document / review_corpus / build_quality_report 内容审核。

人工确认结果落盘（term_reviews.jsonl）通过 monkeypatch 指向 tmp_path。
"""

from __future__ import annotations

import sys
import types

import pytest

rag_guard = pytest.importorskip("meter_kb.rag_guard")
from meter_kb import config as config_mod
from meter_kb.rag_guard import terminology as terminology_mod
from meter_kb.rag_guard.hallucination import guard_answer, verify_answer
from meter_kb.rag_guard.intent import (
    classify_intent,
    detect_intent_mismatch,
    rewrite_query,
)
from meter_kb.rag_guard.review import (
    build_quality_report,
    review_corpus,
    review_document,
)
from meter_kb.rag_guard.terminology import (
    apply_human_decision,
    build_review_prompt,
    extract_terms,
    needs_human_review,
)


# --------------------------------------------------------------------------- #
# 意图识别
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "question, expected",
    [
        ("Err-08 故障码怎么处理", "故障排查"),
        ("DL/T 645 报文帧格式是怎样的", "协议解析"),
        ("0.5S 级电表的误差怎么计算", "误差计算"),
        ("电表选型推荐，三相四线", "选型推荐"),
        ("1加1等于几", "域外闲聊"),
        ("你好，你是谁", "域外闲聊"),
    ],
)
def test_classify_intent(question, expected):
    result = classify_intent(question)
    assert result["intent"] == expected
    assert result["confidence"] > 0


def test_classify_intent_empty_returns_default():
    result = classify_intent("")
    assert result["intent"] == "知识问答"
    assert result["confidence"] == 0.0


@pytest.mark.parametrize(
    "question, expected",
    [
        ("屏幕黑了怎么办", "故障排查"),
        ("接线图怎么看", "知识问答"),
        ("0.5S和1.0级区别", "误差计算"),
    ],
)
def test_classify_intent_colloquial(question, expected):
    """口语说法必须由规则直接命中（原来这三条全掉到 0.0 再靠 LLM 兜底）。"""
    result = classify_intent(question)
    assert result["intent"] == expected
    assert result["confidence"] >= 0.6
    assert result["source"] == "rule"


def test_classify_intent_marks_ambiguous_when_top2_close():
    """两类同分（协议解析 0.7 / 误差计算 0.7）应标记歧义，供上层澄清。"""
    result = classify_intent("DL/T 645 报文误差怎么算")
    assert result["ambiguous"] is True
    assert result["confidence"] == 0.7


def test_classify_intent_not_ambiguous_when_clear():
    result = classify_intent("Err-08 故障码怎么处理")
    assert result["ambiguous"] is False


def test_classify_intent_threshold_from_config(monkeypatch):
    """阈值走 config.INTENT：调到 0.95 后 0.7 分的规则结果会转交 LLM。"""
    import meter_kb.config as cfg
    import meter_kb.rag_guard.intent as intent_mod

    monkeypatch.setitem(cfg.INTENT, "llm_threshold", 0.95)
    called: list[str] = []

    def _fake_llm(question: str):
        called.append(question)
        return ("故障排查", 0.7, ["llm:故障排查"])

    monkeypatch.setattr(intent_mod, "_llm_classify", _fake_llm)
    result = classify_intent("DL/T 645 报文")
    assert called == ["DL/T 645 报文"]
    assert result["source"] == "llm"
    assert result["ambiguous"] is False


def test_rewrite_query_appends_expansion():
    out = rewrite_query("Err-08 怎么处理", "故障排查")
    assert out.startswith("Err-08 怎么处理")
    assert "故障码" in out


def test_rewrite_query_no_expansion_intent():
    assert rewrite_query("测试问题", "知识问答") == "测试问题"


def test_detect_intent_mismatch_true():
    retrieved = [{"file_name": "接线规范.md", "text": "三相四线电表接线方式"}]
    result = detect_intent_mismatch("Err-08 怎么处理", "故障排查", retrieved)
    assert result["mismatch"] is True
    assert result["suggested_intent"] == "知识问答"


def test_detect_intent_mismatch_empty_retrieved():
    result = detect_intent_mismatch("Err-08 怎么处理", "故障排查", [])
    assert result["mismatch"] is False


# --------------------------------------------------------------------------- #
# 术语识别 + 人工确认
# --------------------------------------------------------------------------- #
# LLM 打桩工具：本机无 langchain/llama_index，`meter_kb.llm` 不可导入。
# 用假模块替换 sys.modules["meter_kb.llm"]，让 `_llm_extract_candidates` 里的
# `from ..llm import make_lite_llm` 拿到可控实现，绝不真正发起网络调用。
class _FakeCandidate:
    def __init__(self, term, kind="未知", reason=""):
        self.term = term
        self.kind = kind
        self.reason = reason


class _FakeResult:
    def __init__(self, items):
        self.candidates = items


class _FakeStructured:
    def __init__(self, result):
        self._result = result

    def invoke(self, prompt):
        if isinstance(self._result, Exception):
            raise self._result
        return self._result


class _FakeLLM:
    def __init__(self, result):
        self._result = result

    def with_structured_output(self, schema):
        return _FakeStructured(self._result)


def _install_fake_llm(monkeypatch, make_lite_llm):
    """把 `meter_kb.llm` 换成只含 make_lite_llm 的假模块。"""
    fake = types.ModuleType("meter_kb.llm")
    fake.make_lite_llm = make_lite_llm
    monkeypatch.setitem(sys.modules, "meter_kb.llm", fake)
    return fake


@pytest.fixture(autouse=True)
def _no_real_llm(monkeypatch):
    """默认护栏：所有测试的 LLM 都返回空候选，避免任何测试真发请求。"""
    _install_fake_llm(monkeypatch, lambda **kw: _FakeLLM(_FakeResult([])))


def test_extract_terms_recognizes_domain_terms():
    text = "Err-08 与 DL/T 645 在 0.5S 级、cosφ=1 下的表现"
    terms = {t["term"] for t in extract_terms(text)}
    assert "Err-xx" in terms
    assert "DL/T 645" in terms
    assert "0.2S/0.5S" in terms
    assert "cosφ" in terms


def test_extract_terms_rule_confidence():
    terms = extract_terms("DL/T 645 规约")
    rule_terms = [t for t in terms if t["source"] == "rule"]
    assert rule_terms and all(t["confidence"] == 0.95 for t in rule_terms)


def test_needs_human_review_low_confidence():
    assert needs_human_review([{"confidence": 0.5, "source": "llm_candidate"}]) is True
    assert needs_human_review([{"confidence": 0.6, "source": "llm_candidate"}]) is True
    assert needs_human_review([{"confidence": 0.5, "source": "pattern_candidate"}]) is True
    assert needs_human_review([{"confidence": 0.95, "source": "rule"}]) is False
    assert needs_human_review([]) is False


def test_build_review_prompt_contains_terms():
    prompt = build_review_prompt([{"term": "Err-xx", "kind": "故障码", "confidence": 0.95, "source": "rule"}])
    assert "Err-xx" in prompt
    assert "人工确认" in prompt


def test_pattern_candidate_source_renamed():
    """正则可疑片段现在标 source="pattern_candidate"（不再是 llm_candidate）。"""
    terms = extract_terms("本设备支持 ABC 协议与 XYZ-12 编号")
    pat = [t for t in terms if t["source"] == "pattern_candidate"]
    assert pat
    assert all(t["confidence"] == 0.5 for t in pat)
    assert not any(t["source"] == "llm_candidate" for t in terms)


def test_extract_terms_merges_llm_candidates(monkeypatch):
    """LLM 返回候选 → 合流进结果，source=llm_candidate，confidence=0.6。"""
    monkeypatch.setitem(config_mod.TERMINOLOGY, "llm_enabled", True)
    _install_fake_llm(
        monkeypatch,
        lambda **kw: _FakeLLM(_FakeResult([_FakeCandidate("三相四线", "型号")])),
    )
    terms = extract_terms("三相四线电表说明")
    llm_terms = [t for t in terms if t["source"] == "llm_candidate"]
    assert len(llm_terms) == 1
    assert llm_terms[0]["term"] == "三相四线"
    assert llm_terms[0]["confidence"] == 0.6
    assert llm_terms[0]["matched"] == "三相四线"


def test_extract_terms_llm_failure_degrades_to_rules(monkeypatch):
    """LLM 抛异常 → 返回纯规则结果，不抛异常。"""
    monkeypatch.setitem(config_mod.TERMINOLOGY, "llm_enabled", True)

    def _boom(**kw):
        raise RuntimeError("llm unavailable")

    _install_fake_llm(monkeypatch, _boom)
    terms = extract_terms("Err-08 与 DL/T 645 规约")
    assert any(t["source"] == "rule" for t in terms)
    assert not any(t["source"] == "llm_candidate" for t in terms)


def test_llm_extract_candidates_swallows_exception(monkeypatch):
    """_llm_extract_candidates 内部异常一律返回 []，绝不抛出。"""
    monkeypatch.setitem(config_mod.TERMINOLOGY, "llm_enabled", True)

    def _boom(**kw):
        raise RuntimeError("llm unavailable")

    _install_fake_llm(monkeypatch, _boom)
    assert terminology_mod._llm_extract_candidates("任意文本", set()) == []


def test_llm_disabled_skips_call(monkeypatch):
    """TERMINOLOGY['llm_enabled']=False → 完全不调用 LLM。"""
    monkeypatch.setitem(config_mod.TERMINOLOGY, "llm_enabled", False)
    called = []

    def _make(**kw):
        called.append(kw)
        return _FakeLLM(_FakeResult([_FakeCandidate("三相四线", "型号")]))

    _install_fake_llm(monkeypatch, _make)
    assert terminology_mod._llm_extract_candidates("三相四线", set()) == []
    assert called == []
    assert not any(t["source"] == "llm_candidate" for t in extract_terms("三相四线"))


def test_llm_candidate_deduped_with_rule(monkeypatch):
    """LLM 候选与规则命中重复时被去重。"""
    monkeypatch.setitem(config_mod.TERMINOLOGY, "llm_enabled", True)
    _install_fake_llm(
        monkeypatch,
        lambda **kw: _FakeLLM(
            _FakeResult(
                [
                    _FakeCandidate("dl/t 645", "通信规约"),  # 与规则命中重复
                    _FakeCandidate("智能网关", "设备"),
                ]
            )
        ),
    )
    terms = extract_terms("DL/T 645 规约")
    dup = [t for t in terms if t["term"].lower() == "dl/t 645"]
    assert len(dup) == 1
    assert dup[0]["source"] == "rule"
    assert any(
        t["term"] == "智能网关" and t["source"] == "llm_candidate" for t in terms
    )


def test_apply_human_decision_merges(tmp_path, monkeypatch):
    log = tmp_path / "term_reviews.jsonl"
    monkeypatch.setattr(terminology_mod, "REVIEW_LOG", log)
    terms = [
        {"term": "Err-08", "kind": "故障码", "matched": "Err-08", "confidence": 0.95, "source": "rule"},
        {"term": "ABC", "kind": "缩写", "matched": "ABC", "confidence": 0.5, "source": "pattern_candidate"},
        {"term": "XYZ", "kind": "编号", "matched": "XYZ", "confidence": 0.5, "source": "pattern_candidate"},
    ]
    decisions = {
        "Err-08": {"action": "confirm"},
        "ABC": {"action": "delete"},
        "XYZ": {"action": "correct", "term": "XYZ-1", "kind": "编号"},
    }
    merged = apply_human_decision(terms, decisions)
    by_term = {m["term"]: m for m in merged}
    assert by_term["Err-08"]["status"] == "confirmed"
    assert by_term["ABC"]["status"] == "deleted"
    assert by_term["XYZ-1"]["status"] == "corrected"
    assert by_term["XYZ-1"]["source"] == "human"
    assert log.exists()


def test_apply_human_decision_pending_when_no_decision(tmp_path, monkeypatch):
    monkeypatch.setattr(terminology_mod, "REVIEW_LOG", tmp_path / "t.jsonl")
    merged = apply_human_decision(
        [{"term": "Err-08", "kind": "故障码", "confidence": 0.95, "source": "rule"}], {}
    )
    assert merged[0]["status"] == "pending"


# --------------------------------------------------------------------------- #
# 防幻觉校验
# --------------------------------------------------------------------------- #
_CTX_OK = [
    {
        "file_name": "电表误差分析与检定规程.md",
        "text": "规程规定：基本误差限为 ±0.5%，适用于 0.5S 级电表。",
    }
]


def test_verify_answer_faithful():
    result = verify_answer("基本误差限为 ±0.5%", _CTX_OK, "基本误差限是多少")
    assert result["faithful"] is True
    assert result["citations_ok"] is True
    assert result["unsupported_sentences"] == []


def test_verify_answer_fabricated_number():
    result = verify_answer("基本误差限为 ±9.9%，另外需要 12.34V 电压。", _CTX_OK, "基本误差限是多少")
    assert result["faithful"] is False
    assert result["checks"]["number"]["unsupported"]


def test_verify_answer_bad_citation():
    ctx = [{"file_name": "规程.md", "text": "基本误差限为 ±0.5%"}]
    result = verify_answer("结论见 [来源:不存在的文件.md]，基本误差限为 ±0.5%", ctx, "基本误差限")
    assert result["citations_ok"] is False
    assert result["faithful"] is False


def test_verify_answer_refusal_violation():
    ctx = [{"file_name": "接线.md", "text": "三相四线电表接线方式说明"}]
    result = verify_answer("今天天气晴朗，气温二十五度。", ctx, "今天天气如何")
    assert result["checks"]["refusal"]["violation"] is True
    assert result["faithful"] is False


def test_guard_answer_blocks_and_degrades():
    ctx = [{"file_name": "接线.md", "text": "三相四线电表接线方式说明"}]
    result = guard_answer("今天天气晴朗。", ctx, "今天天气如何")
    assert result["blocked"] is True
    assert "无法确认" in result["answer"] or "暂无相关依据" in result["answer"]


def test_guard_answer_passes_through():
    result = guard_answer("基本误差限为 ±0.5%", _CTX_OK, "基本误差限是多少")
    assert result["blocked"] is False
    assert result["answer"] == "基本误差限为 ±0.5%"


# --------------------------------------------------------------------------- #
# 内容审核
# --------------------------------------------------------------------------- #
_GOOD_DOC = (
    "# 电表误差规程\n\n"
    "| 项目 | 限值 |\n| --- | --- |\n| 基本误差 | ±0.5% |\n\n"
    "本规程适用于 0.5S 级与 1.0 级三相智能电表的基本误差检定，检定点应覆盖 "
    "0.05In、0.1In、0.5In、Imax 等典型负载点，并保持 cosφ=1 与 cosφ=0.5L 两种功率因数条件。"
)


def test_review_document_empty_rejected():
    result = review_document("empty.md", "")
    assert result["verdict"] == "reject"
    assert result["score"] == 0
    assert any(i["type"] == "empty" for i in result["issues"])


def test_review_document_good_passes():
    result = review_document("good.md", _GOOD_DOC)
    assert result["verdict"] == "pass"
    assert result["score"] >= 85


def test_review_document_phone_flagged():
    arg = _GOOD_DOC + "\n联系人 13801388000"
    result = review_document("phone.md", arg)
    assert result["verdict"] in ("warn", "reject")
    assert any(i["type"] == "sensitive" for i in result["issues"])


def test_review_corpus_counts(tmp_path):
    (tmp_path / "good.md").write_text(_GOOD_DOC, encoding="utf-8")
    (tmp_path / "empty.md").write_text("", encoding="utf-8")
    (tmp_path / "short.md").write_text("短文本", encoding="utf-8")
    summary = review_corpus(tmp_path)
    assert summary["total"] == 3
    assert summary["passed"] == 1
    assert summary["warned"] == 1
    assert summary["rejected"] == 1


def test_build_quality_report(tmp_path):
    (tmp_path / "good.md").write_text(_GOOD_DOC, encoding="utf-8")
    report = build_quality_report(tmp_path)
    assert "文件总数" in report
    assert "good.md" in report


def test_review_corpus_skips_binary_files(tmp_path):
    """二进制文件按文本解码只会得到乱码，必须跳过并在报告里可见。"""
    (tmp_path / "good.md").write_text(_GOOD_DOC, encoding="utf-8")
    (tmp_path / "scan.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)
    (tmp_path / "legacy.xls").write_bytes(b"\xd0\xcf\x11\xe0" + b"\x00" * 32)

    summary = review_corpus(tmp_path)
    assert summary["total"] == 1
    assert summary["skipped"] == ["legacy.xls", "scan.png"]

    report = build_quality_report(tmp_path)
    assert "跳过（非受支持类型）：2" in report
    assert "scan.png" in report
