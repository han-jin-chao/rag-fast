"""失败归因模块（meter_kb.harness.attribution）单测。

覆盖：六类主因判定、检索目标不看生成、指标缺失记 unknown、
run 级聚合、Markdown 渲染与 CLI 落盘。
"""

from __future__ import annotations

import json
from pathlib import Path

from meter_kb.harness import attribution as attr


def _sample(**kwargs):
    """构造一条最小样本：metric 用 camelCase（与真实 run 文件一致）。"""
    sample = {
        "sample_id": kwargs.get("sid", "s1"),
        "question": "0.5S 级电表误差限是多少",
        "group": kwargs.get("group", "误差检定"),
        "output": {
            "answer": kwargs.get("answer", "答案是 0.2%"),
            "contexts": kwargs.get("contexts", ["上下文"]),
            "error": kwargs.get("error"),
            "extra": kwargs.get("extra", {}),
        },
        "metrics": kwargs.get("metrics", {}),
    }
    return sample


def test_infra_when_output_error():
    result = attr.attribute_sample(_sample(error="AttributeError: boom"), target="retrieval")
    assert result["stage"] == "infra"
    assert "boom" in result["evidence"]["error"]


def test_infra_when_degraded():
    sample = _sample(extra={"degrade_reason": "Milvus 连接超时"}, metrics={"hitAtK": 0.0})
    assert attr.attribute_sample(sample, target="retrieval")["stage"] == "infra"


def test_retrieval_miss_when_hit_zero():
    result = attr.attribute_sample(_sample(metrics={"hitAtK": 0.0}), target="retrieval")
    assert result["stage"] == "retrieval_miss"
    assert "hitAtK=0" in result["reasons"][0]


def test_ranking_when_mrr_low():
    result = attr.attribute_sample(
        _sample(metrics={"hitAtK": 1.0, "mrr": 0.25, "ndcgAtK": 0.9}), target="retrieval"
    )
    assert result["stage"] == "ranking"


def test_ranking_when_ndcg_low():
    result = attr.attribute_sample(
        _sample(metrics={"hitAtK": 1.0, "mrr": 0.9, "ndcgAtK": 0.2}), target="retrieval"
    )
    assert result["stage"] == "ranking"


def test_generation_when_answer_empty_on_rag_target():
    result = attr.attribute_sample(
        _sample(answer="", contexts=["有上下文"], metrics={"hitAtK": 1.0, "mrr": 1.0}),
        target="rag",
    )
    assert result["stage"] == "generation"


def test_retrieval_target_ignores_empty_answer():
    """检索目标本来就不产出答案，不能判成生成失败。"""
    result = attr.attribute_sample(
        _sample(answer="", contexts=["有上下文"], metrics={"hitAtK": 1.0, "mrr": 1.0}),
        target="retrieval",
    )
    assert result["stage"] == "pass"


def test_fidelity_when_hallucination_high():
    result = attr.attribute_sample(
        _sample(metrics={"hitAtK": 1.0, "mrr": 1.0, "hallucinationRate": 0.6}), target="rag"
    )
    assert result["stage"] == "fidelity"


def test_fidelity_when_citation_low():
    result = attr.attribute_sample(
        _sample(metrics={"hitAtK": 1.0, "mrr": 1.0, "citationAccuracy": 0.1}), target="rag"
    )
    assert result["stage"] == "fidelity"


def test_unknown_when_no_metrics():
    assert attr.attribute_sample(_sample(), target="retrieval")["stage"] == "unknown"


def test_snake_case_metrics_supported():
    result = attr.attribute_sample(_sample(metrics={"hit_at_k": 0.0}), target="retrieval")
    assert result["stage"] == "retrieval_miss"


def test_attribute_run_aggregates_and_renders(tmp_path: Path):
    run = {
        "experiment_id": "exp1",
        "name": "mini",
        "target": "retrieval",
        "dataset": "ds",
        "samples": [
            _sample(sid="a", metrics={"hitAtK": 0.0}),
            _sample(sid="b", metrics={"hitAtK": 1.0, "mrr": 0.1}),
            _sample(sid="c", metrics={"hitAtK": 1.0, "mrr": 1.0}),
        ],
    }
    report = attr.attribute_run(run)
    assert report["total"] == 3
    assert report["counts"]["retrieval_miss"] == 1
    assert report["counts"]["ranking"] == 1
    assert report["counts"]["pass"] == 1
    assert report["failed"] == 2

    markdown = attr.render_markdown(report)
    assert "失败归因报告" in markdown
    assert "retrieval_miss" in markdown

    summary = attr.summarize_many([report, report])
    assert summary["runs"] == 2
    assert summary["total"] == 6
    assert summary["counts"]["pass"] == 2


def test_cli_writes_json(tmp_path: Path):
    runs = tmp_path / "runs"
    runs.mkdir()
    (runs / "exp1.json").write_text(
        json.dumps(
            {
                "experiment_id": "exp1",
                "target": "retrieval",
                "samples": [_sample(metrics={"hitAtK": 0.0})],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    out = tmp_path / "attr.json"
    code = attr.main(["--run", "exp1", "--dir", str(runs), "--json-out", str(out)])
    assert code == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["experiment_id"] == "exp1"
    assert payload["counts"]["retrieval_miss"] == 1


def test_cli_missing_run_returns_1(tmp_path: Path):
    assert attr.main(["--run", "nope", "--dir", str(tmp_path)]) == 1