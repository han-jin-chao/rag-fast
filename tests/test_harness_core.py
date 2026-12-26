"""测试评测 Harness 核心包：registry / types / metrics / runner / report / gate。

所有落盘路径均通过 tmp_path 隔离，不触碰真实 data/ 目录；
自定义注册项使用测试专用名字（_test_ 前缀），避免污染内置注册表。
"""

from __future__ import annotations

import json

import pytest

harness = pytest.importorskip("meter_kb.harness")
from meter_kb.harness.gate import evaluate_regression
from meter_kb.harness.registry import registry
from meter_kb.harness.report import compare, render_markdown
from meter_kb.harness.runner import (
    list_results,
    load_result,
    run_experiment,
    save_result,
)
from meter_kb.harness.types import (
    ExperimentResult,
    HarnessSample,
    SampleResult,
    TargetOutput,
)


# --------------------------------------------------------------------------- #
# registry
# --------------------------------------------------------------------------- #
def test_registry_register_and_get_metric():
    name = "_test_harness_custom_metric"

    def fn(sample, output):
        return 0.5

    registry.register_metric(name, fn, description="测试自定义指标")
    assert registry.metric(name) is fn
    specs = registry.metrics()
    assert name in specs
    assert specs[name]["description"] == "测试自定义指标"


def test_registry_metric_unknown_raises_key_error():
    with pytest.raises(KeyError):
        registry.metric("_test_harness_not_registered_metric")


def test_registry_register_and_build_target():
    name = "_test_harness_custom_target"

    class FakeTarget:
        def __init__(self, tag: str = "default") -> None:
            self.tag = tag

        def run(self, sample):
            return TargetOutput(answer=sample.question)

    def factory(tag: str = "default"):
        return FakeTarget(tag)

    registry.register_target(name, factory, description="测试自定义目标")
    target = registry.build_target(name, tag="custom")
    assert isinstance(target, FakeTarget)
    assert target.tag == "custom"
    assert name in registry.targets()
    assert target.run(HarnessSample(id="s", question="问")).answer == "问"


def test_registry_build_target_unknown_raises_key_error():
    with pytest.raises(KeyError):
        registry.build_target("_test_harness_not_registered_target")


def test_registry_build_target_without_run_raises_type_error():
    name = "_test_harness_bad_target"
    registry.register_target(name, lambda **kwargs: object())
    with pytest.raises(TypeError):
        registry.build_target(name)


def test_registry_register_and_load_dataset():
    name = "_test_harness_custom_dataset"
    registry.register_dataset(
        name,
        lambda **kwargs: [
            {"id": "d1", "question": "问题一", "expectedAnswer": "答案一"},
            {"id": "d2", "question": "问题二"},
        ],
        description="测试自定义数据集",
    )
    samples = registry.load_dataset(name)
    assert [s.id for s in samples] == ["d1", "d2"]
    assert all(isinstance(s, HarnessSample) for s in samples)
    assert samples[0].expected_answer == "答案一"
    assert name in registry.datasets()


def test_registry_load_dataset_unknown_raises_key_error():
    with pytest.raises(KeyError):
        registry.load_dataset("_test_harness_not_registered_dataset")


def test_builtin_metrics_registered():
    for name in (
        "recallAtK",
        "mrr",
        "precisionAtK",
        "ndcgAtK",
        "hitAtK",
        "bleu",
        "rougeL",
        "citationAccuracy",
        "hallucinationRate",
    ):
        assert callable(registry.metric(name))


# --------------------------------------------------------------------------- #
# types
# --------------------------------------------------------------------------- #
def test_harness_sample_defaults():
    sample = HarnessSample(id="s1", question="电表如何校准？")
    assert sample.expected_answer == ""
    assert sample.expected_docs == []
    assert sample.group == ""
    assert sample.tags == []
    assert sample.difficulty == ""
    assert sample.metadata == {}

    # 默认容器字段互不共享
    other = HarnessSample(id="s2", question="q")
    sample.expected_docs.append("a.pdf")
    sample.metadata["k"] = 1
    assert other.expected_docs == []
    assert other.metadata == {}


def test_target_output_defaults():
    output = TargetOutput()
    assert output.answer == ""
    assert output.contexts == []
    assert output.ranked_docs == []
    assert output.tool_calls == []
    assert output.tokens == 0
    assert output.cost == 0.0
    assert output.latency_ms == 0.0
    assert output.error is None
    assert output.extra == {}


