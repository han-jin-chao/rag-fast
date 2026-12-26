"""图片理解：调用多模态大模型识别截图 / 照片中的文字与关键信息。

两个用途：
1. 问答框上传图片：`describe_image` 把图片转成文字描述，再走检索与回答流程。
2. 入库时的图片描述：`extract_images` 取文档内嵌图片字节 → `describe_images`
   批量识别 → `append_captions_to_text` 把描述拼进文档正文，让图片内容可检索。
模型与文本对话共用 config.py 里的配置（LongCat-2.5 支持图片输入）。
"""

from __future__ import annotations

import base64
import json
import logging
import mimetypes
from pathlib import Path

from ..llm import make_chat_llm

log = logging.getLogger(__name__)

_PROMPT = (
    "你是电表企业知识库的识别助手。请识别并提取这张图片中的文字与关键信息，"
    "包括但不限于：故障码、标准编号（如 DL/T 645、DL/T 698）、报文内容、"
    "校准参数、误差数据、电压电流范围、铭牌参数、仪表状态。"
    "先用一句话说明图片类型（手册截图 / 故障码照片 / 报文截图 / 校表装置界面 / 电表铭牌 / 图纸局部等），"
    "再列出识别出的文字与参数。若确实没有可识别文字，请简述图片内容。"
)

# 图片描述拼进入库正文时的小节标题（检索命中后可读、可引用）。
# 明确标注「视觉模型生成」：多模态模型可能编造参数，描述不能当原文用。
CAPTION_HEADER = "## 附录：文档内图片内容识别（视觉模型生成，可能有误）"

# 扫描页判定：图片覆盖面积占整页比例达到该值即视为「整页一张图」
SCAN_PAGE_COVERAGE = 0.5

# 扫描页结构化识别：要求模型把表格还原成行列 JSON，而不是一段自然语言。
# 这是「扫描页表格结构还原不出来」的唯一解法——OCR 只给散乱文字，
# 规则猜列在合并单元格 / 无框线表格上必然出错，只能让多模态模型看版面。
_STRUCTURED_PROMPT = (
    "你是电表企业知识库的版面识别助手。下面是一张扫描件（或整页图片）的位图。"
    "请只输出一个 JSON 对象，不要输出任何解释文字、不要加代码块标记，结构为：\n"
    '{"text": "整页正文文字，按阅读顺序，保留数字与单位", '
    '"tables": [{"caption": "表标题，没有则空字符串", '
    '"rows": [["表头1", "表头2"], ["值1", "值2"]]}]}\n'
    "要求：\n"
    "1. tables 必须还原成行列结构（每个数组是一行，第一行是表头），"
    "不要只用自然语言描述表格；\n"
    "2. 没有表格时 tables 输出空数组；\n"
    "3. 同一行单元格数不一致时按表头列数补齐空字符串；\n"
    "4. 看不清的字符照原样输出占位，不要编造参数。"
)


def describe_image(file_name: str, data: bytes, timeout_s: float | None = None) -> str:
    """把图片交给视觉模型识别，返回中文描述文本。

    timeout_s 为 None 时沿用 CHAT["timeout"]；入库批处理会传更短的值，
    避免一张图拖住整次入库。
    """
    from langchain_core.messages import HumanMessage

    mime = mimetypes.guess_type(file_name)[0] or "image/png"
    b64 = base64.b64encode(data).decode("ascii")
    llm = make_chat_llm(temperature=0.1, streaming=False, timeout=timeout_s)
    message = HumanMessage(
        content=[
            {"type": "text", "text": _PROMPT},
            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
        ]
    )
    result = llm.invoke([message])
    return (result.content or "").strip() or "（图片识别无结果）"


