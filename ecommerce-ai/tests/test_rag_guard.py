"""ecom_kb.rag_guard 单元测试（项目B 工业品 AI 销售）。

覆盖：防幻觉校验（verify_answer / guard_answer）、意图识别与错配检测、
术语抽取与人工确认、入库前内容审核。全部为纯规则逻辑，不依赖
Milvus / LLM / 网络，可离线确定性复现。
"""

from __future__ import annotations

import json
from pathlib import Path

# --------------------------------------------------------------------------- #
# 测试用召回上下文（商品资料，与项目B 业务一致）
# --------------------------------------------------------------------------- #
PRODUCT_CTX = (
    "DTZ1352 三相智能电能表，准确度 0.2S 级，电压 3×220/380V，"
    "电流 3×1.5(6)A，单价 1280 元，库存 320 台，交期 7 个工作日，"
    "具备 CMC 与 CPA 认证。"
)

SALES_LOG_CTX = (
    "销售日志 s-001：客户回访已完成，销售话术质检通过，复盘记录已归档，"
    "跟进下一阶段需求。"
)


# --------------------------------------------------------------------------- #
# 1. verify_answer
# --------------------------------------------------------------------------- #
def test_verify_answer_fully_supported():
    """全支撑 → supported=True，unsupported_sentences 为空。"""
    from ecom_kb.rag_guard.hallucination import verify_answer

    answer = "DTZ1352 的准确度是 0.2S 级，单价 1280 元，交期 7 个工作日。"
    result = verify_answer(answer, [PRODUCT_CTX], "DTZ1352 的参数和价格")

    assert result["supported"] is True
    assert result["unsupported_sentences"] == []
    assert result["citation_accuracy"] > 0.9


def test_verify_answer_fabricated_number_lowers_accuracy():
    """编造数字 → supported=False，且 citation_accuracy 明显下降。"""
    from ecom_kb.rag_guard.hallucination import verify_answer

    honest = verify_answer("单价 1280 元，库存 320 台。", [PRODUCT_CTX])
    fabricated = verify_answer("单价 9999 元，库存 320 台。", [PRODUCT_CTX])

    assert fabricated["supported"] is False
    assert "9999" in fabricated["numbers"]["unsupported"]
    assert fabricated["citation_accuracy"] < honest["citation_accuracy"]


def test_verify_answer_unsupported_sentence_flagged():
    """与上下文无关的句子 → 进入 unsupported_sentences。"""
    from ecom_kb.rag_guard.hallucination import verify_answer

    answer = "DTZ1352 的准确度是 0.2S 级。该设备支持水下三千米作业并可用于火箭导航。"
    result = verify_answer(answer, [PRODUCT_CTX])

    assert result["supported"] is False
    assert any("水下" in s for s in result["unsupported_sentences"])


# --------------------------------------------------------------------------- #
# 2. guard_answer
# --------------------------------------------------------------------------- #
def test_guard_answer_blocks_unsupported():
    """不通过 → blocked=True，reason 非空，answer 为降级话术。"""
    from ecom_kb.rag_guard.hallucination import guard_answer

    result = guard_answer("单价 9999 元，交期 1 天。", [PRODUCT_CTX], "价格多少")

    assert result["blocked"] is True
    assert result["reason"]
    assert result["answer"] != "单价 9999 元，交期 1 天。"
    assert "无法确认" in result["answer"] or "暂无相关依据" in result["answer"]


def test_guard_answer_passes_supported():
    """支撑充分 → blocked=False，原答案透传。"""
    from ecom_kb.rag_guard.hallucination import guard_answer

    answer = "单价 1280 元，库存 320 台。"
    result = guard_answer(answer, [PRODUCT_CTX], "价格多少")

    assert result["blocked"] is False
    assert result["answer"] == answer


# --------------------------------------------------------------------------- #
# 3. classify_intent
# --------------------------------------------------------------------------- #
def test_classify_intent_rule_hit():
    """命中规则 → intent 正确、source="rule"、confidence>=0.6。"""
    from ecom_kb.rag_guard.intent import classify_intent

    result = classify_intent("DTZ1352 的报价和交期是多少？")

    assert result["intent"] == "product_query"
    assert result["source"] == "rule"
    assert result["confidence"] >= 0.6


def test_classify_intent_empty_string_no_exception():
    """空字符串不抛异常，返回兜底意图。"""
    from ecom_kb.rag_guard.intent import classify_intent

    result = classify_intent("")

    assert result["intent"] in {"product_query", "chitchat", "out_of_domain"}
    assert isinstance(result["confidence"], float)
    assert result["source"] in {"rule", "llm"}


