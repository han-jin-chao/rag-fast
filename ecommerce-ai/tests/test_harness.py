"""ecom_kb.harness 测试（项目B ecommerce-ai）。

覆盖：4 个检索指标（recall / precision / mrr / ndcg）、引用准确率、幻觉率、
资源指标（latency / token）、门禁三类规则、数据集加载校验（JSON / JSONL / 缺字段报错）、
执行器端到端、报告生成、CLI 子命令与退出码。

全程离线：runner 通过 ctx 注入假 retriever，不依赖向量服务与 LLM。
"""

from __future__ import annotations

import json

import pytest

from ecom_kb.harness import (
    evaluate_regression,
    get_metric,
    list_metrics,
    list_targets,
    load_dataset,
    run,
    write_markdown,
)
from ecom_kb.harness import cli as cli_mod


def _write_dataset(path, cases: list[dict]) -> str:
    path.write_text(json.dumps({"cases": cases}, ensure_ascii=False), encoding="utf-8")
    return str(path)


def _fake_retriever(question: str, k: int) -> list[dict]:
    return [
        {"file_name": "产品参数对照表.md", "text": "三相智能电能表 DTZ1352 精度 0.2S 级。", "score": 1.0},
        {"file_name": "报价与交期政策.md", "text": "标准交期 15 个工作日。", "score": 0.5},
    ][: max(int(k), 0)]


# ---------------------------- 检索指标 ---------------------------- #
def test_recall_at_k():
    fn = get_metric("recall_at_k")
    pred = {"docs": ["a.md", "b.md", "c.md"]}
    gold = {"expected_docs": ["b.md", "d.md"]}
    assert fn(pred, gold, k=2) == 0.5
    assert fn(pred, gold, k=3) == 0.5
    assert fn(pred, {"expected_docs": []}, k=2) == 0.0


def test_precision_at_k():
    fn = get_metric("precision_at_k")
    pred = {"docs": ["a.md", "b.md", "c.md"]}
    gold = {"expected_docs": ["b.md", "d.md"]}
    assert fn(pred, gold, k=2) == 0.5
    assert fn(pred, gold, k=0) == 0.0


def test_mrr():
    fn = get_metric("mrr")
    pred = {"docs": ["a.md", "b.md", "c.md"]}
    assert fn(pred, {"expected_docs": ["b.md"]}, k=3) == 0.5
    assert fn(pred, {"expected_docs": ["a.md"]}, k=3) == 1.0
    assert fn(pred, {"expected_docs": ["z.md"]}, k=3) == 0.0


def test_ndcg_at_k():
    fn = get_metric("ndcg_at_k")
    gold = {"expected_docs": ["b.md", "d.md"]}
    # 理想排序 → 1.0
    assert fn({"docs": ["b.md", "d.md"]}, gold, k=2) == 1.0
    # 命中在第 2 位 → DCG/IDCG = 0.6309 / 1.6309 ≈ 0.3869
    assert fn({"docs": ["a.md", "b.md"]}, gold, k=2) == pytest.approx(0.3869, abs=1e-3)


# ---------------------------- 生成指标 ---------------------------- #
def test_citation_accuracy():
    fn = get_metric("citation_accuracy")
    pred = {
        "answer": "DTZ1352 是三相智能电能表。",
        "contexts": ["DTZ1352 是三相智能电能表，精度 0.2S 级。"],
    }
    assert fn(pred) == 1.0
    assert fn({"answer": "该商品支持货到付款。", "contexts": ["DTZ1352 三相电能表。"]}) == 0.0
    assert fn({"answer": "", "contexts": ["任意"]}) == 0.0
    assert fn({"answer": "有答案", "contexts": []}) == 0.0


def test_hallucination_rate():
    fn = get_metric("hallucination_rate")
    supported = {
        "answer": "DTZ1352 是三相智能电能表。",
        "contexts": ["DTZ1352 是三相智能电能表，精度 0.2S 级。"],
    }
    assert fn(supported) == 0.0
    unsupported = {"answer": "该商品支持货到付款。", "contexts": ["DTZ1352 三相电能表。"]}
    assert fn(unsupported) == 1.0


# ---------------------------- 资源指标 ---------------------------- #
def test_latency_and_token_metrics():
    assert get_metric("latency_ms")({"latency_ms": 123.4}) == 123.4
    assert get_metric("latency_ms")({}) == 0.0
    assert get_metric("token_count")({"tokens": 42}) == 42.0
    assert get_metric("token_count")({"tokens": "bad"}) == 0.0


# ---------------------------- 门禁 ---------------------------- #
def test_gate_min_rule():
    rules = [{"metric": "recall_at_k", "min": 0.5}]
    failed = evaluate_regression({"recall_at_k": 0.4}, rules)
    assert failed["passed"] is False
    assert len(failed["violations"]) == 1
    assert failed["violations"][0]["rule"] == "min"

    passed = evaluate_regression({"recall_at_k": 0.6}, rules)
    assert passed["passed"] is True
    assert passed["violations"] == []
    assert passed["score"] == 1.0

    missing = evaluate_regression({}, rules)
    assert missing["passed"] is False


def test_gate_max_rule():
    rules = [{"metric": "hallucination_rate", "max": 0.1}]
    assert evaluate_regression({"hallucination_rate": 0.2}, rules)["passed"] is False
    assert evaluate_regression({"hallucination_rate": 0.05}, rules)["passed"] is True


def test_gate_max_drop_rule():
    rules = [{"metric": "mrr", "max_drop": 0.05}]
    baseline = {"mrr": 0.8}
    assert evaluate_regression({"mrr": 0.7}, rules, baseline)["passed"] is False
    assert evaluate_regression({"mrr": 0.78}, rules, baseline)["passed"] is True
    # 无基线值时该规则跳过
    assert evaluate_regression({"mrr": 0.1}, rules, None)["passed"] is True