def _extract_json_object(raw: str) -> dict | None:
    """从模型输出里抠出第一个 JSON 对象（容忍代码块标记与前后废话）。"""
    text = (raw or "").strip()
    if text.startswith("```"):
        # 去掉 ```json ... ``` 包裹
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        data = json.loads(text[start : end + 1])
    except (ValueError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def _normalize_tables(raw_tables) -> list[dict]:
    """把模型给的表格收敛成 [{caption, rows}]：行数/列数不合法就丢掉该表。"""
    if not isinstance(raw_tables, list):
        return []
    tables: list[dict] = []
    for item in raw_tables:
        if not isinstance(item, dict):
            continue
        rows = item.get("rows")
        if not isinstance(rows, list):
            continue
        clean_rows: list[list[str]] = []
        width = 0
        for row in rows:
            if not isinstance(row, list):
                continue
            cells = [str(c).strip() if c is not None else "" for c in row]
            if any(cells):
                clean_rows.append(cells)
                width = max(width, len(cells))
        if width < 2 or len(clean_rows) < 2:
            continue  # 单列或只有一行不构成表格，交给正文文字
        padded = [row + [""] * (width - len(row)) for row in clean_rows]
        caption = str(item.get("caption") or "").strip()
        tables.append({"caption": caption, "rows": padded})
    return tables


def describe_page_structured(
    data: bytes, page: int | None = None, timeout_s: float | None = None
) -> dict | None:
    """识别整页位图，返回 ``{"text": str, "tables": [{caption, rows}]}``。

    扫描页的表格结构只能靠多模态模型看版面：OCR 给的是散乱文字，
    规则猜列在合并单元格 / 无框线表格上必然出错。

    返回 None 表示不可用（模型报错 / 输出不是合法 JSON）：
    调用方降级为「只有 OCR 文字」，不阻断入库。
    """
    from langchain_core.messages import HumanMessage

    if not data:
        return None
    b64 = base64.b64encode(data).decode("ascii")
    prompt = _STRUCTURED_PROMPT
    if page:
        prompt = f"{prompt}\n当前页码：{page}。"
    llm = make_chat_llm(temperature=0.0, streaming=False, timeout=timeout_s)
    message = HumanMessage(
        content=[
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
        ]
    )
    try:
        result = llm.invoke([message])
    except Exception as exc:  # noqa: BLE001 单页失败只丢结构化结果
        log.warning("扫描页结构化识别失败 p%s：%s: %s", page, type(exc).__name__, exc)
        return None
    parsed = _extract_json_object(result.content or "")
    if parsed is None:
        log.warning("扫描页结构化识别输出非 JSON p%s，降级为仅 OCR 文字", page)
        return None
    text = str(parsed.get("text") or "").strip()
    tables = _normalize_tables(parsed.get("tables"))
    if not text and not tables:
        return None
    return {"text": text, "tables": tables}


def format_caption(image: dict, text: str, max_chars: int = 600) -> str:
    """把单张图的描述压成一行可入库文本：``图 p3 截图.png：这是一张…``。

    渲染页（`needs_render`）标注为「整页渲染」，读者知道这不是原文截图而是
    视觉模型对整页位图的识别结果。
    """
    page = image.get("page")
    if image.get("needs_render"):
        label = f"图 p{page}（整页渲染）" if page else "图（整页渲染）"
    else:
        name = (image.get("name") or "image").strip() or "image"
        label = f"图 p{page} {name}" if page else f"图 {name}"
    body = " ".join(str(text).split())
    if max_chars > 0 and len(body) > max_chars:
        body = body[:max_chars].rstrip() + "…"
    return f"{label}：{body}"


def describe_images(
    images: list[dict],
    max_images: int = 6,
    timeout_s: float | None = None,
    max_chars: int = 600,
) -> list[str]:
    """批量识别文档内图片，返回描述列表（无字节 / 识别失败 / 超时的图片跳过）。

    单张失败只记 warning：图片描述是增强能力，不能因为一张图识别失败
    让整篇文档入不了库。
    """
    if not images or max_images <= 0:
        return []
    captions: list[str] = []
    for image in images:
        if len(captions) >= max_images:
            break
        data = image.get("data")
        if not data:
            continue
        try:
            text = describe_image(
                str(image.get("name") or "image"), data, timeout_s=timeout_s
            )
        except Exception as exc:  # noqa: BLE001 单图失败跳过，不阻断入库
            log.warning(
                "图片识别失败 %s：%s: %s",
                image.get("name") or "<未知图片>",
                type(exc).__name__,
                exc,
            )
            continue
        if text:
            captions.append(format_caption(image, text, max_chars=max_chars))
    return captions


def caption_block(captions: list[str]) -> str:
    """把多条图片描述拼成「附录小节」块（不含前后空行）。"""
    body = "\n".join(f"- {c}" for c in captions)
    return f"{CAPTION_HEADER}\n\n{body}"


def append_captions_to_text(text: str, captions: list[str]) -> str:
    """把图片描述作为附录小节拼到正文末尾；无描述时原文返回。

    追加在末尾（不改动原文字符偏移），切块 / 子母索引的偏移映射不受影响。
    """
    if not captions:
        return text
    return f"{(text or '').rstrip()}\n\n{caption_block(captions)}\n"


# ============================ 文档内图片提取（版面解析） ============================
# 复用项目已有依赖：PDF 用 pypdf、Word 用 python-docx；不引入 pymupdf 等重型依赖。
# 取不到图片时降级为占位条目 + 页内文本提示（text_hint），保证结构化解析不中断。
# with_data=True 时附带图片字节（供视觉模型识别）；data_limit>0 只取前 N 张，
# 避免大文档把全部图片字节读进内存。


def _pdf_image_bytes(img) -> bytes | None:
    """pypdf 的 ImageFile 解出原始字节；解码失败返回 None。"""
    try:
        return img.data
    except Exception:  # noqa: BLE001 单张图解码失败不影响其他图片
        return None


def render_pdf_page(
    path, page_index: int, scale: float = 3.0, dpi: int | None = None
) -> bytes | None:
    """把 PDF 第 ``page_index``（从 0 开始）页渲染成 PNG 字节。

    优先 `pdf_layout.render_page_png`（pymupdf，DPI 精确、中文小字更清晰），
    不可用时降级 `pypdfium2`（按 scale 倍率）。两者都不可用返回 None。

    :param scale: 降级路径的倍率（3.0 ≈ 216 DPI，4.17 ≈ 300 DPI）。
    :param dpi: 指定 DPI 时优先用它（会换算成 scale 传给降级路径）。
    """
    target_dpi = int(dpi) if dpi else max(72, int(round(72 * scale)))
    try:
        from .pdf_layout import render_page_png

        png = render_page_png(path, page_index, dpi=target_dpi)
        if png:
            return png
    except Exception:  # noqa: BLE001 依赖缺失 → 走降级
        pass
    try:
        import io

        import pypdfium2 as pdfium
    except Exception:  # noqa: BLE001 依赖缺失 → 降级
        return None
    try:
        document = pdfium.PdfDocument(str(path))
    except Exception:  # noqa: BLE001 文件损坏 / 加密 → 降级
        return None
    try:
        if page_index < 0 or page_index >= len(document):
            return None
        page = document[page_index]
        try:
            image = page.render(scale=target_dpi / 72.0).to_pil()
        finally:
            close = getattr(page, "close", None)
            if close is not None:
                close()
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()
    except Exception:  # noqa: BLE001 渲染失败 → 降级
        return None
    finally:
        close = getattr(document, "close", None)
        if close is not None:
            close()


def _render_page_entry(
    path: Path,
    page_no: int,
    *,
    text_hint: str,
    chars: int,
    coverage: float,
    render_pages: bool,
    render_scale: float,
    render_dpi: int | None,
    ocr_text: bool,
    structured: bool,
    vision_timeout: float | None,
    render_carried: int,
    render_limit: int,
) -> tuple[dict, bool]:
    """构造「整页渲染」条目；返回 (条目, 是否真的渲染了)。

    渲染预算 `render_limit` 与「嵌入图描述预算」完全解耦：
    一篇 20 页的扫描件不该因为 image_max=6 而只覆盖前 6 页。
    """
    entry = {
        "name": f"page_{page_no}_render.png",
        "page": page_no,
        "bbox": None,
        "text_hint": text_hint,
        "text_chars": chars,
        "image_coverage": coverage,
        "placeholder": True,
        "no_text": chars == 0,
        "needs_render": True,
    }
    if not render_pages or (render_limit > 0 and render_carried >= render_limit):
        return entry, False
    blob = render_pdf_page(path, page_no - 1, scale=render_scale, dpi=render_dpi)
    if not blob:
        return entry, False
    entry["data"] = blob
    entry["render_ok"] = True
    if ocr_text:
        from .pdf_layout import ocr_image

        text = ocr_image(blob)
        if text:
            entry["ocr_text"] = text
    if structured:
        info = describe_page_structured(blob, page_no, timeout_s=vision_timeout)
        if info:
            if info.get("text"):
                entry["vision_text"] = info["text"]
            if info.get("tables"):
                entry["page_tables"] = info["tables"]
    return entry, True


def _extract_pdf_images(
    path: Path,
    with_data: bool = False,
    data_limit: int = 0,
    render_pages: bool = True,
    render_scale: float = 3.0,
    min_chars: int = 50,
    render_dpi: int | None = None,
    ocr_text: bool = True,
    render_limit: int = 0,
    structured: bool = False,
    vision_timeout: float | None = None,
) -> list[dict]:
    """逐页分诊（per-page triage）：文字层够用就零成本，不够才渲染 + OCR + 视觉模型。

    判据是「字符数 + 图片覆盖面积」两条，缺一不可：
      · 字符数 ≥ min_chars            → 纯文本页，只记页内文本提示，**不调任何模型**
      · 字符数 < min_chars 且图片覆盖高 → 扫描页（真实扫描件就是「整页一张图 + 无文字层」）：
          渲染整页 → `ocr_text`（RapidOCR，准确可检索）
                    + `structured`（视觉模型按 JSON 输出正文 + 表格行列结构）
      · 其余（文字页里的配图）          → 走图片描述

    为什么不能只看「有没有嵌入图」：整页图片型扫描件会被误判成一张配图，
    永远走不到渲染分支，结果扫描件既没 OCR 也没结构还原。
    覆盖率阈值 0.5 对齐「整页一张图」这一物理事实（Artifex 用 0.25，
    但对「半页扫描 + 半页文字」的混合页会把配图也当扫描页，误判代价更高）。
    字符数阈值 50 对齐阿里云 `detect_scanned_pdf` 的 `min_chars_per_page`。
    """
    from pypdf import PdfReader

    try:
        from .pdf_layout import page_profiles

        profiles = page_profiles(path)
    except Exception:  # noqa: BLE001 版面画像不可用 → 只看字符数
        profiles = []
    reader = PdfReader(str(path))
    images: list[dict] = []
    image_carried = 0
    render_carried = 0
    for idx, page in enumerate(reader.pages, start=1):
        profile = profiles[idx - 1] if idx - 1 < len(profiles) else None
        if profile is not None:
            chars = int(profile.get("chars") or 0)
            text_hint = str(profile.get("text_hint") or "")
            coverage = float(profile.get("image_coverage") or 0.0)
        else:
            raw_text = page.extract_text() or ""
            text_hint = " ".join(raw_text.split())[:80]
            chars = len("".join(raw_text.split()))
            coverage = 0.0
        try:
            page_images = list(page.images)
        except Exception:  # noqa: BLE001 该页图片解析失败 → 当作无图
            page_images = []

        # 扫描页判定：文字层不够 + 图片铺满整页（整页一张图 / 无图纯位图）
        is_scanned_page = chars < min_chars and coverage >= SCAN_PAGE_COVERAGE
        if is_scanned_page:
            entry, rendered = _render_page_entry(
                path,
                idx,
                text_hint=text_hint,
                chars=chars,
                coverage=coverage,
                render_pages=render_pages,
                render_scale=render_scale,
                render_dpi=render_dpi,
                ocr_text=ocr_text,
                structured=structured,
                vision_timeout=vision_timeout,
                render_carried=render_carried,
                render_limit=render_limit,
            )
            if rendered:
                render_carried += 1
            images.append(entry)
            continue

        if page_images:
            for img in page_images:
                entry = {
                    "name": getattr(img, "name", "") or f"image_p{idx}",
                    "page": idx,
                    "bbox": None,
                    "text_hint": text_hint,
                    "text_chars": chars,
                }
                if with_data and (data_limit <= 0 or image_carried < data_limit):
                    blob = _pdf_image_bytes(img)
                    if blob:
                        entry["data"] = blob
                        image_carried += 1
                images.append(entry)
        elif chars >= min_chars:
            # 文字层够用：零模型调用，只留页内文本提示便于定位
            images.append(
                {
                    "name": f"page_{idx}_text",
                    "page": idx,
                    "bbox": None,
                    "text_hint": text_hint,
                    "text_chars": chars,
                    "placeholder": True,
                }
            )
        else:
            # 文字稀疏但图片没铺满（半扫描页 / 文字被画成轮廓）：仍渲染整页
            entry, rendered = _render_page_entry(
                path,
                idx,
                text_hint=text_hint,
                chars=chars,
                coverage=coverage,
                render_pages=render_pages,
                render_scale=render_scale,
                render_dpi=render_dpi,
                ocr_text=ocr_text,
                structured=structured,
                vision_timeout=vision_timeout,
                render_carried=render_carried,
                render_limit=render_limit,
            )
            if rendered:
                render_carried += 1
            images.append(entry)
    return images


def _extract_docx_images(
    path: Path, with_data: bool = False, data_limit: int = 0
) -> list[dict]:
    from docx import Document

    doc = Document(str(path))
    images: list[dict] = []
    carried = 0
    for rel in doc.part.rels.values():
        if "image" not in (rel.reltype or ""):
            continue
        target = getattr(rel, "target_ref", "") or ""
        entry = {
            "name": Path(str(target)).name or "image",
            "page": None,
            "bbox": None,
            "text_hint": "",
        }
        if with_data and (data_limit <= 0 or carried < data_limit):
            try:
                entry["data"] = rel.target_part.blob
                carried += 1
            except Exception:  # noqa: BLE001 单张图取字节失败 → 跳过描述
                pass
        images.append(entry)
    return images


def extract_images(
    doc_path,
    with_data: bool = False,
    data_limit: int = 0,
    render_pages: bool = True,
    render_scale: float = 3.0,
    min_chars: int = 50,
    render_dpi: int | None = None,
    ocr_text: bool = True,
    render_limit: int = 0,
    structured: bool = False,
    vision_timeout: float | None = None,
) -> list[dict]:
    """提取 PDF / Word 文档内的图片引用。

    返回 [{name, page, bbox, text_hint}]（with_data=True 时附带 data 字节，
    扫描页还会附带 ocr_text / vision_text / page_tables）；无图片或不支持的类型返回 []。

    :param render_pages: PDF 的「文字层不足」页是否渲染整页（扫描件）。
    :param render_scale: 渲染倍率（3.0 ≈ 216 DPI）。
    :param min_chars: 逐页分诊阈值，去空白后字符数低于它就走渲染。
    :param render_dpi: 指定 DPI 时优先（默认按 scale 换算）。
    :param ocr_text: 扫描页是否跑 RapidOCR（文字比视觉描述更准、可检索）。
    :param render_limit: 整页渲染的独立预算（<=0 不限），与 data_limit 解耦。
    :param structured: 扫描页是否让视觉模型按 JSON 还原正文 + 表格行列结构。
    :param vision_timeout: 扫描页结构化识别的超时（秒）。
    """
    path = Path(doc_path)
    suffix = path.suffix.lower()
    try:
        if suffix == ".pdf":
            return _extract_pdf_images(
                path,
                with_data,
                data_limit,
                render_pages,
                render_scale,
                min_chars,
                render_dpi,
                ocr_text,
                render_limit,
                structured,
                vision_timeout,
            )
        if suffix == ".docx":
            return _extract_docx_images(path, with_data, data_limit)
    except Exception:  # noqa: BLE001 依赖缺失 / 解析失败 → 降级
        return []
    return []