def test_classify_intent_each_domain():
    """四类业务意图各命中一次。"""
    from ecom_kb.rag_guard.intent import classify_intent

    assert classify_intent("帮我发一份三相智能电能表的规格书和宣传文案")["intent"] == "material"
    assert classify_intent("查一下上周的销售日志和话术质检记录")["intent"] == "sales_log"
    assert classify_intent("把新商品资料规格同步到商品库")["intent"] == "spec_sync"


# --------------------------------------------------------------------------- #
# 4. detect_intent_mismatch
# --------------------------------------------------------------------------- #
def test_detect_intent_mismatch_true():
    """意图与召回节点不符 → mismatch=True，并给出建议意图。"""
    from ecom_kb.rag_guard.intent import classify_intent, detect_intent_mismatch

    intent = classify_intent("DTZ1352 的报价和交期是多少？")
    result = detect_intent_mismatch(
        "DTZ1352 的报价和交期是多少？", intent, [{"text": SALES_LOG_CTX}]
    )

    assert result["mismatch"] is True
    assert result["suggested_intent"] == "sales_log"
    assert result["reason"]


def test_detect_intent_mismatch_false_when_consistent():
    """意图与召回节点一致 → mismatch=False。"""
    from ecom_kb.rag_guard.intent import classify_intent, detect_intent_mismatch

    intent = classify_intent("DTZ1352 的报价和交期是多少？")
    result = detect_intent_mismatch(
        "DTZ1352 的报价和交期是多少？", intent, [{"text": PRODUCT_CTX}]
    )

    assert result["mismatch"] is False


def test_detect_intent_mismatch_no_nodes():
    """无召回节点 → 不判错配。"""
    from ecom_kb.rag_guard.intent import detect_intent_mismatch

    result = detect_intent_mismatch("报价多少", {"intent": "product_query"}, [])

    assert result["mismatch"] is False


# --------------------------------------------------------------------------- #
# 5. extract_terms
# --------------------------------------------------------------------------- #
def test_extract_terms_rule_hit():
    """命中词典 → confidence=0.95、source="rule"。"""
    from ecom_kb.rag_guard.terminology import extract_terms

    terms = extract_terms("本产品通过 CE 与 RoHS 认证，外壳为 304不锈钢，通信支持 RS485。")
    by_term = {t["term"]: t for t in terms}

    assert "CE" in by_term
    assert by_term["CE"]["confidence"] == 0.95
    assert by_term["CE"]["source"] == "rule"
    assert "304不锈钢" in by_term
    assert len(terms) >= 3


def test_extract_terms_empty_text():
    """空文本 → 返回空列表，不抛异常。"""
    from ecom_kb.rag_guard.terminology import extract_terms

    assert extract_terms("") == []


def test_domain_terms_size():
    """领域词典至少 20 条。"""
    from ecom_kb.rag_guard.terminology import DOMAIN_TERMS

    assert len(DOMAIN_TERMS) >= 20


# --------------------------------------------------------------------------- #
# 6. needs_human_review
# --------------------------------------------------------------------------- #
def test_needs_human_review_llm_candidate():
    """llm_candidate → True。"""
    from ecom_kb.rag_guard.terminology import needs_human_review

    assert needs_human_review({"term": "X", "confidence": 0.6, "source": "llm_candidate"}) is True


def test_needs_human_review_low_confidence():
    """低置信（<0.8）→ True；高置信规则命中 → False。"""
    from ecom_kb.rag_guard.terminology import needs_human_review

    assert needs_human_review({"term": "X", "confidence": 0.5, "source": "rule"}) is True
    assert needs_human_review({"term": "CE", "confidence": 0.95, "source": "rule"}) is False


# --------------------------------------------------------------------------- #
# 7. apply_human_decision
# --------------------------------------------------------------------------- #
def test_apply_human_decision_writes_audit(tmp_path, monkeypatch):
    """确认结果落审计 jsonl。"""
    import ecom_kb.rag_guard.terminology as terminology_module

    log_path = tmp_path / "term_reviews.jsonl"
    monkeypatch.setattr(terminology_module, "_DEFAULT_REVIEW_LOG", log_path)
    monkeypatch.delenv("RAG_GUARD_TERM_LOG", raising=False)

    record = terminology_module.apply_human_decision("CE", "confirm", "张三")

    assert record["status"] == "confirmed"
    assert record["confidence"] == 1.0
    assert log_path.is_file()
    payload = json.loads(Path(log_path).read_text(encoding="utf-8").strip())
    assert payload["term"] == "CE"
    assert payload["reviewer"] == "张三"


def test_apply_human_decision_delete_and_correct(tmp_path, monkeypatch):
    """delete / correct 分支。"""
    import ecom_kb.rag_guard.terminology as terminology_module

    monkeypatch.setattr(terminology_module, "_DEFAULT_REVIEW_LOG", tmp_path / "t.jsonl")
    monkeypatch.delenv("RAG_GUARD_TERM_LOG", raising=False)

    assert terminology_module.apply_human_decision("X", "delete", "李四")["status"] == "deleted"
    assert terminology_module.apply_human_decision("X", "correct", "李四")["status"] == "corrected"


