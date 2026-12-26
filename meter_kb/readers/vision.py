"""图片理解：调用多模态大模型识别截图 / 照片中的文字与关键信息。

用途：问答框上传图片后，先由这里把图片转成文字描述，再走正常的检索与回答流程。
模型与文本对话共用 config.py 里的配置（LongCat-2.5 支持图片输入）。
"""

from __future__ import annotations

import base64
import mimetypes
from pathlib import Path

from langchain_core.messages import HumanMessage

from ..llm import make_chat_llm

_PROMPT = (
    "你是电表企业知识库的识别助手。请识别并提取这张图片中的文字与关键信息，"
    "包括但不限于：故障码、标准编号（如 DL/T 645、DL/T 698）、报文内容、"
    "校准参数、误差数据、电压电流范围、铭牌参数、仪表状态。"
    "先用一句话说明图片类型（手册截图 / 故障码照片 / 报文截图 / 校表装置界面 / 电表铭牌 / 图纸局部等），"
    "再列出识别出的文字与参数。若确实没有可识别文字，请简述图片内容。"
)


def describe_image(file_name: str, data: bytes) -> str:
    """把图片交给视觉模型识别，返回中文描述文本。"""
    mime = mimetypes.guess_type(file_name)[0] or "image/png"
    b64 = base64.b64encode(data).decode("ascii")
    llm = make_chat_llm(temperature=0.1, streaming=False)
    message = HumanMessage(
        content=[
            {"type": "text", "text": _PROMPT},
            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
        ]
    )
    result = llm.invoke([message])
    return (result.content or "").strip() or "（图片识别无结果）"


# ============================ 文档内图片引用提取（版面解析） ============================
# 复用项目已有依赖：PDF 用 pypdf、Word 用 python-docx；不引入 pymupdf 等重型依赖。
# 取不到图片时降级为占位条目 + 页内文本提示（text_hint），保证结构化解析不中断。


def _extract_pdf_images(path: Path) -> list[dict]:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    images: list[dict] = []
    for idx, page in enumerate(reader.pages, start=1):
        text_hint = (page.extract_text() or "").strip().replace("\n", " ")[:80]
        try:
            page_images = list(page.images)
        except Exception:  # noqa: BLE001 该页图片解析失败 → 占位
            page_images = []
        if page_images:
            for img in page_images:
                images.append(
                    {
                        "name": getattr(img, "name", "") or f"image_p{idx}",
                        "page": idx,
                        "bbox": None,
                        "text_hint": text_hint,
                    }
                )
        elif text_hint:
            # 无嵌入图片但有页内文本：给出占位，便于定位图片所在页
            images.append(
                {
                    "name": f"page_{idx}_placeholder",
                    "page": idx,
                    "bbox": None,
                    "text_hint": text_hint,
                }
            )
    return images


def _extract_docx_images(path: Path) -> list[dict]:
    from docx import Document

    doc = Document(str(path))
    images: list[dict] = []
    for rel in doc.part.rels.values():
        if "image" not in (rel.reltype or ""):
            continue
        target = getattr(rel, "target_ref", "") or ""
        images.append(
            {
                "name": Path(str(target)).name or "image",
                "page": None,
                "bbox": None,
                "text_hint": "",
            }
        )
    return images


def extract_images(doc_path) -> list[dict]:
    """提取 PDF / Word 文档内的图片引用。

    返回 [{name, page, bbox, text_hint}]；无图片或不支持的类型返回 []。
    """
    path = Path(doc_path)
    suffix = path.suffix.lower()
    try:
        if suffix == ".pdf":
            return _extract_pdf_images(path)
        if suffix == ".docx":
            return _extract_docx_images(path)
    except Exception:  # noqa: BLE001 依赖缺失 / 解析失败 → 降级
        return []
    return []
