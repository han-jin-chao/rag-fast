"""测试 ragas_eval.dataset 的数据集模型、JSON 持久化与样本转换。

覆盖 EvalCase/EvalDataset 默认值、save/load 往返、camelCase 兼容、
slugify、to_ragas_samples、cases_from_dataset、dataset_from_cases，
以及损坏文件、缺失字段、版本选择与排序等边界。
"""

import json

from meter_kb.ragas_eval import dataset as ds_mod
from meter_kb.ragas_eval.dataset import (
    EvalCase,
    EvalDataset,
    cases_from_dataset,
    dataset_from_cases,
    list_datasets,
    load_dataset,
    load_dataset_by_id,
    save_dataset,
    slugify,
    to_ragas_samples,
)


def test_eval_case_defaults():
    case = EvalCase(id="c1", group="g", question="q")
    assert case.expected_answer == ""
    assert case.expected_docs == []
    assert case.tags == []
    assert case.difficulty == "normal"
    assert case.notes == ""


def test_eval_dataset_defaults():
    ds = EvalDataset(id="d", name="n", version="1.0")
    assert ds.description == ""
    assert ds.created_at == ""
    assert ds.updated_at == ""
    assert ds.cases == []


def test_save_and_load_roundtrip(tmp_path, sample_dataset):
    path = tmp_path / "ds.json"
    saved = save_dataset(sample_dataset, path)
    assert saved == path
    assert path.exists()
    assert sample_dataset.created_at
    assert sample_dataset.updated_at

    loaded = load_dataset(path)
    assert loaded.id == sample_dataset.id
    assert loaded.name == sample_dataset.name
    assert loaded.version == sample_dataset.version
    assert [c.id for c in loaded.cases] == ["case-1", "case-2"]
    assert loaded.cases[0].expected_docs == ["规程.pdf"]
    assert loaded.cases[1].difficulty == "hard"


def test_save_default_path_uses_dataset_dir(tmp_path, monkeypatch, sample_dataset):
    target = tmp_path / "datasets"
    monkeypatch.setattr(ds_mod, "EVAL_DATASET_DIR", target)
    saved = save_dataset(sample_dataset)
    assert saved == target / f"{sample_dataset.id}.v{sample_dataset.version}.json"
    assert saved.exists()


def test_load_missing_id_falls_back_to_stem(tmp_path):
    path = tmp_path / "my-dataset.json"
    path.write_text(json.dumps({"name": "无 id", "cases": []}), encoding="utf-8")
    loaded = load_dataset(path)
    assert loaded.id == "my-dataset"
    assert loaded.version == "1.0"