def test_experiment_result_to_dict_is_json_serializable():
    result = ExperimentResult(
        experiment_id="exp-1",
        name="序列化实验",
        target="retrieval",
        dataset="ds",
        metrics={"recallAtK": 1.0, "mrr": None},
        by_group={"组A": {"count": 1, "metrics": {"recallAtK": 1.0}}},
        samples=[
            SampleResult(
                sample_id="s1",
                question="问",
                group="组A",
                output=TargetOutput(
                    answer="答",
                    contexts=["上下文"],
                    ranked_docs=[{"fileName": "a.pdf", "score": 0.9}],
                    tokens=10,
                    latency_ms=12.5,
                ),
                metrics={"recallAtK": 1.0, "mrr": None},
            )
        ],
    )
    data = result.to_dict()
    text = json.dumps(data, ensure_ascii=False)
    assert "序列化实验" in text
    assert data["metrics"]["recallAtK"] == 1.0
    assert data["samples"][0]["output"]["ranked_docs"][0]["fileName"] == "a.pdf"
    restored = ExperimentResult.from_dict(json.loads(text))
    assert restored.to_dict() == data


# --------------------------------------------------------------------------- #
# metrics
# --------------------------------------------------------------------------- #
def test_retrieval_metrics_hit_at_first_rank():
    sample = HarnessSample(id="s", question="q", expected_docs=["a.pdf"])
    output = TargetOutput(ranked_docs=[{"fileName": "a.pdf", "score": 0.9}])
    assert registry.metric("recallAtK")(sample, output) == 1.0
    assert registry.metric("mrr")(sample, output) == 1.0
    assert registry.metric("precisionAtK")(sample, output) == pytest.approx(0.2)
    assert registry.metric("ndcgAtK")(sample, output) == 1.0
    assert registry.metric("hitAtK")(sample, output) == 1.0


def test_retrieval_metrics_hit_at_second_rank():
    sample = HarnessSample(id="s", question="q", expected_docs=["a.pdf"])
    output = TargetOutput(
        ranked_docs=[
            {"fileName": "b.pdf", "score": 1.0},
            {"fileName": "A.PDF", "score": 0.8},
        ]
    )
    assert registry.metric("recallAtK")(sample, output) == 1.0
    assert registry.metric("mrr")(sample, output) == 0.5
    assert registry.metric("precisionAtK")(sample, output) == pytest.approx(0.2)
    assert registry.metric("ndcgAtK")(sample, output) == pytest.approx(0.6309)
    assert registry.metric("hitAtK")(sample, output) == 1.0


def test_retrieval_metrics_miss():
    sample = HarnessSample(id="s", question="q", expected_docs=["a.pdf"])
    output = TargetOutput(ranked_docs=[{"fileName": "z.pdf", "score": 1.0}])
    for name in ("recallAtK", "mrr", "precisionAtK", "ndcgAtK", "hitAtK"):
        assert registry.metric(name)(sample, output) == 0.0


def test_retrieval_metrics_k_override_via_metadata():
    sample = HarnessSample(
        id="s", question="q", expected_docs=["a.pdf"], metadata={"k": 1}
    )
    output = TargetOutput(ranked_docs=[{"fileName": "a.pdf", "score": 1.0}])
    assert registry.metric("precisionAtK")(sample, output) == 1.0
    assert registry.metric("ndcgAtK")(sample, output) == 1.0


def test_retrieval_metrics_empty_expected_docs_return_none():
    sample = HarnessSample(id="s", question="q")
    output = TargetOutput(ranked_docs=[{"fileName": "a.pdf", "score": 1.0}])
    for name in ("recallAtK", "mrr", "precisionAtK", "ndcgAtK", "hitAtK"):
        assert registry.metric(name)(sample, output) is None


def test_generation_metrics_identical_and_empty():
    sample = HarnessSample(
        id="s", question="q", expected_answer="电表需要定期校准"
    )
    identical = TargetOutput(answer="电表需要定期校准")
    assert registry.metric("bleu")(sample, identical) == 1.0
    assert registry.metric("rougeL")(sample, identical) == 1.0

    partial = TargetOutput(answer="电表需要定期检定")
    assert 0.0 < registry.metric("bleu")(sample, partial) < 1.0
    assert 0.0 < registry.metric("rougeL")(sample, partial) < 1.0

    # 期望答案为空或回答为空 → None
    assert registry.metric("bleu")(HarnessSample(id="e", question="q"), identical) is None
    assert registry.metric("rougeL")(HarnessSample(id="e", question="q"), identical) is None
    assert registry.metric("bleu")(sample, TargetOutput()) is None
    assert registry.metric("rougeL")(sample, TargetOutput()) is None


