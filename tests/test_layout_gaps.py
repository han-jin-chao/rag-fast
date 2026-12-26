"""三个 PDF 处理缺口的回归测试：扫描页表格结构 / 渲染预算解耦 / 解析缓存。

不依赖真实视觉模型、pymupdf、RapidOCR：全部用 monkeypatch 替身，
只验证「接线是否正确、预算是否解耦、缓存是否真的省掉解析」。
"""

from __future__ import annotations

import json
import sys
import types

import pytest

from meter_kb import config
from meter_kb.readers import doc, layout_cache, vision


@pytest.fixture
def fake_langchain(monkeypatch):
    """describe_page_structured 内部才 import langchain，这里注入最小替身。"""
    pkg = types.ModuleType("langchain_core")
    pkg.__path__ = []
    messages = types.ModuleType("langchain_core.messages")

    class HumanMessage:
        def __init__(self, content) -> None:
            self.content = content

    messages.HumanMessage = HumanMessage
    pkg.messages = messages
    monkeypatch.setitem(sys.modules, "langchain_core", pkg)
    monkeypatch.setitem(sys.modules, "langchain_core.messages", messages)


def _fake_llm_returning(payload: str):
    class _Result:
        def __init__(self, content: str) -> None:
            self.content = content

    class _Llm:
        def invoke(self, messages):
            return _Result(payload)

    return lambda **kwargs: _Llm()


# ============================ 缺口 1：扫描页表格结构还原 ============================


def test_normalize_tables_pads_rows_and_drops_degenerate():
    raw = [
        {"caption": "表1 误差", "rows": [["项目", "值"], ["基本误差", "0.5"]]},
        {"caption": "单列", "rows": [["只有一列"], ["还是只有一列"]]},
        {"caption": "单行", "rows": [["表头", "两列"]]},
        "不是字典",
        {"caption": "缺 rows"},
    ]
    tables = vision._normalize_tables(raw)
    assert len(tables) == 1
    assert tables[0]["caption"] == "表1 误差"
    assert tables[0]["rows"] == [["项目", "值"], ["基本误差", "0.5"]]

    padded = vision._normalize_tables(
        [{"caption": "", "rows": [["a", "b", "c"], ["1"]]}]
    )
    assert padded[0]["rows"] == [["a", "b", "c"], ["1", "", ""]]


def test_extract_json_object_tolerates_code_fence_and_chatter():
    payload = '好的，结果如下：\n```json\n{"text": "正文", "tables": []}\n```\n以上。'
    assert vision._extract_json_object(payload) == {"text": "正文", "tables": []}
    assert vision._extract_json_object("没有 JSON") is None
    assert vision._extract_json_object("[1,2]") is None


def test_describe_page_structured_returns_text_and_tables(
    monkeypatch, fake_langchain
):
    payload = json.dumps(
        {
            "text": "第 3 页 误差试验",
            "tables": [
                {"caption": "表 3-1", "rows": [["项目", "要求"], ["基本误差", "±0.5%"]]}
            ],
        },
        ensure_ascii=False,
    )
    monkeypatch.setattr(vision, "make_chat_llm", _fake_llm_returning(payload))
    out = vision.describe_page_structured(b"\x89PNG", page=3, timeout_s=10)
    assert out is not None
    assert out["text"] == "第 3 页 误差试验"
    assert out["tables"][0]["caption"] == "表 3-1"
    assert out["tables"][0]["rows"][1] == ["基本误差", "±0.5%"]


def test_describe_page_structured_degrades_on_bad_output(monkeypatch, fake_langchain):
    monkeypatch.setattr(vision, "make_chat_llm", _fake_llm_returning("我看不懂"))
    assert vision.describe_page_structured(b"\x89PNG", page=1) is None


def test_scanned_tables_become_markdown_rows():
    images = [
        {
            "page": 2,
            "page_tables": [
                {"caption": "表 2", "rows": [["项目", "值"], ["误差", "0.5"]]}
            ],
        }
    ]
    tables = doc._scanned_tables(images)
    assert len(tables) == 1
    assert tables[0]["source"] == "vision"
    assert tables[0]["page"] == 2
    assert "| 项目 | 值 |" in tables[0]["html_or_md"]
    assert "| 误差 | 0.5 |" in tables[0]["html_or_md"]


# ============================ 缺口 2：渲染预算与图片描述预算解耦 ============================


def test_rendered_pages_do_not_consume_image_caption_budget(monkeypatch):
    """20 页扫描件 + image_max=1：渲染页靠自己的预算，不占嵌入图的 1 个名额。"""
    calls: list[str] = []

    def _fake_describe(file_name, data, timeout_s=None):
        calls.append(file_name)
        return "嵌入图描述"

    monkeypatch.setattr(vision, "describe_image", _fake_describe)
    images = [
        {
            "name": f"page_{p}_render.png",
            "page": p,
            "needs_render": True,
            "render_ok": True,
            "vision_text": f"第 {p} 页正文",
        }
        for p in range(1, 21)
    ]
    images.append({"name": "logo.png", "page": 3, "data": b"x"})
    images.append({"name": "other.png", "page": 4, "data": b"x"})

    captions = doc._collect_captions(images, {"max_chars": 600}, max_images=1)
    assert len(captions) == 21  # 20 页整页渲染 + 1 张嵌入图
    assert calls == ["logo.png"]  # 只对 1 张嵌入图调了模型
    assert any("整页渲染" in c for c in captions)


