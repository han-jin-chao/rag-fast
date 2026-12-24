"""ecom_kb.eval 离线评测链路测试（不依赖外部 LLM / 向量服务）。

覆盖：
  · dataset：dict / list 两种形态解析、字段容错降级、文件加载、前缀匹配、目录列举、缺失报错；
  · runner：分词 / n-gram、BLEU、ROUGE-L、检索指标、分块、抽取式兜底答案、
    judge 输出解析、本地 BM25 检索、EvalRunner 聚合（judge 关闭 → ROUGE-L 口径）；
  · report：Markdown 渲染、JSON + Markdown 落盘、历史报告列举。

全程离线：use_judge=False 时不探测 LLM，index=None 时检索自动降级为本地 BM25。
"""

from __future__ import annotations

import json

import pytest

from ecom_kb.eval.dataset import (
    EvalCase,
    EvalDataset,
    list_datasets,
    load_dataset,
    load_dataset_file,
    parse_dataset,
)
from ecom_kb.eval.report import list_reports, render_markdown, write_reports
from ecom_kb.eval.runner import (
    EvalRunner,
    _LocalBM25,
    _bm25_tokens,
    _extractive_answer,
    _ngrams,
    _parse_judge,
    _split_chunks,
    _tokens,
    bleu_score,
    retrieval_metrics,
    rouge_l,
    run_eval,
)


# ---------------------------- dataset ---------------------------- #
def test_parse_dataset_dict_form():
    ds = parse_dataset({"datasetId": "d1", "version": "1.2", "cases": [
        {"id": "c1", "group": "g", "question": "q", "expectedAnswer": "a", "expectedDocs": ["f.md"]}
    ]})
    assert ds.datasetId == "d1"
    assert ds.version == "1.2"
    assert len(ds.cases) == 1
    assert ds.cases[0].expectedDocs == ["f.md"]
    assert ds.to_dict()["caseCount"] == 1
    assert ds.to_dict()["groups"] == ["g"]


def test_parse_dataset_list_form_and_defaults():
    ds = parse_dataset([{"question": "q1"}, {"question": "q2"}], fallback_id="fb")
    assert ds.datasetId == "fb"
    assert ds.version == "0"
    assert [c.id for c in ds.cases] == ["case-000", "case-001"]
    assert ds.cases[0].group == "default"
    assert ds.cases[0].expectedAnswer == ""
    assert ds.cases[0].expectedDocs == []


def test_parse_dataset_field_fallbacks():
    ds = parse_dataset([{"id": "x", "category": "cat", "query": "qq", "answer": "aa", "docs": ["d"]}])
    case = ds.cases[0]
    assert (case.group, case.question, case.expectedAnswer, case.expectedDocs) == ("cat", "qq", "aa", ["d"])
    ds2 = parse_dataset([{"reference": "ref"}])
    assert ds2.cases[0].expectedAnswer == "ref"


def test_parse_dataset_invalid_type_raises():
    with pytest.raises(ValueError):
        parse_dataset("not-a-dict")


def test_parse_dataset_data_and_items_keys():
    assert len(parse_dataset({"data": [{"question": "q"}]}).cases) == 1
    assert len(parse_dataset({"items": [{"question": "q"}]}).cases) == 1


def test_eval_case_to_dict_roundtrip():
    case = EvalCase(id="i", group="g", question="q", expectedAnswer="a", expectedDocs=["d"])
    assert case.to_dict() == {"id": "i", "group": "g", "question": "q",
                              "expectedAnswer": "a", "expectedDocs": ["d"]}


def test_load_dataset_file_and_list_datasets(tmp_path):
    fp = tmp_path / "my_ds.v1.0.json"
    fp.write_text(json.dumps({"datasetId": "my_ds", "version": "1.0",
                              "cases": [{"question": "q", "expectedAnswer": "a"}]}), encoding="utf-8")
    ds = load_dataset_file(fp)
    assert ds.datasetId == "my_ds"
    assert len(ds.cases) == 1
    listed = list_datasets(tmp_path)
    assert listed[0]["datasetId"] == "my_ds"
    assert listed[0]["caseCount"] == 1
    assert listed[0]["file"] == "my_ds.v1.0.json"


def test_list_datasets_skips_broken_file(tmp_path):
    (tmp_path / "bad.json").write_text("{not json", encoding="utf-8")
    out = list_datasets(tmp_path)
    assert len(out) == 1 and "error" in out[0]


def test_list_datasets_missing_dir_returns_empty(tmp_path):
    assert list_datasets(tmp_path / "nope") == []