def test_citation_metrics_supported_and_unsupported():
    sample = HarnessSample(id="s", question="q")
    supported = TargetOutput(
        answer="电表需要定期校准。", contexts=["电表需要定期校准。"]
    )
    assert registry.metric("citationAccuracy")(sample, supported) == 1.0
    assert registry.metric("hallucinationRate")(sample, supported) == 0.0

    unsupported = TargetOutput(
        answer="天气晴朗。", contexts=["电表需要定期校准。"]
    )
    assert registry.metric("citationAccuracy")(sample, unsupported) == 0.0
    assert registry.metric("hallucinationRate")(sample, unsupported) == 1.0

    # 回答为空 → None
    empty = TargetOutput(answer="", contexts=["电表需要定期校准。"])
    assert registry.metric("citationAccuracy")(sample, empty) is None
    assert registry.metric("hallucinationRate")(sample, empty) is None


# --------------------------------------------------------------------------- #
# runner
# --------------------------------------------------------------------------- #
class _EchoTarget:
    """假目标：固定把样本期望内容当作输出返回。"""

    def __init__(self, prefix: str = "") -> None:
        self.prefix = prefix

    def run(self, sample: HarnessSample) -> TargetOutput:
        return TargetOutput(
            answer=sample.expected_answer,
            contexts=[sample.expected_answer] if sample.expected_answer else [],
            ranked_docs=[{"fileName": d, "score": 1.0} for d in sample.expected_docs],
        )


def _register_fake_plugins():
    target_name = "_test_harness_echo_target"
    dataset_name = "_test_harness_fake_dataset"
    registry.register_target(target_name, lambda **kwargs: _EchoTarget(**kwargs))

    def loader(**kwargs):
        return [
            HarnessSample(
                id="s1",
                question="问题一",
                expected_answer="电表需要定期校准。",
                expected_docs=["a.pdf"],
                group="G1",
            ),
            HarnessSample(
                id="s2",
                question="问题二",
                expected_answer="报文帧结构见规约。",
                expected_docs=["b.pdf"],
                group="G2",
            ),
        ]

    registry.register_dataset(dataset_name, loader)
    return target_name, dataset_name


def test_run_experiment_aggregates_metrics_groups_and_samples():
    target_name, dataset_name = _register_fake_plugins()
    result = run_experiment(
        name="假实验",
        target_name=target_name,
        dataset_name=dataset_name,
        metric_names=["recallAtK", "mrr", "bleu", "rougeL"],
        concurrency=2,
    )
    assert isinstance(result, ExperimentResult)
    assert result.name == "假实验"
    assert result.target == target_name
    assert result.dataset == dataset_name
    assert len(result.samples) == 2
    assert {s.sample_id for s in result.samples} == {"s1", "s2"}

    # 假目标完美复现期望内容，所有指标应为 1.0
    assert result.metrics["recallAtK"] == 1.0
    assert result.metrics["mrr"] == 1.0
    assert result.metrics["bleu"] == 1.0
    assert result.metrics["rougeL"] == 1.0

    # by_group 按分组聚合
    assert set(result.by_group) == {"G1", "G2"}
    for group in ("G1", "G2"):
        entry = result.by_group[group]
        assert entry["count"] == 1
        assert entry["metrics"]["recallAtK"] == 1.0
        assert entry["metrics"]["mrr"] == 1.0


def test_save_load_list_result_round_trip(tmp_path):
    target_name, dataset_name = _register_fake_plugins()
    result = run_experiment(
        name="持久化实验",
        target_name=target_name,
        dataset_name=dataset_name,
        metric_names=["recallAtK", "mrr"],
        concurrency=1,
    )
    path = save_result(result, dir=tmp_path)
    assert path.exists()
    assert path.parent == tmp_path

    items = list_results(dir=tmp_path)
    assert len(items) == 1
    assert items[0]["experiment_id"] == result.experiment_id
    assert items[0]["name"] == "持久化实验"
    assert items[0]["sample_count"] == 2

    loaded = load_result(result.experiment_id, dir=tmp_path)
    assert isinstance(loaded, ExperimentResult)
    assert loaded.to_dict() == result.to_dict()

    # 也支持直接传结果文件路径
    loaded_by_path = load_result(str(path), dir=tmp_path)
    assert loaded_by_path.experiment_id == result.experiment_id


