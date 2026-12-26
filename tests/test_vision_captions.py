"""图片描述入库（readers.vision）单测：不依赖视觉模型与 pypdf / python-docx。

覆盖：字节携带开关、批量描述的跳过 / 截断 / 失败降级、描述拼进正文、
describe_image 的超时透传。
"""

from __future__ import annotations

import sys
import types

import pytest

from meter_kb.readers import vision


@pytest.fixture
def fake_llm(monkeypatch):
    """替换 make_chat_llm，记录调用参数并返回可控的 invoke 结果。"""
    calls: list[dict] = []

    class _Result:
        def __init__(self, content: str) -> None:
            self.content = content

    class _FakeLlm:
        def __init__(self, content: str) -> None:
            self._content = content

        def invoke(self, messages):
            return _Result(self._content)

    def _factory(**kwargs):
        calls.append(kwargs)
        return _FakeLlm("识别结果：电表铭牌")

    monkeypatch.setattr(vision, "make_chat_llm", _factory)
    return calls


@pytest.fixture
def fake_langchain(monkeypatch):
    """describe_image 内部才 import langchain，这里注入最小替身。"""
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
    return messages


def test_extract_images_unsupported_suffix_returns_empty(tmp_path):
    path = tmp_path / "a.md"
    path.write_text("正文", encoding="utf-8")
    assert vision.extract_images(str(path)) == []


def test_extract_images_missing_file_degrades_to_empty(tmp_path):
    assert vision.extract_images(str(tmp_path / "不存在.pdf")) == []


def test_format_caption_with_page_and_truncation():
    text = "很长的识别结果" * 100
    out = vision.format_caption({"name": "p1.png", "page": 3}, text, max_chars=20)
    assert out.startswith("图 p3 p1.png：很长的识别结果")
    assert out.endswith("…")
    assert len(out) < 40


def test_format_caption_without_page():
    out = vision.format_caption({"name": "logo.png"}, "一句话说明")
    assert out == "图 logo.png：一句话说明"


def test_describe_images_skips_images_without_bytes(monkeypatch):
    called: list[str] = []

    def _fake(file_name, data, timeout_s=None):
        called.append(file_name)
        return "ok"

    monkeypatch.setattr(vision, "describe_image", _fake)
    captions = vision.describe_images([{"name": "a.png", "page": 1}])
    assert captions == []
    assert called == []


def test_describe_images_caps_count_and_formats(monkeypatch):
    def _fake(file_name, data, timeout_s=None):
        return f"识别-{file_name}"

    monkeypatch.setattr(vision, "describe_image", _fake)
    images = [
        {"name": "a.png", "page": 1, "data": b"x"},
        {"name": "b.png", "page": 2, "data": b"x"},
        {"name": "c.png", "page": 3, "data": b"x"},
    ]
    captions = vision.describe_images(images, max_images=2)
    assert captions == ["图 p1 a.png：识别-a.png", "图 p2 b.png：识别-b.png"]


def test_describe_images_max_images_zero_returns_empty(monkeypatch):
    monkeypatch.setattr(
        vision, "describe_image", lambda *a, **k: pytest.fail("不应调用视觉模型")
    )
    assert vision.describe_images([{"name": "a.png", "data": b"x"}], max_images=0) == []


def test_describe_images_swallows_single_failure(monkeypatch):
    def _fake(file_name, data, timeout_s=None):
        if file_name == "bad.png":
            raise RuntimeError("模型 500")
        return "正常描述"

    monkeypatch.setattr(vision, "describe_image", _fake)
    captions = vision.describe_images(
        [
            {"name": "bad.png", "page": 1, "data": b"x"},
            {"name": "good.png", "page": 2, "data": b"x"},
        ]
    )
    assert captions == ["图 p2 good.png：正常描述"]


def test_append_captions_to_text_appends_section():
    out = vision.append_captions_to_text("正文内容\n", ["图 p1 a.png：铭牌"])
    assert out.startswith("正文内容\n\n")
    assert vision.CAPTION_HEADER in out
    assert "- 图 p1 a.png：铭牌" in out


def test_append_captions_to_text_noop_when_empty():
    assert vision.append_captions_to_text("正文", []) == "正文"


def test_append_captions_to_text_handles_none():
    out = vision.append_captions_to_text(None, ["图 a.png：说明"])
    assert out.startswith("\n\n" + vision.CAPTION_HEADER)


def test_describe_image_passes_timeout_and_decodes(fake_llm, fake_langchain):
    out = vision.describe_image("a.png", b"\x89PNG", timeout_s=12.5)
    assert out == "识别结果：电表铭牌"
    assert fake_llm[0]["timeout"] == 12.5
    assert fake_llm[0]["streaming"] is False


def test_describe_image_empty_result_falls_back(fake_llm, fake_langchain):
    class _Empty:
        def invoke(self, messages):
            return types.SimpleNamespace(content="  ")

    vision.make_chat_llm = lambda **kwargs: _Empty()
    assert vision.describe_image("a.png", b"x") == "（图片识别无结果）"
