"""测试 ragas_eval.store 的评测历史持久化（sqlite，tmp_path 隔离）。

覆盖 save_run/get_run/list_runs/compare_runs/latest_run/upsert_dataset_meta，
以及重复写入、缺失 run、空对比等边界。
"""

import sqlite3

from meter_kb.ragas_eval.store import (
    compare_runs,
    get_run,
    latest_run,
    list_runs,
    save_run,
    upsert_dataset_meta,
)


def _run(run_id="r1", dataset_id="ds1", created_at="2024-01-01T00:00", avg=None, cases=None):
    cases = cases or []
    return {
        "runId": run_id,
        "dataset": {
            "id": dataset_id,
            "name": "数据集",
            "version": "1.0",
            "caseCount": len(cases),
        },
        "mode": "deep",
        "k": 5,
        "ragasVersion": "0.4.4",
        "createdAt": created_at,
        "durationMs": 123,
        "summary": {"passed": 1, "passRate": 0.5, "avg": avg or {}},
        "gate": {"passed": True, "score": 1.0},
        "cases": cases,
    }


def test_save_and_get_run_roundtrip(history_db):
    run = _run(
        avg={"faithfulness": 0.8},
        cases=[
            {
                "id": "c1",
                "group": "g",
                "passed": True,
                "latencyMs": 10,
                "scores": {"faithfulness": 1.0},
            },
            {
                "id": "c2",
                "group": "g",
                "passed": False,
                "latencyMs": 20,
                "scores": {},
                "errorMsg": "boom",
            },
        ],
    )
    run_id = save_run(run)
    assert run_id == "r1"

    loaded = get_run(run_id)
    assert loaded["runId"] == "r1"
    assert loaded["dataset"] == {"id": "ds1", "name": "数据集", "version": "1.0"}
    assert loaded["mode"] == "deep"
    assert loaded["k"] == 5
    assert loaded["summary"]["avg"] == {"faithfulness": 0.8}
    assert loaded["gate"] == {"passed": True, "score": 1.0}
    assert loaded["caseCount"] == 2
    assert loaded["durationMs"] == 123
    assert len(loaded["cases"]) == 2
    assert loaded["cases"][0]["passed"] is True
    assert loaded["cases"][0]["scores"] == {"faithfulness": 1.0}
    assert loaded["cases"][1]["passed"] is False
    assert loaded["cases"][1]["errorMsg"] == "boom"


def test_save_run_generates_id_and_get_missing_returns_none(history_db):
    run_id = save_run(_run(run_id=None))
    assert run_id
    assert len(run_id) == 32
    assert get_run("does-not-exist") is None


def test_save_run_same_id_replaces_cases(history_db):
    save_run(_run(cases=[{"id": "old", "passed": True}]))
    save_run(_run(cases=[{"id": "new", "passed": False}]))
    loaded = get_run("r1")
    assert [c["id"] for c in loaded["cases"]] == ["new"]


def test_list_runs_filters_and_orders(history_db):
    save_run(_run(run_id="a", dataset_id="ds1", created_at="2024-03-01"))
    save_run(_run(run_id="b", dataset_id="ds2", created_at="2024-02-01"))
    save_run(_run(run_id="c", dataset_id="ds1", created_at="2025-01-01"))

    assert [r["id"] for r in list_runs()] == ["c", "a", "b"]
    assert [r["id"] for r in list_runs(dataset_id="ds1")] == ["c", "a"]
    assert [r["id"] for r in list_runs(limit=1)] == ["c"]


def test_latest_run(history_db):
    assert latest_run("ds1") is None
    save_run(_run(run_id="old", dataset_id="ds1", created_at="2023-01-01"))
    save_run(_run(run_id="new", dataset_id="ds1", created_at="2024-01-01"))
    assert latest_run("ds1")["runId"] == "new"


def test_compare_runs_metrics_and_deltas(history_db):
    save_run(_run(run_id="r1", avg={"faithfulness": 0.5, "answer_relevancy": 0.6}))
    save_run(_run(run_id="r2", avg={"faithfulness": 0.7, "answer_relevancy": 0.9}))

    result = compare_runs(["r1", "r2"])
    assert result["runIds"] == ["r1", "r2"]
    assert result["metrics"]["faithfulness"] == {"r1": 0.5, "r2": 0.7}
    assert result["deltas"]["faithfulness"] == {"r2": 0.2}
    assert result["deltas"]["answer_relevancy"] == {"r2": 0.3}


def test_compare_runs_skips_missing_and_handles_empty(history_db):
    assert compare_runs([]) == {"runIds": [], "metrics": {}, "deltas": {}}

    save_run(_run(run_id="only", avg={"faithfulness": 0.4}))
    result = compare_runs(["missing", "only"])
    assert result["runIds"] == ["only"]
    assert result["metrics"] == {"faithfulness": {"only": 0.4}}
    assert result["deltas"] == {"faithfulness": {}}


def test_upsert_dataset_meta(history_db, sample_dataset):
    upsert_dataset_meta(sample_dataset)
    sample_dataset.name = "新名字"
    upsert_dataset_meta(sample_dataset)

    conn = sqlite3.connect(str(history_db))
    try:
        row = conn.execute(
            "SELECT name, case_count FROM datasets WHERE id = ?",
            (sample_dataset.id,),
        ).fetchone()
    finally:
        conn.close()
    assert row == ("新名字", 2)