def test_load_camel_case_and_missing_fields(tmp_path):
    path = tmp_path / "camel.json"
    payload = {
        "id": "camel",
        "name": "Camel",
        "version": "2.0",
        "createdAt": "2024-01-01T00:00:00+00:00",
        "updatedAt": "2024-02-01T00:00:00+00:00",
        "cases": [
            {
                "id": "x",
                "group": "g",
                "question": "q",
                "expectedAnswer": "a",
                "expectedDocs": ["d.pdf"],
                "tags": ["t"],
                "difficulty": "easy",
                "notes": "n",
            },
            {"id": "y"},
            "not-a-dict",
            None,
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    loaded = load_dataset(path)
    assert loaded.created_at == "2024-01-01T00:00:00+00:00"
    assert loaded.updated_at == "2024-02-01T00:00:00+00:00"
    assert len(loaded.cases) == 2
    assert loaded.cases[0].expected_answer == "a"
    assert loaded.cases[0].expected_docs == ["d.pdf"]
    assert loaded.cases[0].difficulty == "easy"
    # 缺失字段走默认值
    assert loaded.cases[1].group == "通用"
    assert loaded.cases[1].question == ""
    assert loaded.cases[1].difficulty == "normal"


def test_slugify_preserves_cjk_alnum_and_folds_others():
    assert slugify("电表 规程 2024") == "电表_规程_2024"
    assert slugify("DL/T 645-2007") == "DL_T_645_2007"
    assert slugify("  ") == "dataset"
    assert slugify("") == "dataset"
    assert slugify("!!!") == "dataset"


def test_to_ragas_samples_structure(sample_dataset):
    samples = to_ragas_samples(sample_dataset)
    assert len(samples) == 2
    first = samples[0]
    assert first["user_input"] == "电表如何校准？"
    assert first["reference"] == "按规程要求定期校准。"
    assert first["reference_contexts"] == []
    assert first["retrieved_contexts"] == []
    assert first["response"] == ""


def test_cases_from_dataset_uses_camel_case_and_copies_lists(sample_dataset):
    cases = cases_from_dataset(sample_dataset)
    assert cases[0]["expectedAnswer"] == "按规程要求定期校准。"
    assert cases[0]["expectedDocs"] == ["规程.pdf"]
    assert "expected_answer" not in cases[0]
    # 返回的列表是副本，修改不影响原对象
    cases[0]["expectedDocs"].append("other.pdf")
    assert sample_dataset.cases[0].expected_docs == ["规程.pdf"]


def test_dataset_from_cases_generates_stable_id_and_skips_bad_rows():
    rows = [
        {"id": "1", "group": "g", "question": "q1", "expectedAnswer": "a1"},
        {"id": "2", "question": "q2"},
        "bad",
    ]
    ds1 = dataset_from_cases(rows, name="测试集")
    ds2 = dataset_from_cases(rows, name="测试集")
    assert ds1.id == ds2.id
    assert len(ds1.id) == 12
    assert len(ds1.cases) == 2
    assert ds1.cases[0].expected_answer == "a1"
    assert ds1.version == "1.0"

    explicit = dataset_from_cases(
        rows, name="测试集", dataset_id="fixed", version="3.0"
    )
    assert explicit.id == "fixed"
    assert explicit.version == "3.0"


def test_list_datasets_empty_and_skips_corrupt(tmp_path, monkeypatch):
    target = tmp_path / "datasets"
    target.mkdir()
    monkeypatch.setattr(ds_mod, "EVAL_DATASET_DIR", target)

    assert list_datasets() == []

    (target / "broken.json").write_text("{not json", encoding="utf-8")
    (target / "good.json").write_text(
        json.dumps(
            {
                "id": "good",
                "name": "Good",
                "version": "1.0",
                "updated_at": "2024-05-01T00:00",
                "cases": [{"id": "1", "question": "q"}],
            }
        ),
        encoding="utf-8",
    )
    items = list_datasets()
    assert len(items) == 1
    assert items[0]["id"] == "good"
    assert items[0]["caseCount"] == 1


def test_list_datasets_sorted_newest_first(tmp_path, monkeypatch):
    target = tmp_path / "datasets"
    target.mkdir()
    monkeypatch.setattr(ds_mod, "EVAL_DATASET_DIR", target)

    def _write(name, updated):
        (target / f"{name}.json").write_text(
            json.dumps(
                {
                    "id": name,
                    "name": name,
                    "version": "1.0",
                    "updated_at": updated,
                    "cases": [],
                }
            ),
            encoding="utf-8",
        )

    _write("old", "2024-01-01")
    _write("new", "2025-01-01")
    assert [item["id"] for item in list_datasets()] == ["new", "old"]


def test_load_dataset_by_id_version_and_latest(tmp_path, monkeypatch):
    target = tmp_path / "datasets"
    target.mkdir()
    monkeypatch.setattr(ds_mod, "EVAL_DATASET_DIR", target)

    def _write(version, updated):
        (target / f"demo.v{version}.json").write_text(
            json.dumps(
                {
                    "id": "demo",
                    "name": "Demo",
                    "version": version,
                    "updated_at": updated,
                    "cases": [{"id": version, "question": "q"}],
                }
            ),
            encoding="utf-8",
        )

    _write("1.0", "2024-01-01")
    _write("2.0", "2025-01-01")

    assert load_dataset_by_id("demo", "1.0").cases[0].id == "1.0"
    assert load_dataset_by_id("demo").cases[0].id == "2.0"
    assert load_dataset_by_id("missing") is None
    assert load_dataset_by_id("demo", "9.9") is None


def test_load_dataset_by_id_missing_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(ds_mod, "EVAL_DATASET_DIR", tmp_path / "nope")
    assert load_dataset_by_id("demo") is None