def test_load_dataset_exact_and_prefix_match(tmp_path):
    (tmp_path / "exact.json").write_text(json.dumps({"cases": [{"question": "q"}]}), encoding="utf-8")
    (tmp_path / "pref.v1.0.json").write_text(
        json.dumps({"datasetId": "pref", "cases": [{"question": "q"}]}), encoding="utf-8")
    assert load_dataset("exact", tmp_path).datasetId == "exact"
    assert load_dataset("pref", tmp_path).datasetId == "pref"


def test_load_dataset_falls_back_to_internal_id(tmp_path):
    (tmp_path / "other.json").write_text(
        json.dumps({"datasetId": "wanted", "cases": [{"question": "q"}]}), encoding="utf-8")
    assert load_dataset("wanted", tmp_path).datasetId == "wanted"


def test_load_dataset_missing_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_dataset("nope", tmp_path)
    with pytest.raises(FileNotFoundError):
        load_dataset("nope", tmp_path / "missing-dir")


def test_load_bundled_golden_dataset_non_empty():
    """黄金集必须存在且用例数 > 0（CI 评测门禁的断言口径）。"""
    ds = load_dataset("ecom_golden_v1")
    assert len(ds.cases) > 0
    assert ds.datasetId == "ecom_golden_v1"
    assert all(c.question for c in ds.cases)


# ---------------------------- 分词 / 指标 ---------------------------- #
def test_tokens_split_cn_and_en():
    assert _tokens("DTZ1352 电表") == ["dtz1352", "电", "表"]
    assert _tokens("") == []


def test_ngrams():
    assert _ngrams(["a", "b", "c"], 2) == [("a", "b"), ("b", "c")]
    assert _ngrams(["a"], 3) == []


def test_bleu_identical_is_one():
    assert bleu_score("DTZ1352 三相智能电能表", "DTZ1352 三相智能电能表") == 1.0


def test_bleu_empty_and_unrelated():
    assert bleu_score("", "参考") == 0.0
    assert bleu_score("参考", "") == 0.0
    assert bleu_score("完全不同的内容", "另一个句子") < 0.5


def test_rouge_l_identical_and_empty():
    assert rouge_l("abc", "abc")["rougeL_f1"] == 1.0
    assert rouge_l("", "abc")["rougeL_f1"] == 0.0
    assert rouge_l("abc", "")["rougeL_p"] == 0.0


def test_retrieval_metrics_hit_and_miss():
    m = retrieval_metrics(["a.md", "b.md"], ["b.md", "c.md"], k=2)
    assert m["hit@k"] == 1.0
    assert m["recall@k"] == 0.5
    assert m["mrr"] == 0.5
    assert m["precision@k"] == 0.5
    assert retrieval_metrics([], [], k=5) == {"recall@k": 0.0, "hit@k": 0.0, "mrr": 0.0, "precision@k": 0.0}
    assert retrieval_metrics(["a.md"], ["a.md"], k=0)["precision@k"] == 0.0


def test_split_chunks_merges_and_keeps_small():
    assert _split_chunks("") == []
    assert _split_chunks("单段") == ["单段"]
    long_text = "\n\n".join("段" * 300 for _ in range(3))
    chunks = _split_chunks(long_text, size=500)
    assert len(chunks) >= 2


def test_bm25_tokens_include_bigrams():
    toks = _bm25_tokens("电表")
    assert "电" in toks and "表" in toks and "电表" in toks


def test_local_bm25_retrieve():
    bm25 = _LocalBM25([("a.md", "三相智能电能表 DTZ1352"), ("b.md", "售后质保政策")])
    hits = bm25.retrieve("DTZ1352 电能表", 1)
    assert hits and hits[0][0] == "a.md"
    assert bm25.retrieve("", 1) == []
    assert _LocalBM25([]).retrieve("任意", 1) == []


def test_extractive_answer_picks_best_sentence():
    context = "[f.md]\n第一句无关内容。DTZ1352 准确度为 0.2S 级。"
    assert "0.2S" in _extractive_answer("准确度等级", context)
    assert _extractive_answer("q", "") == ""


def test_parse_judge_variants():
    assert _parse_judge('{"correctness": 0.8, "faithfulness": 0.9, "relevance": 0.7}')["correctness"] == 0.8
    assert _parse_judge('前缀 {"correctness": "0.5"} 后缀')["correctness"] == 0.5
    assert _parse_judge("没有 JSON") == {}
    assert _parse_judge("") == {}


