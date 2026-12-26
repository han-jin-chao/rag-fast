"""PDF 版面解析：数字 PDF 转 Markdown（含表格）、扫描页 OCR、整页渲染。

业界做法是「按页分诊」，不是一刀切 OCR：
1. 数字 PDF → `pymupdf4llm` 输出阅读顺序正确的 Markdown，**表格已被转成管道表格**，
   下游 `extract_tables` 能直接解析成 rows（不必再用规则猜列）。
2. 扫描页（字符数低于阈值）→ `pymupdf` 按 DPI 渲染 → `RapidOCR`（ONNX，无 torch）
   取文字。OCR 文字比视觉描述更准、可检索，用来补正文。
3. 扫描页的表格结构 → 交给视觉模型按 JSON 输出（见 vision.describe_page_structured）。

全部依赖缺失时返回 None，调用方降级到 pypdf + 纯文本，不阻断入库。
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path

log = logging.getLogger(__name__)

# OCR 引擎单例：初始化要加载 ONNX 模型（秒级），不能每页建一次
_ocr_engine = None
_ocr_lock = threading.Lock()


def pdf_to_markdown(path) -> str | None:
    """PDF → Markdown（阅读顺序 + 表格已转管道表格）。依赖缺失/失败返回 None。"""
    try:
        import pymupdf4llm
    except Exception:  # noqa: BLE001 依赖缺失 → 降级
        return None
    try:
        text = pymupdf4llm.to_markdown(str(path), show_progress=False)
    except Exception as exc:  # noqa: BLE001 解析失败 → 降级
        log.warning("PDF 转 Markdown 失败 %s：%s: %s", Path(path).name, type(exc).__name__, exc)
        return None
    text = (text or "").strip()
    return text or None


def page_profiles(path) -> list[dict]:
    """逐页版面画像：字符数 + 图片覆盖面积占比（分诊用）。

    为什么必须看覆盖面积：真实扫描件每页就是「一整张图 + 零文字层」，
    只看「有没有嵌入图」会把整页当成普通配图，永远走不到渲染分支，
    于是扫描件既没有 OCR 也没有结构还原。业界判据（Artifex / 阿里云）是
    「图片覆盖 > 25% 且原生字符很少」→ 判定为扫描页。

    依赖缺失或解析失败返回空列表，调用方降级为只看字符数。
    """
    try:
        import pymupdf
    except Exception:  # noqa: BLE001
        return []
    try:
        document = pymupdf.open(str(path))
    except Exception:  # noqa: BLE001 加密 / 损坏 → 降级
        return []
    profiles: list[dict] = []
    try:
        for index, page in enumerate(document):
            raw = page.get_text() or ""
            rect = page.rect
            page_area = max(1.0, float(rect.width) * float(rect.height))
            covered = 0.0
            image_count = 0
            try:
                infos = page.get_image_info()
                image_count = len(infos)
                for info in infos:
                    bbox = info.get("bbox")
                    if not bbox:
                        continue
                    covered += max(0.0, bbox[2] - bbox[0]) * max(
                        0.0, bbox[3] - bbox[1]
                    )
            except Exception:  # noqa: BLE001 图片信息缺失 → 覆盖率按 0 算
                covered = 0.0
            profiles.append(
                {
                    "page": index + 1,
                    "chars": len("".join(raw.split())),
                    "text_hint": " ".join(raw.split())[:80],
                    "image_count": image_count,
                    "image_coverage": round(min(1.0, covered / page_area), 4),
                }
            )
    except Exception as exc:  # noqa: BLE001
        log.warning("PDF 版面画像失败 %s：%s: %s", Path(path).name, type(exc).__name__, exc)
        return profiles
    finally:
        document.close()
    return profiles


def render_page_png(path, page_index: int, dpi: int = 300) -> bytes | None:
    """把第 page_index（从 0 开始）页渲染成 PNG。300 DPI 是业界甜点。"""
    try:
        import pymupdf
    except Exception:  # noqa: BLE001
        return None
    try:
        document = pymupdf.open(str(path))
    except Exception:  # noqa: BLE001
        return None
    try:
        if page_index < 0 or page_index >= len(document):
            return None
        pixmap = document[page_index].get_pixmap(dpi=dpi)
        return pixmap.tobytes("png")
    except Exception as exc:  # noqa: BLE001
        log.warning("PDF 页渲染失败 p%d：%s: %s", page_index + 1, type(exc).__name__, exc)
        return None
    finally:
        document.close()


def _get_ocr_engine():
    """懒加载 RapidOCR 单例；不可用时返回 None（不抛异常）。"""
    global _ocr_engine
    if _ocr_engine is not None:
        return _ocr_engine
    with _ocr_lock:
        if _ocr_engine is not None:
            return _ocr_engine
        try:
            from rapidocr_onnxruntime import RapidOCR

            _ocr_engine = RapidOCR()
        except Exception as exc:  # noqa: BLE001 模型缺失/加载失败 → 降级
            log.warning("RapidOCR 不可用，扫描页只走视觉模型：%s: %s", type(exc).__name__, exc)
            _ocr_engine = False
    return _ocr_engine or None


def ocr_image(png_bytes: bytes) -> str:
    """对渲染出的页面位图做 OCR，返回按行拼接的文字（无结果返回 ""）。"""
    engine = _get_ocr_engine()
    if engine is None or not png_bytes:
        return ""
    try:
        result, _ = engine(png_bytes)
    except Exception as exc:  # noqa: BLE001 单页识别失败不影响其他页
        log.warning("OCR 失败：%s: %s", type(exc).__name__, exc)
        return ""
    if not result:
        return ""
    lines: list[str] = []
    for item in result:
        try:
            text = str(item[1]).strip()
        except (IndexError, TypeError):
            continue
        if text:
            lines.append(text)
    return "\n".join(lines)