# ---------------------------- 数据集 ---------------------------- #
def test_load_dataset_json_and_validation(tmp_path):
    path = tmp_path / "ds.json"
    _write_dataset(
        path,
        [
            {"id": "c1", "question": "DTZ1352 精度等级？", "expected_docs": ["产品参数对照表.md"]},
            {"id": "c2", "question": "交期多久？", "expected_docs": ["报价与交期政策.md"], "group": "policy"},
        ],
    )
    cases = load_dataset(path)
    assert len(cases) == 2
    assert cases[0].id == "c1"
    assert cases[0].expected_docs == ["产品参数对照表.md"]
    assert cases[1].group == "policy"

    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"cases": [{"id": "x", "question": "q"}]}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_dataset(bad)

    with pytest.raises(FileNotFoundError):
        load_dataset(tmp_path / "missing.json")


def test_load_dataset_jsonl(tmp_path):
    path = tmp_path / "ds.jsonl"
    lines = [
        json.dumps({"id": "j1", "question": "q1", "expected_docs": ["a.md"]}, ensure_ascii=False),
        json.dumps({"id": "j2", "question": "q2", "expected_docs": ["b.md"]}, ensure_ascii=False),
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    cases = load_dataset(path)
    assert [c.id for c in cases] == ["j1", "j2"]


# ---------------------------- 执行器 ---------------------------- #
def test_runner_end_to_end(tmp_path):
    path = tmp_path / "ds.json"
    _write_dataset(
        path,
        [
            {
                "id": "c1",
                "question": "DTZ1352 精度等级",
                "expected_docs": ["产品参数对照表.md"],
                "expected_answer": "0.2S 级",
                "group": "spec",
            },
            {
                "id": "c2",
                "question": "标准交期多久",
                "expected_docs": ["产品参数对照表.md"],
                "expected_answer": "15 个工作日",
                "group": "policy",
            },
        ],
    )
    result = run(str(path), "retrieval", ["recall_at_k", "mrr"], concurrency=2, ctx={"retriever": _fake_retriever})
    assert result["case_count"] == 2
    assert result["error_count"] == 0
    assert result["concurrency"] == 2
    assert len(result["results"]) == 2
    assert result["metrics"]["recall_at_k"] == 1.0
    assert result["metrics"]["mrr"] == 1.0
    assert set(result["by_group"]) == {"spec", "policy"}
    assert result["results"][0]["case_id"] == "c1"


def test_runner_rag_target_without_ctx(tmp_path):
    """未注入 retriever 时降级本地召回，不抛异常。"""
    path = tmp_path / "ds.json"
    _write_dataset(
        path,
        [{"id": "c1", "question": "三相智能电能表", "expected_docs": ["产品参数对照表.md"]}],
    )
    result = run(str(path), "rag", ["recall_at_k", "citation_accuracy"], concurrency=1)
    assert result["case_count"] == 1
    assert result["target"] == "rag"
    assert "recall_at_k" in result["metrics"]


# ---------------------------- 报告 ---------------------------- #
def test_write_markdown(tmp_path):
    path = tmp_path / "ds.json"
    _write_dataset(
        path,
        [{"id": "c1", "question": "q", "expected_docs": ["产品参数对照表.md"]}],
    )
    result = run(str(path), "retrieval", ["recall_at_k"], ctx={"retriever": _fake_retriever})
    result["passed"] = False
    result["violations"] = evaluate_regression(
        result["metrics"], [{"metric": "recall_at_k", "min": 1.5}]
    )["violations"]

    out = tmp_path / "report.md"
    written = write_markdown(result, out)
    assert written == out
    text = out.read_text(encoding="utf-8")
    assert "评测报告" in text
    assert "recall_at_k" in text
    assert "门禁违规明细" in text
    assert "低于下限" in text


# ---------------------------- CLI ---------------------------- #
def test_cli_subcommands_and_exit_codes(tmp_path):
    assert cli_mod.main(["list-metrics"]) == 0
    assert cli_mod.main(["list-targets"]) == 0
    assert "recall_at_k" in [m["name"] for m in list_metrics()]
    assert {"retrieval", "rag", "agent"} <= {t["name"] for t in list_targets()}

    metrics_file = tmp_path / "m.json"
    metrics_file.write_text(json.dumps({"recall_at_k": 0.4}), encoding="utf-8")
    rules_fail = tmp_path / "rf.json"
    rules_fail.write_text(json.dumps([{"metric": "recall_at_k", "min": 0.5}]), encoding="utf-8")
    rules_pass = tmp_path / "rp.json"
    rules_pass.write_text(json.dumps([{"metric": "recall_at_k", "min": 0.1}]), encoding="utf-8")

    assert cli_mod.main(["gate", "--metrics", str(metrics_file), "--rules", str(rules_fail)]) == 1
    assert cli_mod.main(["gate", "--metrics", str(metrics_file), "--rules", str(rules_pass)]) == 0

    left = tmp_path / "a.json"
    left.write_text(json.dumps({"target": "retrieval", "dataset": "d", "metrics": {"recall_at_k": 0.5}}), encoding="utf-8")
    right = tmp_path / "b.json"
    right.write_text(json.dumps({"target": "retrieval", "dataset": "d", "metrics": {"recall_at_k": 0.6}}), encoding="utf-8")
    assert cli_mod.main(["compare", "--a", str(left), "--b", str(right)]) == 0

    with pytest.raises(SystemExit) as exc:
        cli_mod.main([])
    assert exc.value.code == 2