# ---------------------------- 执行器 ---------------------------- #
def test_eval_runner_offline_aggregation():
    ds = EvalDataset(datasetId="d", version="1", cases=[
        EvalCase(id="c1", group="g", question="DTZ1352 准确度等级",
                 expectedAnswer="0.2S 级", expectedDocs=["DTZ1352-三相智能电能表-商品规格.md"]),
    ])
    result = run_eval(ds, None, mode="fast", k=5, workers=2, use_judge=False)
    assert result["caseCount"] == 1
    assert result["judgeEnabled"] is False
    assert result["passMetric"] == "rougeL_f1"
    assert 0.0 <= result["passRate"] <= 1.0
    assert result["retrievalBackends"]
    assert set(result["metrics"]) >= {"bleu", "rougeL_f1", "recall@k", "hit@k", "mrr", "precision@k"}
    assert result["cases"][0]["id"] == "c1"
    assert result["cases"][0]["error"] is None


def test_eval_runner_empty_dataset():
    result = run_eval(EvalDataset(datasetId="e", version="0", cases=[]), None, use_judge=False)
    assert result["caseCount"] == 0
    assert result["passRate"] == 0.0
    assert result["metrics"]["rougeL_f1"] == 0.0


def test_eval_runner_llm_path_with_stubs(monkeypatch):
    """LLM 可用时走 correctness 口径；judge 失败计数不抛异常。"""
    import ecom_kb.eval.runner as runner_mod

    monkeypatch.setattr(runner_mod, "_probe_llm", lambda: True)
    monkeypatch.setattr(runner_mod, "_llm_complete",
                        lambda prompt: '{"correctness": 0.9, "faithfulness": 0.8, "relevance": 0.7}')
    ds = EvalDataset(datasetId="d", version="1", cases=[
        EvalCase(id="c1", group="g", question="DTZ1352 准确度", expectedAnswer="0.2S 级", expectedDocs=[]),
    ])
    result = EvalRunner(ds, None, mode="fast", k=5, workers=1, use_judge=True).run()
    assert result["judgeEnabled"] is True
    assert result["passMetric"] == "correctness"
    assert result["passRate"] == 1.0
    assert result["metrics"]["correctness"] == 0.9


def test_eval_runner_judge_failure_counted(monkeypatch):
    import ecom_kb.eval.runner as runner_mod

    def fake_complete(prompt):
        # judge 提示词返回不可解析内容 → 计入 judgeFailures；RAG 提示词返回正常答案
        return "judge 挂了" if "评测专家" in prompt else "DTZ1352 准确度 0.2S 级"

    monkeypatch.setattr(runner_mod, "_probe_llm", lambda: True)
    monkeypatch.setattr(runner_mod, "_llm_complete", fake_complete)
    # 检索必须拿到上下文，才会真正触发 judge
    monkeypatch.setattr(runner_mod, "_retrieve",
                        lambda index, query, mode, k: (["a.md"], "[a.md]\n参考内容", "stub"))
    ds = EvalDataset(datasetId="d", version="1", cases=[
        EvalCase(id="c1", group="g", question="q", expectedAnswer="a", expectedDocs=[]),
    ])
    result = EvalRunner(ds, None, mode="fast", k=5, workers=1, use_judge=True).run()
    assert result["judgeFailures"] >= 1
    assert result["passMetric"] == "rougeL_f1"


# ---------------------------- 报告 ---------------------------- #
def test_render_markdown_and_write_reports(tmp_path):
    ds = EvalDataset(datasetId="d", version="1", cases=[
        EvalCase(id="c1", group="g", question="q", expectedAnswer="a", expectedDocs=[]),
    ])
    result = run_eval(ds, None, mode="fast", k=5, workers=1, use_judge=False)
    md = render_markdown(result)
    assert "评测报告" in md and "d" in md and "passRate" in md

    paths = write_reports(result, tmp_path)
    assert tmp_path.joinpath(paths["json"].split("\\")[-1]).exists()
    assert tmp_path.joinpath(paths["markdown"].split("\\")[-1]).exists()

    runs = list_reports(tmp_path)
    assert len(runs) == 1
    assert runs[0]["datasetId"] == "d"
    assert runs[0]["caseCount"] == 1


def test_list_reports_missing_dir_and_bad_file(tmp_path):
    assert list_reports(tmp_path / "nope") == []
    (tmp_path / "broken.json").write_text("{oops", encoding="utf-8")
    assert list_reports(tmp_path) == []


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-v"]))