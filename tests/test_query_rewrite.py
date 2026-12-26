"""测试 meter_kb.query_rewrite：精确查询保护 / 术语归一 / 扩展 / 拆解 / HyDE / 同义 / RRF 融合。

覆盖：
  · should_rewrite：型号 / Err 码 / DL-T 规约号 / hex / 引号串精确保护返回 False，
    短查询 False，普通问题 True；
  · normalize_terms：TERM_MAP 覆盖 ≥5 条映射、整段口语整体替换；
  · expand_query：返回 2~3 个且都含原问题关键词；
  · decompose：多问题可拆、不足 2 段返回 []、数字/字母枚举不误拆；
  · synonym_expand：返回 2 个变体；
  · hyde：模板路径返回非空且含问题关键词；
  · rewrite：不改写时只含 normalize、改写时去重且不含与 original 完全相同的变体；
  · rrf_fuse：分数公式 / 降序 / _paths 字段；
  · retrieve_multi：mock 单路检索，验证 ranked/per_path/fusion="rrf" 结构。

HyDE 路径通过设置 HARNESS_DISABLE_LLM=1 强制走模板，避免依赖真实 LLM。
"""

from __future__ import annotations

import pytest

qr = pytest.importorskip("meter_kb.query_rewrite")

from meter_kb.query_rewrite import (  # noqa: E402
    REWRITE_PATHS,
    TERM_MAP,
    decompose,
    expand_query,
    hyde,
    normalize_terms,
    retrieve_multi,
    rewrite,
    rrf_fuse,
    should_rewrite,
    synonym_expand,
)


# --------------------------------------------------------------------------- #
# should_rewrite：精确查询保护
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "q",
    [
        "DTZ1352 参数",  # 型号
        "Err-08 怎么处理",  # 错误码
        "DL/T 645 帧格式",  # 规约号
        "0102030405060708",  # 十六进制报文
        '查询 "误差限值" 说明',  # 引号精确串
    ],
)
def test_should_rewrite_exact_protected(q):
    ok, reason = should_rewrite(q)
    assert ok is False
    assert reason.startswith("精确查询保护")


def test_should_rewrite_short():
    ok, reason = should_rewrite("误差")
    assert ok is False
    assert reason == "过短"


def test_should_rewrite_normal():
    ok, reason = should_rewrite("电表误差怎么计算")
    assert ok is True
    assert reason == ""


# --------------------------------------------------------------------------- #
# normalize_terms
# --------------------------------------------------------------------------- #
def test_normalize_terms():
    assert len(TERM_MAP) >= 5
    assert normalize_terms("电表走得快") == "电能表误差超差"
    assert normalize_terms("表不准") == "电能表计量误差超差"
    assert normalize_terms("连不上") == "通信失败"
    # 多术语整体替换（最长匹配优先，整段口语被消费）
    out = normalize_terms("电表连不上，读数不对")
    assert "通信失败" in out
    assert "电能表示值误差" in out


# --------------------------------------------------------------------------- #
# expand_query
# --------------------------------------------------------------------------- #
def test_expand_query():
    out = expand_query("电表误差大")
    assert 2 <= len(out) <= 3
    assert all("误差" in v for v in out)
    assert expand_query("") == []


# --------------------------------------------------------------------------- #
# decompose
# --------------------------------------------------------------------------- #
def test_decompose_multi():
    parts = decompose("电表误差怎么算，以及怎么选型")
    assert len(parts) >= 2


def test_decompose_insufficient():
    assert decompose("电表误差怎么算") == []
    assert decompose("") == []


def test_decompose_enum_not_split():
    # 数字 / 字母枚举不算多问题
    assert decompose("Imax、cosφ") == []
    assert decompose("1、2、3") == []


# --------------------------------------------------------------------------- #
# synonym_expand
# --------------------------------------------------------------------------- #
def test_synonym_expand():
    out = synonym_expand("电表误差大")
    assert len(out) == 2
    assert synonym_expand("hello world") == []


# --------------------------------------------------------------------------- #
# hyde
# --------------------------------------------------------------------------- #
def test_hyde_template(monkeypatch):
    monkeypatch.setenv("HARNESS_DISABLE_LLM", "1")
    out = hyde("电表误差怎么计算")
    assert out
    assert "误差" in out
    out2 = hyde("电表误差怎么计算", ctx="计量检定")
    assert "计量检定" in out2
    assert hyde("") == ""


# --------------------------------------------------------------------------- #
# rewrite
# --------------------------------------------------------------------------- #
def test_rewrite_no_change_short():
    res = rewrite("误差")
    assert res["changed"] is False
    assert len(res["variants"]) == 1
    assert res["variants"][0]["path"] == "normalize"
    assert res["variants"][0]["query"] == normalize_terms("误差")


def test_rewrite_changed_dedup():
    q = "电表误差大怎么处理"
    res = rewrite(q)
    assert res["changed"] is True
    queries = [v["query"] for v in res["variants"]]
    assert len(queries) == len(set(queries))
    assert all(x != q for x in queries)
    assert all(v["path"] in REWRITE_PATHS for v in res["variants"])


# --------------------------------------------------------------------------- #
# rrf_fuse
# --------------------------------------------------------------------------- #
def test_rrf_fuse():
    l1 = [{"fileName": "A", "score": 0.9}, {"fileName": "B", "score": 0.8}]
    l2 = [{"fileName": "B", "score": 0.7}, {"fileName": "C", "score": 0.6}]
    fused = rrf_fuse([l1, l2], k=60)
    names = [f["fileName"] for f in fused]
    assert names == ["B", "A", "C"]
    b = fused[0]
    assert b["score"] == round(1 / 61 + 1 / 62, 6)
    assert len(b["_paths"]) == 2
    scores = [f["score"] for f in fused]
    assert scores == sorted(scores, reverse=True)


# --------------------------------------------------------------------------- #
# retrieve_multi
# --------------------------------------------------------------------------- #
def test_retrieve_multi(monkeypatch):
    def fake_retrieve(index, question, k):
        return [
            {"fileName": "docA.pdf", "score": 0.9},
            {"fileName": "docB.pdf", "score": 0.5},
        ]

    monkeypatch.setattr(qr, "_retrieve_one", fake_retrieve)
    res = retrieve_multi(None, "电表误差怎么计算", k=3, top_n=5)
    assert res["fusion"] == "rrf"
    assert res["k"] == 3
    assert res["original"] == "电表误差怎么计算"
    assert res["variants"]
    assert isinstance(res["per_path"], dict)
    assert isinstance(res["ranked"], list)
    assert res["ranked"]
    assert all("fileName" in item and "_paths" in item for item in res["ranked"])
