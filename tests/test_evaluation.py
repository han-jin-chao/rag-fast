"""测试 meter_kb.evaluation 的纯函数指标。

覆盖 bleu_score / rouge_l / retrieval_metrics / citation_metrics / rank_files
以及断句工具，包含空输入、无命中、文件名归一化等边界。
"""

import pytest

from meter_kb.evaluation import (
    bleu_score,
    citation_metrics,
    rank_files,
    retrieval_metrics,
    rouge_l,
    split_sentences,
)


def test_bleu_identical_and_empty():
    assert bleu_score("电表校准", "电表校准") == 1.0
    assert bleu_score("", "电表") == 0.0
    assert bleu_score("电表", "") == 0.0


def test_bleu_partial_and_unrelated():
    partial = bleu_score("电表需要定期校准", "电表需要定期检定")
    assert 0.0 < partial < 1.0
    assert bleu_score("电表", "天气") == 0.0


def test_rouge_l_identical_partial_empty():
    assert rouge_l("电表校准规程", "电表校准规程") == 1.0
    partial = rouge_l("电表校准规程", "电表检定规程")
    assert 0.0 < partial < 1.0
    assert rouge_l("", "电表") == 0.0


def test_retrieval_metrics_empty_expected_docs():
    result = retrieval_metrics([{"fileName": "a.pdf", "score": 1.0}], [], 5)
    assert result == {
        "recallAtK": None,
        "precisionAtK": None,
        "mrr": None,
        "hitAtK": None,
    }


def test_retrieval_metrics_hit_and_normalization():
    ranked = [
        {"fileName": "dir/A.PDF", "score": 0.9},
        {"fileName": "b.pdf", "score": 0.8},
    ]
    result = retrieval_metrics(ranked, ["a.pdf", "c.pdf"], k=2)
    assert result["recallAtK"] == 0.5
    assert result["precisionAtK"] == 0.5
    assert result["mrr"] == 1.0
    assert result["hitAtK"] == 1.0


def test_retrieval_metrics_mrr_partial_rank():
    ranked = [
        {"fileName": "b.pdf", "score": 0.9},
        {"fileName": "a.pdf", "score": 0.8},
    ]
    result = retrieval_metrics(ranked, ["a.pdf"], k=2)
    assert result["mrr"] == 0.5
    assert result["hitAtK"] == 1.0


def test_retrieval_metrics_miss_and_k_zero():
    result = retrieval_metrics([{"fileName": "x.pdf", "score": 1.0}], ["a.pdf"], k=3)
    assert result == {
        "recallAtK": 0.0,
        "precisionAtK": 0.0,
        "mrr": 0.0,
        "hitAtK": 0.0,
    }

    zero = retrieval_metrics([{"fileName": "a.pdf"}], ["a.pdf"], k=0)
    assert zero["recallAtK"] == 0.0
    assert zero["precisionAtK"] == 0.0


def test_citation_metrics_empty_answer():
    assert citation_metrics("", ["任意上下文"]) == {
        "citationAccuracy": 1.0,
        "hallucinationRate": 0.0,
        "unsupported": [],
    }


def test_citation_metrics_fully_supported_and_source_tag():
    answer = "电表需要定期校准。[来源:规程.pdf]"
    result = citation_metrics(answer, ["电表需要定期校准，周期为一年。"])
    assert result["citationAccuracy"] == 1.0
    assert result["hallucinationRate"] == 0.0
    assert result["unsupported"] == []


def test_citation_metrics_unsupported_sentence():
    answer = "电表需要校准。天空是蓝色的。"
    result = citation_metrics(answer, ["电表需要校准"])
    assert result["citationAccuracy"] == pytest.approx(0.5)
    assert result["hallucinationRate"] == pytest.approx(0.5)
    assert "天空是蓝色的。" in result["unsupported"]


def test_rank_files_aggregates_max_score_and_sorts(make_node):
    nodes = [
        make_node("a.pdf", 0.5),
        make_node("b.pdf", 0.9),
        make_node("a.pdf", 0.8),
    ]
    assert rank_files(nodes) == [
        {"fileName": "b.pdf", "score": 0.9},
        {"fileName": "a.pdf", "score": 0.8},
    ]


def test_rank_files_empty_missing_name_and_none_score(make_node):
    assert rank_files([]) == []
    assert rank_files([make_node(None, 0.5)]) == [
        {"fileName": "未知", "score": 0.5}
    ]
    assert rank_files([make_node("a.pdf", None)]) == [
        {"fileName": "a.pdf", "score": 0.0}
    ]


def test_split_sentences_handles_mixed_punctuation_and_empty():
    assert split_sentences("第一句。第二句！第三句？") == [
        "第一句。",
        "第二句！",
        "第三句？",
    ]
    assert split_sentences("") == []
    assert split_sentences(None) == []