# --------------------------------------------------------------------------- #
# 8. review_document
# --------------------------------------------------------------------------- #
def test_review_document_empty_rejected():
    """空文本 → reject。"""
    from ecom_kb.rag_guard.review import review_document

    result = review_document("")

    assert result["status"] == "reject"
    assert any(i["type"] == "empty" for i in result["issues"])


def test_review_document_normal_pass():
    """正常文本 → pass。"""
    from ecom_kb.rag_guard.review import review_document

    text = (
        "# DTZ1352 三相智能电能表 规格书\n\n"
        "## 技术参数\n\n| 项目 | 参数 |\n| --- | --- |\n"
        "| 准确度 | 0.2S 级 |\n| 电压 | 3×220/380V |\n| 电流 | 3×1.5(6)A |\n\n"
        "## 认证资质\n\n通过 CMC 与 CPA 认证，符合国网计量中心检测要求，"
        "适用于专变台区计量与台区线损考核场景。\n"
    )
    result = review_document(text, "dtz1352.md")

    assert result["status"] == "pass"
    assert result["score"] >= 85
    assert result["stats"]["chars"] > 100


def test_review_document_sensitive_phone():
    """含手机号 → 敏感信息 issue。"""
    from ecom_kb.rag_guard.review import review_document

    text = (
        "# 客户联系人\n\n"
        "王经理 13812345678，负责华东区工业品采购，"
        "已确认本次三相智能电能表询价需求，交期要求 7 个工作日内。\n"
    )
    result = review_document(text)

    assert any(i["type"] == "sensitive" and i["kind"] == "手机号" for i in result["issues"])
    assert result["status"] != "pass"


def test_review_document_garbled_and_duplicate():
    """乱码与重复段落 → 产生对应 issue。"""
    from ecom_kb.rag_guard.review import review_document

    garbled = review_document("# 标题\n" + "\ufffd" * 60 + "正文内容")
    assert any(i["type"] == "garbled" for i in garbled["issues"])

    # 用周期为 4 字、总长 400 字的重复块：200 字窗口按 100 字步进时内容完全一致
    dup_text = "# 重复\n" + ("重复内容" * 100)
    dup = review_document(dup_text)
    assert any(i["type"] == "duplicate" for i in dup["issues"])


# --------------------------------------------------------------------------- #
# 9. 接口层（可选：装了 fastapi 才跑）
# --------------------------------------------------------------------------- #
def test_router_endpoints(tmp_path, monkeypatch):
    """路由层：空输入 400，正常输入 200。"""
    pytest = __import__("pytest")
    pytest.importorskip("fastapi")

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from service.routers import rag_guard as router_module

    # 审计日志落临时目录，避免污染仓库 data/
    monkeypatch.setenv("RAG_GUARD_TERM_LOG", str(tmp_path / "term_reviews.jsonl"))

    app = FastAPI()
    app.include_router(router_module.router)
    client = TestClient(app)

    assert client.post("/rag-guard/intent", json={"question": ""}).status_code == 400
    ok = client.post("/rag-guard/intent", json={"question": "DTZ1352 报价多少"})
    assert ok.status_code == 200
    assert ok.json()["intent"] == "product_query"

    assert client.post("/rag-guard/terms", json={"text": "  "}).status_code == 400
    terms = client.post("/rag-guard/terms", json={"text": "通过 CE 认证"})
    assert terms.status_code == 200
    assert terms.json()["count"] >= 1

    assert client.post("/rag-guard/verify", json={"answer": ""}).status_code == 400
    verify = client.post(
        "/rag-guard/verify", json={"answer": "单价 1280 元", "contexts": [PRODUCT_CTX]}
    )
    assert verify.status_code == 200
    assert verify.json()["supported"] is True

    assert client.post("/rag-guard/guard", json={"answer": ""}).status_code == 400
    guard = client.post("/rag-guard/guard", json={"answer": "单价 9999 元", "nodes": []})
    assert guard.status_code == 200
    assert guard.json()["blocked"] is True

    assert client.post("/rag-guard/corpus-review", json={"text": ""}).status_code == 400
    review = client.post("/rag-guard/corpus-review", json={"text": "# 标题\n正文"})
    assert review.status_code == 200
    assert "status" in review.json()

    confirm = client.post(
        "/rag-guard/terms/confirm",
        json={"term": "CE", "decision": "confirm", "reviewer": "张三"},
    )
    assert confirm.status_code == 200
    assert confirm.json()["status"] == "confirmed"