# --------------------------------------------------------------------------- #
# report
# --------------------------------------------------------------------------- #
def test_render_markdown_contains_metric_names_and_groups():
    target_name, dataset_name = _register_fake_plugins()
    result = run_experiment(
        name="报告实验",
        target_name=target_name,
        dataset_name=dataset_name,
        metric_names=["recallAtK", "mrr"],
        concurrency=1,
    )
    md = render_markdown(result)
    assert "报告实验" in md
    assert "recallAtK" in md
    assert "mrr" in md
    assert "G1" in md and "G2" in md
    assert "指标" in md


def test_compare_two_experiments():
    first = ExperimentResult(
        experiment_id="exp-a",
        name="实验A",
        target="retrieval",
        dataset="ds",
        metrics={"recallAtK": 0.8, "mrr": 0.7},
    )
    second = ExperimentResult(
        experiment_id="exp-b",
        name="实验B",
        target="rag",
        dataset="ds",
        metrics={"recallAtK": 0.9, "mrr": 0.75},
    )
    text = compare([first, second])
    assert "实验对比" in text
    assert "实验A" in text and "实验B" in text
    assert "recallAtK" in text and "mrr" in text
    assert "0.8000" in text and "0.9000" in text


# --------------------------------------------------------------------------- #
# gate
# --------------------------------------------------------------------------- #
def test_evaluate_regression_passed():
    baseline = {"metrics": {"recallAtK": 0.9, "mrr": 0.8, "hallucinationRate": 0.1}}
    current = {"metrics": {"recallAtK": 0.88, "mrr": 0.79, "hallucinationRate": 0.12}}
    rules = {
        "min": {"recallAtK": 0.8},
        "max": {"hallucinationRate": 0.2},
        "max_drop": {"recallAtK": 0.05, "mrr": 0.05},
    }
    outcome = evaluate_regression(current, baseline, rules)
    assert outcome["passed"] is True
    assert outcome["violations"] == []
    assert outcome["score"] == 1.0


def test_evaluate_regression_violations():
    baseline = ExperimentResult(
        metrics={"recallAtK": 0.9, "mrr": 0.8, "hallucinationRate": 0.1}
    )
    current = ExperimentResult(
        metrics={"recallAtK": 0.5, "mrr": 0.4, "hallucinationRate": 0.6}
    )
    rules = {
        "min": {"recallAtK": 0.8},
        "max": {"hallucinationRate": 0.2},
        "max_drop": {"recallAtK": 0.05, "mrr": 0.05},
    }
    outcome = evaluate_regression(current, baseline, rules)
    assert outcome["passed"] is False
    assert outcome["score"] < 1.0
    violated = {(v["rule"], v["metric"]) for v in outcome["violations"]}
    assert ("min", "recallAtK") in violated
    assert ("max", "hallucinationRate") in violated
    assert ("max_drop", "recallAtK") in violated
    assert ("max_drop", "mrr") in violated
    assert all(v["message"] for v in outcome["violations"])


# --------------------------------------------------------------------------- #
# 数据集 expectedDocs 与语料漂移审计
# --------------------------------------------------------------------------- #
def _sample(sid: str, docs: list[str]):
    from meter_kb.harness.types import HarnessSample

    return HarnessSample(id=sid, question="q", expected_docs=list(docs))


def test_audit_expected_docs_detects_missing(tmp_path):
    from meter_kb.harness.datasets import audit_expected_docs

    docs = tmp_path / "docs"
    (docs / "sub").mkdir(parents=True)
    (docs / "存在.md").write_text("正文", encoding="utf-8")
    (docs / "sub" / "子目录.md").write_text("正文", encoding="utf-8")

    audit = audit_expected_docs(
        [
            _sample("c1", ["存在.md"]),
            _sample("c2", ["不存在.pdf"]),
            _sample("c3", []),
            _sample("c4", ["sub/子目录.md"]),
        ],
        docs_dir=docs,
    )
    assert audit["checked"] == 4
    assert audit["missing"] == {"c2": ["不存在.pdf"]}
    assert audit["docs_dir"] == str(docs)


def test_audit_expected_docs_missing_dir_is_not_error(tmp_path):
    """语料目录不存在属于环境问题，不该被当成数据缺失上报。"""
    from meter_kb.harness.datasets import audit_expected_docs

    audit = audit_expected_docs([_sample("c1", ["x.md"])], docs_dir=tmp_path / "nope")
    assert audit == {"checked": 0, "missing": {}, "docs_dir": None}
