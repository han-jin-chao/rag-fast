"""问答附件解析：把用户临时上传的文档/图片转成可检索的纯文本。

与 doc_reader 的区别：doc_reader 只从向量索引还原「已入库」文件的全文；
这里处理的是尚未入库、仅作为本轮问答上下文的临时附件，直接读字节解析。

图片不在此处处理（没有通用 OCR 依赖），交给 vision.py 调多模态模型理解。
"""

from __future__ import annotations

import csv
import io
import tempfile
from pathlib import Path

# 文档类后缀：由本模块直接解析出文本
TEXT_EXTS = {".txt", ".md", ".csv", ".docx", ".xlsx", ".xls", ".pptx", ".pdf"}
# 图片类后缀：交给视觉模型
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif"}

MAX_TEXT_CHARS = 200_000


def is_image(file_name: str) -> bool:
    return Path(file_name).suffix.lower() in IMAGE_EXTS


def is_supported(file_name: str) -> bool:
    return Path(file_name).suffix.lower() in TEXT_EXTS | IMAGE_EXTS


def _read_text_like(name: str, data: bytes) -> str:
    """txt / md / csv：优先 UTF-8，失败退 GBK。"""
    for enc in ("utf-8-sig", "gbk", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = data.decode("utf-8", errors="replace")

    if Path(name).suffix.lower() == ".csv":
        rows = list(csv.reader(io.StringIO(text)))
        text = "\n".join("\t".join(r) for r in rows)
    return text


def _read_office(name: str, data: bytes) -> str:
    """docx / xlsx / pptx / pdf：解析失败抛异常，由调用方转成提示文案。"""
    suffix = Path(name).suffix.lower()

    if suffix == ".docx":
        from docx import Document

        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(data)
            tmp_path = tmp.name
        try:
            doc = Document(tmp_path)
            return "\n".join(p.text for p in doc.paragraphs if p.text.strip())
        finally:
            Path(tmp_path).unlink(missing_ok=True)

    if suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        return "\n".join((page.extract_text() or "") for page in reader.pages)

    if suffix == ".xls":
        # openpyxl 只支持 .xlsx；.xls（OLE2 复合文档）需 xlrd 等额外依赖，暂不引入，
        # 与其抛 openpyxl 的模糊异常，不如显式给出可操作的指引。
        raise ValueError(f"暂不支持 .xls 旧版表格，请另存为 .xlsx 后再上传：{name}")

    if suffix == ".xlsx":
        import openpyxl

        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(data)
            tmp_path = tmp.name
        try:
            wb = openpyxl.load_workbook(tmp_path, read_only=True, data_only=True)
            lines = []
            for ws in wb.worksheets:
                lines.append(f"[工作表: {ws.title}]")
                for row in ws.iter_rows(values_only=True):
                    cells = ["" if c is None else str(c) for c in row]
                    if any(cells):
                        lines.append("\t".join(cells))
            return "\n".join(lines)
        finally:
            Path(tmp_path).unlink(missing_ok=True)

    if suffix == ".pptx":
        from pptx import Presentation

        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(data)
            tmp_path = tmp.name
        try:
            prs = Presentation(tmp_path)
            lines = []
            for idx, slide in enumerate(prs.slides, start=1):
                texts = [
                    shape.text.strip()
                    for shape in slide.shapes
                    if getattr(shape, "has_text_frame", False) and shape.text.strip()
                ]
                if texts:
                    lines.append(f"[第 {idx} 页]\n" + "\n".join(texts))
            return "\n".join(lines)
        finally:
            Path(tmp_path).unlink(missing_ok=True)

    raise ValueError(f"暂不支持的文档格式：{suffix}")


def extract_text(file_name: str, data: bytes) -> str:
    """解析文档附件文本，超长截断；图片返回空串。"""
    suffix = Path(file_name).suffix.lower()
    if suffix in IMAGE_EXTS:
        return ""
    if suffix in (".txt", ".md", ".csv"):
        text = _read_text_like(file_name, data)
    else:
        text = _read_office(file_name, data)

    text = text.strip()
    if len(text) > MAX_TEXT_CHARS:
        text = text[:MAX_TEXT_CHARS] + "\n…（内容过长已截断）"
    return text