# ============================ 缺口 3：解析缓存 ============================


@pytest.fixture
def cache_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "LAYOUT_CACHE_DIR", str(tmp_path / "layout"))
    monkeypatch.setitem(config.LAYOUT_SUMMARY, "cache_enabled", True)
    return tmp_path


def test_layout_cache_roundtrip_keeps_page_order(cache_dir):
    path = cache_dir / "a.pdf"
    path.write_bytes(b"%PDF-1.4")
    result = {
        "text": "正文",
        "tables": [],
        "images": [],
        "meta": {"file_name": "a.pdf", "ocr_pages": {10: "第十页", 2: "第二页"}},
    }
    layout_cache.save(path, {"max_images": 6}, result)
    loaded = layout_cache.load(path, {"max_images": 6})
    assert loaded is not None
    assert loaded["text"] == "正文"
    # 配置不同 → 键不同 → 不命中
    assert layout_cache.load(path, {"max_images": 1}) is None


def test_parse_with_layout_uses_cache_on_second_call(cache_dir, monkeypatch):
    path = cache_dir / "sample.md"
    path.write_text("第一页\n\n| a | b |\n| --- | --- |\n| 1 | 2 |", encoding="utf-8")
    reads: list[str] = []

    def _fake_read(p):
        reads.append(str(p))
        return path.read_text(encoding="utf-8")

    monkeypatch.setattr(doc, "_read_layout_text", _fake_read)
    monkeypatch.setattr(
        vision, "extract_images", lambda *a, **k: [], raising=False
    )

    first = doc.parse_with_layout(path, image_opts={"max_images": 0})
    second = doc.parse_with_layout(path, image_opts={"max_images": 0})
    assert len(reads) == 1  # 第二次走缓存，不再读文件
    assert second["tables"] == first["tables"]
    assert second["meta"]["table_count"] == first["meta"]["table_count"]


def test_parse_with_layout_cache_normalizes_ocr_page_keys(cache_dir, monkeypatch):
    path = cache_dir / "x.md"
    path.write_text("正文", encoding="utf-8")
    monkeypatch.setattr(doc, "_read_layout_text", lambda p: "正文")
    monkeypatch.setattr(vision, "extract_images", lambda *a, **k: [])
    doc.parse_with_layout(path, image_opts=None)
    cached = layout_cache.load(path, None)
    assert cached is not None
    # 模拟 JSON 往返后的字符串键
    cached["meta"]["ocr_pages"] = {"10": "十", "2": "二"}
    normalized = doc._normalize_cached(cached)
    assert list(normalized["meta"]["ocr_pages"]) == [10, 2]


def test_layout_cache_disabled_returns_none(tmp_path, monkeypatch):
    path = tmp_path / "a.md"
    path.write_text("x", encoding="utf-8")
    monkeypatch.setattr(config, "LAYOUT_CACHE_DIR", str(tmp_path))
    monkeypatch.setitem(config.LAYOUT_SUMMARY, "cache_enabled", False)
    layout_cache.save(path, None, {"text": "x", "meta": {}})
    assert layout_cache.load(path, None) is None


def test_page_text_missing_dedupes_pymupdf4llm_ocr():
    """pymupdf4llm 已把该页 OCR 进正文时，附录不再重复写同一页。"""
    # 版面 Markdown 会在表格里插入 |，与纯 OCR 文本的分隔符不同 → 用二元组覆盖率判定
    markdown = "# 表 1 误差试验结果\n\n|项目|要求|\n|---|---|\n|基本误差|±0.5%|\n"
    body_grams = doc._bigrams(markdown)
    assert doc._page_text_missing("表1 误差试验结果 项目 要求 基本误差 ±0.5%", body_grams) is False
    assert doc._page_text_missing("完全没进正文的一页 内容", body_grams) is True
    assert doc._page_text_missing("", body_grams) is False
    # 正文为空（如 pypdf 读不到扫描件）时，OCR 文字必须保留，不能被去重误丢
    assert doc._page_text_missing("表1 误差试验结果", set()) is True


def test_ocr_appendix_sorts_numeric_page_keys():
    try:
        from meter_kb.index import _ocr_appendix
    except ImportError:  # 本机未装 llama_index（index 是重依赖模块）
        pytest.skip("meter_kb.index 依赖 llama_index，本机不可导入")

    block = _ocr_appendix({"10": "第十页", "2": "第二页"})
    assert block.index("第 2 页") < block.index("第 10 页")
