"""测试 meter_kb.retriever._ensure_file_coverage 的文件覆盖选块逻辑。

该函数是纯函数：按精排顺序先为每个文件保留最高分 1 块，再补满 top_n。
覆盖空输入、top_n 边界、同文件多块、缺失文件名与去重。
"""

from meter_kb.retriever import _ensure_file_coverage


def test_empty_nodes_and_zero_top_n(make_node):
    assert _ensure_file_coverage([], 5) == []
    nodes = [make_node("a.pdf", 0.9)]
    assert _ensure_file_coverage(nodes, 0) == []


def test_each_file_keeps_one_block(make_node):
    nodes = [
        make_node("a.pdf", 0.95),
        make_node("a.pdf", 0.80),
        make_node("b.pdf", 0.90),
        make_node("c.pdf", 0.70),
    ]
    result = _ensure_file_coverage(nodes, 3)
    assert [n.node.metadata["file_name"] for n in result] == [
        "a.pdf",
        "b.pdf",
        "c.pdf",
    ]
    assert [n.score for n in result] == [0.95, 0.90, 0.70]


def test_fills_remaining_slots_with_next_best(make_node):
    nodes = [
        make_node("a.pdf", 1.0),
        make_node("b.pdf", 0.9),
        make_node("a.pdf", 0.8),
        make_node("c.pdf", 0.7),
    ]
    result = _ensure_file_coverage(nodes, 4)
    # 第一轮 a/b/c 各 1 块，第二轮补 a.pdf 的 0.8 块
    assert [n.score for n in result] == [1.0, 0.9, 0.7, 0.8]
    assert len({id(n) for n in result}) == 4


def test_top_n_smaller_than_unique_files(make_node):
    nodes = [
        make_node("a.pdf", 3),
        make_node("b.pdf", 2),
        make_node("c.pdf", 1),
    ]
    result = _ensure_file_coverage(nodes, 2)
    assert [n.node.metadata["file_name"] for n in result] == ["a.pdf", "b.pdf"]


def test_top_n_larger_than_node_count(make_node):
    nodes = [make_node("a.pdf", 1), make_node("b.pdf", 0)]
    assert _ensure_file_coverage(nodes, 10) == nodes


def test_missing_file_name_is_grouped_as_unknown(make_node):
    nodes = [
        make_node(None, 0.9),
        make_node(None, 0.8),
        make_node("a.pdf", 0.7),
    ]
    result = _ensure_file_coverage(nodes, 2)
    assert result[0].node.metadata.get("file_name") is None
    assert result[1].node.metadata["file_name"] == "a.pdf"


def test_duplicate_node_object_not_repeated(make_node):
    dup = make_node("a.pdf", 1.0)
    nodes = [dup, dup, make_node("b.pdf", 0.5)]
    result = _ensure_file_coverage(nodes, 3)
    # 第一轮 dup 只进一次；第二轮按 id 去重，最终只有 2 块
    assert len(result) == 2


def test_sample_nodes_cover_all_files(sample_nodes):
    result = _ensure_file_coverage(sample_nodes, 3)
    assert [n.node.metadata["file_name"] for n in result] == [
        "规程.pdf",
        "规约.pdf",
        "说明书.pdf",
    ]