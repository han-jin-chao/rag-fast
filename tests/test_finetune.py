"""Agent 微调落地流水线测试：工具规格、采集、增强、质检、导出、评测、轻量训练。"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import numpy as np
import pytest

from meter_kb.finetune.build_sft import augment, to_dpo, to_sharegpt
from meter_kb.finetune.collect import (
    collect_all,
    collect_golden,
    collect_mcp_audit,
    collect_traces,
)
from meter_kb.finetune.evaluate import load_preds, score, write_preds
from meter_kb.finetune.export import export_llama_factory
from meter_kb.finetune.light_tune import (
    SoftmaxRegressor,
    Vectorizer,
    build_vectorizer,
    char_ngrams,
    train_and_eval,
)
from meter_kb.finetune.quality import check, dedup, normalize_question, split, stats
from meter_kb.finetune.schema import load_tool_specs, validate_args

EXPECTED_TOOLS = {
    "search_meter_kb",
    "list_related_files",
    "search_fault_cases",
    "compare_documents",
    "recommend_meter_model",
    "check_protocol_frame",
    "parse_protocol_frame",
    "build_protocol_frame",
    "calc_meter_error",
    "web_search",
    "list_skills",
    "load_skill",
}


# ---------------------------------------------------------------- 工具规格


def test_load_tool_specs_covers_whitelist():
    specs = load_tool_specs()
    assert len(specs) >= 12
    assert {spec.name for spec in specs} == EXPECTED_TOOLS
    assert all(spec.description for spec in specs)


def test_tool_specs_expose_params():
    specs = {spec.name: spec for spec in load_tool_specs()}
    assert specs["search_meter_kb"].params == ["question"]
    assert specs["calc_meter_error"].params == [
        "standard_value",
        "tested_value",
        "accuracy_class",
    ]
    assert specs["calc_meter_error"].required_params == ["standard_value", "tested_value"]
    assert specs["build_protocol_frame"].params == [
        "address",
        "control",
        "data_hex",
        "protocol",
    ]
    assert specs["list_skills"].params == []


def test_validate_args_accepts_valid_call():
    spec = {item.name: item for item in load_tool_specs()}["calc_meter_error"]
    ok, reason = validate_args(
        spec, {"standard_value": 2.0, "tested_value": 2.003, "accuracy_class": "1.0"}
    )
    assert ok, reason


def test_validate_args_rejects_missing_required():
    spec = {item.name: item for item in load_tool_specs()}["calc_meter_error"]
    ok, reason = validate_args(spec, {"standard_value": 2.0})
    assert not ok
    assert "tested_value" in reason


def test_validate_args_rejects_extra_and_empty():
    specs = {item.name: item for item in load_tool_specs()}
    ok, reason = validate_args(specs["search_meter_kb"], {"question": "x", "extra": 1})
    assert not ok and "多余参数" in reason
    ok, reason = validate_args(specs["search_meter_kb"], {"question": "   "})
    assert not ok and "不能为空" in reason


def test_validate_args_rejects_bad_number():
    spec = {item.name: item for item in load_tool_specs()}["calc_meter_error"]
    ok, reason = validate_args(
        spec, {"standard_value": "abc", "tested_value": 2.0}
    )
    assert not ok and "必须是数字" in reason


# ---------------------------------------------------------------- 采集


def test_collect_golden_returns_16_real_cases():
    samples = collect_golden()
    assert len(samples) == 16
    assert all(sample["source"] == "golden" for sample in samples)
    assert all(sample["tools"] for sample in samples)
    assert {sample["id"] for sample in samples} >= {"a01", "a16"}


def test_collect_golden_args_are_valid():
    specs = {item.name: item for item in load_tool_specs()}
    for sample in collect_golden():
        ok, reason = validate_args(specs[sample["tools"][0]], sample["args"])
        assert ok, f"{sample['id']}: {reason}"


def test_collect_mcp_audit_missing_file(tmp_path: Path):
    assert collect_mcp_audit(tmp_path / "not_exists.jsonl") == []


def test_collect_mcp_audit_empty_file(tmp_path: Path):
    path = tmp_path / "empty.jsonl"
    path.write_text("", encoding="utf-8")
    assert collect_mcp_audit(path) == []


def test_collect_mcp_audit_parses_call_records(tmp_path: Path):
    path = tmp_path / "audit.jsonl"
    rows = [
        {"tool": "calc_meter_error", "args": {"standard_value": 2.0, "tested_value": 2.003}},
        {"name": "web_search", "arguments": {"query": "今天天气"}},
        {"side": "client", "event": "connect_ok", "tools": ["a", "b"]},
    ]
    path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\nnot-json\n",
        encoding="utf-8",
    )
    samples = collect_mcp_audit(path)
    assert len(samples) == 2
    assert samples[0]["tools"] == ["calc_meter_error"]
    assert samples[1]["question"] == "今天天气"


def test_collect_traces_empty_db(tmp_path: Path):
    path = tmp_path / "trace.db"
    connection = sqlite3.connect(path)
    connection.execute(
        "CREATE TABLE traces (id INTEGER PRIMARY KEY, run_id TEXT, question TEXT, "
        "started_at TEXT, duration_ms INTEGER, spans_json TEXT, created_at REAL)"
    )
    connection.commit()
    connection.close()
    assert collect_traces(path) == []


def test_collect_traces_parses_spans(tmp_path: Path):
    path = tmp_path / "trace.db"
    connection = sqlite3.connect(path)
    connection.execute(
        "CREATE TABLE traces (id INTEGER PRIMARY KEY, run_id TEXT, question TEXT, "
        "started_at TEXT, duration_ms INTEGER, spans_json TEXT, created_at REAL)"
    )
    connection.execute(
        "INSERT INTO traces (question, spans_json) VALUES (?, ?)",
        ("电表 Err-08 怎么处理？", json.dumps([{"name": "search_fault_cases", "args": {"keyword": "Err-08"}}])),
    )
    connection.commit()
    connection.close()
    samples = collect_traces(path)
    assert len(samples) == 1
    assert samples[0]["tools"] == ["search_fault_cases"]
    assert samples[0]["args"] == {"keyword": "Err-08"}


def test_collect_all_dedup_keeps_golden(tmp_path: Path):
    audit = tmp_path / "audit.jsonl"
    audit.write_text(
        json.dumps(
            {"tool": "search_meter_kb", "args": {"question": "x"},
             "question": "0.5S 级电表在 Imax、cosφ=1 条件下的基本误差限是多少？"},
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    # 用空的 trace 库隔离环境（data/trace.db 可能被冒烟测试写入，不能作为断言前提）
    empty_trace = tmp_path / "trace.db"
    conn = sqlite3.connect(empty_trace)
    conn.execute(
        "CREATE TABLE traces (id INTEGER PRIMARY KEY, run_id TEXT, question TEXT,"
        " started_at REAL, duration_ms INTEGER, spans_json TEXT, created_at REAL)"
    )
    conn.commit()
    conn.close()
    samples, stats_result = collect_all(audit_path=audit, trace_db=empty_trace)
    assert len(samples) == 16
    assert stats_result["dropped"] == 1
    assert stats_result["golden"] == 16


# ---------------------------------------------------------------- 增强 / 质检


def test_augment_size_and_coverage():
    samples = augment(collect_golden(), seed=42)
    assert len(samples) >= 240
    tools = {tool for sample in samples for tool in sample["tools"]}
    assert tools == EXPECTED_TOOLS
    assert sum(1 for sample in samples if sample["synthetic"]) >= 240
    assert all(not sample["synthetic"] for sample in samples if sample["source"] == "golden")


def test_augment_is_deterministic():
    first = augment(collect_golden(), seed=42)
    second = augment(collect_golden(), seed=42)
    assert [item["question"] for item in first] == [item["question"] for item in second]


def test_augment_args_consistent_with_question():
    for sample in augment(collect_golden(), seed=42):
        if not sample["synthetic"]:
            continue
        tool, args, question = sample["tools"][0], sample["args"], sample["question"]
        if tool in ("check_protocol_frame", "parse_protocol_frame"):
            assert args["frame"] in question
        elif tool == "build_protocol_frame":
            assert args["address"] in question
            assert args["data_hex"] in question
        elif tool == "calc_meter_error":
            assert f"{args['standard_value']:g}" in question
            assert f"{args['tested_value']:g}" in question
        elif tool == "search_fault_cases":
            assert args["keyword"] in question
        elif tool == "load_skill":
            assert args["skill_id"] in question


def test_augment_passes_quality_check():
    samples = augment(collect_golden(), seed=42)
    assert check(samples) == []


def test_dedup_removes_duplicates():
    samples = [
        {"id": "1", "question": "电表 Err-08 怎么处理？"},
        {"id": "2", "question": "电表 Err-08 怎么处理"},
        {"id": "3", "question": "另一个问题"},
    ]
    kept, dropped = dedup(samples)
    assert [item["id"] for item in kept] == ["1", "3"]
    assert [item["id"] for item in dropped] == ["2"]
    assert normalize_question("A，b？") == "ab"


def test_split_is_stratified_by_tool():
    samples = augment(collect_golden(), seed=42)
    result = split(samples, seed=42)
    assert result["train"] and result["valid"] and result["test"]
    assert len(result["train"]) + len(result["valid"]) + len(result["test"]) == len(samples)
    for tool in EXPECTED_TOOLS:
        presence = result["report"]["toolPresence"][tool]
        assert presence["train"] > 0, tool
        assert presence["valid"] > 0, tool
        assert presence["test"] > 0, tool


def test_stats_reports_coverage():
    result = stats(augment(collect_golden(), seed=42))
    assert result["total"] >= 240
    assert result["toolCount"] == 12
    assert 0 < result["syntheticRatio"] <= 1
    assert result["maxLength"] > 0


# ---------------------------------------------------------------- 格式转换


def test_sharegpt_structure():
    sample = collect_golden()[0]
    row = to_sharegpt(sample)
    conversations = row["conversations"]
    assert [item["from"] for item in conversations] == ["system", "human", "gpt"]
    assert conversations[1]["value"] == sample["question"]
    call = json.loads(conversations[2]["value"])
    assert call["name"] == sample["tools"][0]
    assert call["arguments"] == sample["args"]
    assert "search_meter_kb" in conversations[0]["value"]
    assert "只输出一个工具调用 JSON" in conversations[0]["value"]


def test_dpo_fields_and_error_types():
    samples = augment(collect_golden(), seed=42)
    pairs = [to_dpo(sample) for sample in samples[:60]]
    assert all(set(pair) == {"prompt", "chosen", "rejected", "error_type"} for pair in pairs)
    assert {pair["error_type"] for pair in pairs} == {
        "wrong_tool",
        "missing_required",
        "wrong_type",
    }
    for pair in pairs:
        assert pair["chosen"] != pair["rejected"]
        chosen = json.loads(pair["chosen"])
        rejected = json.loads(pair["rejected"])
        assert chosen["name"]
        assert rejected["name"]
        if pair["error_type"] == "missing_required":
            spec = {item.name: item for item in load_tool_specs()}[chosen["name"]]
            assert not set(spec.required_params) <= set(rejected["arguments"])


# ---------------------------------------------------------------- 导出 / 评测


def test_export_llama_factory_files(tmp_path: Path):
    samples = augment(collect_golden(), seed=42)
    result = split(samples, seed=42)
    files = export_llama_factory(
        tmp_path, result["train"], result["valid"], result["test"]
    )
    for key in ("sft_train", "sft_valid", "sft_test", "dataset_info", "dpo_pairs", "tool_golden"):
        assert Path(files[key]).exists(), key
    info = json.loads(Path(files["dataset_info"]).read_text(encoding="utf-8"))
    assert info["meter_kb_tool_sft"]["formatting"] == "sharegpt"
    assert info["meter_kb_tool_sft"]["columns"]["conversations"] == "conversations"
    assert info["meter_kb_tool_sft"]["columns"]["system"] == "system"
    train_lines = Path(files["sft_train"]).read_text(encoding="utf-8").strip().splitlines()
    assert len(train_lines) == len(result["train"])
    golden_lines = Path(files["tool_golden"]).read_text(encoding="utf-8").strip().splitlines()
    assert len(golden_lines) == 16


def test_score_metrics_hand_computed():
    golds = [
        {"id": "1", "expected_tool": "a", "expected_args": {"x": 1}},
        {"id": "2", "expected_tool": "b", "expected_args": {"y": 2}},
        {"id": "3", "expected_tool": "a", "expected_args": {}},
    ]
    preds = [
        {"id": "1", "tool": "a", "args": {"x": 1}},
        {"id": "2", "tool": "a", "args": {"y": 2}},
        {"id": "3", "tool": "a", "args": {}},
    ]
    result = score(preds, golds)
    assert result["count"] == 3
    assert result["toolAccuracy"] == pytest.approx(round(2 / 3, 4))
    assert result["paramExact"] == pytest.approx(1.0)
    assert result["paramF1"] == pytest.approx(1.0)
    assert result["fullMatch"] == pytest.approx(round(2 / 3, 4))
    assert result["confusion"] == [{"gold": "b", "pred": "a", "count": 1}]


def test_write_and_load_preds(tmp_path: Path):
    path = write_preds(tmp_path / "preds.jsonl", [{"id": "1", "tool": "a", "args": {}}])
    assert load_preds(path) == [{"id": "1", "tool": "a", "args": {}}]
    assert load_preds(tmp_path / "missing.jsonl") == []


# ---------------------------------------------------------------- 轻量训练


def test_char_ngrams_counts():
    counts = char_ngrams("电表电表", n=(2,))
    assert counts["电表"] == 2
    assert counts["表电"] == 1


def test_vectorizer_shape_and_norm():
    texts = ["电表误差计算", "电表误差计算", "报文校验", "报文校验", "故障案例", "故障案例"]
    vocab, idf = build_vectorizer(texts, max_features=50)
    assert 0 < len(vocab) <= 50
    assert set(vocab) == set(idf)
    vectorizer = Vectorizer(vocab, idf)
    matrix = vectorizer.transform(texts)
    assert matrix.shape == (len(texts), len(vocab))
    norms = np.linalg.norm(matrix, axis=1)
    assert np.allclose(norms, 1.0)


def test_softmax_learns_separable_data():
    texts = []
    labels = []
    for index, token in enumerate(("aaaa", "zzzz", "mmmm")):
        for _ in range(8):
            texts.append(f"{token} {token} {token}")
            labels.append(index)
    vocab, idf = build_vectorizer(texts)
    vectorizer = Vectorizer(vocab, idf)
    matrix = vectorizer.transform(texts)
    model = SoftmaxRegressor(epochs=200, seed=42)
    model.fit(matrix, np.array(labels))
    accuracy = float((model.predict(matrix) == np.array(labels)).mean())
    assert accuracy > 0.9


def _tiny_dataset():
    tools = {
        "search_meter_kb": ["电表说明书参数", "知识库检索资料", "接线说明文档"],
        "calc_meter_error": ["标准表折算值误差", "被检表示值合格", "相对误差计算"],
        "web_search": ["今天天气新闻", "最新政策补贴", "人民币汇率走势"],
    }
    samples = []
    for tool, questions in tools.items():
        for index, question in enumerate(questions * 4):
            samples.append(
                {
                    "id": f"{tool}-{index}",
                    "question": question,
                    "tools": [tool],
                    "args": {},
                    "group": tool,
                    "synthetic": True,
                }
            )
    return samples


def test_train_and_eval_structure():
    samples = _tiny_dataset()
    result = train_and_eval(samples[:30], samples[30:])
    assert set(result) >= {
        "baseline",
        "tuned",
        "trainSize",
        "testSize",
        "epochs",
        "trainSeconds",
    }
    assert result["trainSize"] == 30
    assert result["testSize"] == 6
    assert result["tuned"]["toolAccuracy"] > result["baseline"]["toolAccuracy"]
    assert len(result["predictions"]["tuned"]) == 6


def test_train_and_eval_reproducible():
    samples = _tiny_dataset()
    first = train_and_eval(samples[:30], samples[30:], seed=42)
    second = train_and_eval(samples[:30], samples[30:], seed=42)
    for key in ("toolAccuracy", "paramF1", "fullMatch"):
        assert first["tuned"][key] == second["tuned"][key]
        assert first["baseline"][key] == second["baseline"][key]
