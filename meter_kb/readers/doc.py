"""提供已入库文件的全文纯文本，供检索结果的「全文预览 / 全文下载」使用。

为什么不直接读 data/docs 下的物理文件：
容器通过 Docker Desktop 的 virtiofs 挂载读取「子目录 + 长中文文件名」的
文件时，读到的内容会与宿主不一致（MD5 对不上、文件头错乱），导致
python-docx / pypdf 等解析失败或得到乱码。Milvus 中保存的是入库时
正确解析出的切块文本，因此改为按 file_name 查出该文件的全部切块，
按 block_idx 升序拼接还原全文，完全不依赖容器读物理文件。
"""

import logging
import re
from html.parser import HTMLParser
from pathlib import Path

from ..config import MILVUS_COLLECTION

log = logging.getLogger(__name__)

# 文本超长时的软上限：超过则截断并标记，避免超大文件把接口 / 前端拖垮
MAX_PREVIEW_CHARS = 2_000_000  # 约 200 万字符（中文约 4MB 文本）

# 单文件切块查询上限：一个文件的切块数远低于此，留足余量
_CHUNK_QUERY_LIMIT = 16384

# block_idx 缺失时的兜底排序值（排到末尾）
_MAX_BLOCK_IDX = 1 << 30


def read_document_text(file_name: str) -> dict:
    """从向量索引读取已入库文件的全文纯文本（切块拼接还原）。

    返回 {"content": str, "format": str, "truncated": bool, "source": str}。
    file_name 不在索引中 → 抛 FileNotFoundError。
    """
    # 延迟导入：meter_kb.index 会拉 llama_index / pymilvus，
    # 只读全文预览不该为它付出导入成本（也便于单测隔离）
    from ..index import make_milvus_client

    client = make_milvus_client()
    try:
        # filter 用双引号包裹字符串字面量；文件名内的双引号做转义兜底
        # （Windows 文件名不允许双引号，此处仅为防御性编程）
        safe = file_name.replace('"', '\\"')
        rows = client.query(
            collection_name=MILVUS_COLLECTION,
            filter=f'file_name == "{safe}"',
            output_fields=["text", "block_idx"],
            limit=_CHUNK_QUERY_LIMIT,
        )
    finally:
        client.close()

    if not rows:
        raise FileNotFoundError(file_name)

    # 按切块序号升序还原文档顺序；缺序号的块排到末尾
    rows.sort(
        key=lambda r: (
            r.get("block_idx") if r.get("block_idx") is not None else _MAX_BLOCK_IDX
        )
    )
    content = "\n".join((r.get("text") or "") for r in rows)

    truncated = len(content) > MAX_PREVIEW_CHARS
    if truncated:
        content = content[:MAX_PREVIEW_CHARS]

    # 格式取自文件名后缀，仅供前端展示（不再用于选择解析器）
    ext = ""
    dot = file_name.rfind(".")
    if dot != -1:
        ext = file_name[dot + 1 :].lower()

    return {
        "content": content,
        "format": ext,
        "truncated": truncated,
        "source": "index",
    }


# ============================ 结构化解析（表格 / 图片 / 版面） ============================
# 说明：以下函数为「版面感知解析」能力，供 RAG 深化（表格/图片摘要入库、结构化解析接口）使用。
# 文本与表格结构优先走版面解析（PDF: pymupdf4llm，表格已转管道表格；
# 扫描页: pymupdf 渲染 + RapidOCR + 视觉模型 JSON 还原表格）；
# 这些依赖缺失时全部降级回标准库 + pypdf / python-docx，不阻断入库。

# Markdown 表格分隔行单元格：--- / :--: / --:
_MD_SEP_CELL = re.compile(r"^:?-{1,}:?$")
# 纯文本对齐表格：2 个及以上空格 或 制表符 作为列分隔
_PLAIN_SPLIT = re.compile(r"\t|\s{2,}")


def _split_md_row(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


def _find_caption(lines: list[str], start_idx: int) -> str:
    """取表格上方最近一行非空文本作为表标题（去掉 Markdown 标题井号）。"""
    for i in range(start_idx - 1, -1, -1):
        candidate = lines[i].strip()
        if candidate:
            return candidate.lstrip("#").strip()
    return ""


def _md_block_to_table(block: list[str], lines: list[str], start_idx: int) -> dict | None:
    rows = [_split_md_row(l) for l in block]
    sep_idx = None
    for idx, row in enumerate(rows):
        cells = [c for c in row if c]
        if cells and all(_MD_SEP_CELL.match(c) for c in cells):
            sep_idx = idx
            break
    if sep_idx is None or sep_idx == 0:
        return None
    header = rows[sep_idx - 1]
    data = [r for r in rows[sep_idx + 1 :] if any(c for c in r)]
    return {
        "caption": _find_caption(lines, start_idx),
        "rows": [header] + data,
        "html_or_md": "\n".join(block),
    }


def _parse_md_tables(lines: list[str]) -> list[dict]:
    tables: list[dict] = []
    i, n = 0, len(lines)
    while i < n:
        if lines[i].strip().startswith("|"):
            j = i
            block: list[str] = []
            while j < n and lines[j].strip().startswith("|"):
                block.append(lines[j])
                j += 1
            table = _md_block_to_table(block, lines, i)
            if table:
                tables.append(table)
            i = j
        else:
            i += 1
    return tables


class _HTMLTableParser(HTMLParser):
    """极简 HTML 表格解析：抽取 <table> 内的行 / 单元格文本。"""

    def __init__(self) -> None:
        super().__init__()
        self.tables: list[list[list[str]]] = []
        self._cur: list[list[str]] | None = None
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self._cur = []
        elif tag == "tr" and self._cur is not None:
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag):
        if tag == "table" and self._cur is not None:
            if self._cur:
                self.tables.append(self._cur)
            self._cur = None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self._cur.append(self._row)
            self._row = None
        elif tag in ("td", "th") and self._cell is not None:
            self._row.append("".join(self._cell).strip())
            self._cell = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def _parse_html_tables(text: str) -> list[dict]:
    tables: list[dict] = []
    for m in re.finditer(r"<table\b.*?</table>", text, re.IGNORECASE | re.DOTALL):
        snippet = m.group(0)
        parser = _HTMLTableParser()
        try:
            parser.feed(snippet)
        except Exception:  # noqa: BLE001 解析失败跳过该表
            continue
        for rows in parser.tables:
            if not rows:
                continue
            caption = text[: m.start()].strip().splitlines()
            caption = caption[-1].strip() if caption else ""
            tables.append(
                {"caption": caption, "rows": rows, "html_or_md": snippet}
            )
    return tables


def _split_plain_row(line: str) -> list[str]:
    return [c.strip() for c in _PLAIN_SPLIT.split(line.strip()) if c.strip()]


def _parse_plain_tables(lines: list[str]) -> list[dict]:
    """纯文本对齐表格：连续 >=2 行、列数一致且 >=2 列。"""
    tables: list[dict] = []
    i, n = 0, len(lines)
    while i < n:
        row = _split_plain_row(lines[i])
        if len(row) >= 2:
            j = i
            block: list[str] = []
            while j < n:
                r = _split_plain_row(lines[j])
                if len(r) != len(row):
                    break
                block.append(lines[j])
                j += 1
            if len(block) >= 2:
                tables.append(
                    {
                        "caption": _find_caption(lines, i),
                        "rows": [_split_plain_row(l) for l in block],
                        "html_or_md": "\n".join(block),
                    }
                )
            i = j
        else:
            i += 1
    return tables


def extract_tables(text: str) -> list[dict]:
    """从 Markdown / HTML / 纯文本对齐表格中抽取表格结构。

    返回 [{caption, rows, html_or_md}]：
      · caption：表格上方最近一行文本（表标题）；
      · rows：二维单元格（首行为表头）；
      · html_or_md：原始表格片段（Markdown 或 HTML）。
    """
    text = text or ""
    lines = text.splitlines()
    tables = _parse_md_tables(lines)
    tables.extend(_parse_html_tables(text))
    tables.extend(_parse_plain_tables(lines))
    return tables


def _read_layout_text(path: Path) -> str:
    """读取文件文本：md/txt/csv 直接读，PDF 优先版面解析，其余走 attachment。

    PDF 用 `pymupdf4llm` 转 Markdown：阅读顺序正确、**表格已转成管道表格**，
    下游 `extract_tables` 能直接解析成 rows。依赖缺失或转换失败时降级到
    `attachment.extract_text`（pypdf），保证不阻断入库。
    """
    from . import attachment

    data = path.read_bytes()
    suffix = path.suffix.lower()
    if suffix in (".txt", ".md", ".csv"):
        return attachment._read_text_like(path.name, data)
    if suffix == ".pdf":
        from .pdf_layout import pdf_to_markdown

        markdown = pdf_to_markdown(path)
        if markdown:
            return markdown
    return attachment.extract_text(path.name, data)


def _rows_to_markdown(rows: list[list[str]]) -> str:
    """把视觉模型还原的二维表转成 Markdown 管道表格（下游按同一口径解析）。"""
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    if width < 2:
        return ""
    padded = [list(r) + [""] * (width - len(r)) for r in rows]
    header = padded[0]
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(["---"] * width) + " |",
    ]
    for row in padded[1:]:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def _collect_captions(
    images: list[dict], image_opts: dict, max_images: int
) -> list[str]:
    """按页面顺序生成图片描述，嵌入图与整页渲染各花各的预算。

    - 扫描页（`vision_text` 已由结构化识别产出）直接复用，不再多调一次模型；
    - 嵌入图才花 `max_images` 预算，所以「20 页扫描件只覆盖前 6 页」不再发生。
    """
    from .vision import describe_image, format_caption

    max_chars = int(image_opts.get("max_chars", 600))
    timeout_s = image_opts.get("timeout_s")
    captions: list[str] = []
    budget = max_images
    for image in images:
        text = str(image.get("vision_text") or "").strip()
        if not text and image.get("data") and not image.get("needs_render"):
            if budget <= 0:
                continue
            budget -= 1
            try:
                text = describe_image(
                    str(image.get("name") or "image"),
                    image["data"],
                    timeout_s=timeout_s,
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


def _bigrams(text: str) -> set[str]:
    """字符二元组集合（去空白后），用于判断「这段文字是否已在正文里」。"""
    body = "".join(str(text or "").split())
    return {body[i : i + 2] for i in range(max(0, len(body) - 1))}


def _page_text_missing(
    page_text: str, body_grams: set[str], threshold: float = 0.5
) -> bool:
    """该页 OCR 文字是否「尚未出现在正文里」（按二元组覆盖率判定）。

    `pymupdf4llm` 在可用时会自己 OCR 无文字层的页（日志里有
    `Using RapidOCR for OCR processing`），这时正文已含该页内容。
    附录再写一遍等于同一段文字进两次索引（检索会重复命中、稀释精度）。

    不能用「前 N 字包含」判定：两边的 OCR 结果会在标点 / 表格分隔符上不一致
    （实测 `表1误差试验结果项目` vs `表1误差试验结果|项目`），逐字比对必然失配。
    二元组覆盖率对这类差异鲁棒：同一页通常 >0.6，未进正文的页 <0.2。
    """
    body = "".join(str(page_text or "").split())
    if len(body) < 2:
        return False  # 该页本身没识别出内容，没什么可写
    if not body_grams:
        return True  # 正文为空 → 该页内容肯定还没进正文
    grams = [body[i : i + 2] for i in range(len(body) - 1)]
    hit = sum(1 for gram in grams if gram in body_grams)
    return hit / len(grams) < threshold


def _scanned_tables(images: list[dict]) -> list[dict]:
    """扫描页视觉识别出的表格 → 与文本表格同构（补 html_or_md 供正文回填）。"""
    tables: list[dict] = []
    for image in images:
        page = image.get("page")
        for item in image.get("page_tables") or []:
            rows = item.get("rows") or []
            markdown = _rows_to_markdown(rows)
            if not markdown:
                continue
            caption = (item.get("caption") or "").strip()
            tables.append(
                {
                    "caption": caption,
                    "rows": rows,
                    "html_or_md": markdown,
                    "source": "vision",
                    "page": page,
                }
            )
    return tables


def _parse_layout_uncached(file_path, image_opts: dict | None) -> dict:
    """真正执行解析（缓存未命中时调用）。"""
    path = Path(file_path)
    text = _read_layout_text(path)
    tables = extract_tables(text)
    opts = image_opts or {}
    describe = bool(image_opts)
    max_images = int(opts.get("max_images", 6))
    # max_images=0 表示「不识别图片」：既不解码图片字节，也不渲染整页
    can_read_images = describe and max_images > 0
    render_pages = can_read_images and bool(opts.get("render_pages", True))
    images: list[dict] = []
    try:
        from .vision import extract_images

        images = extract_images(
            str(path),
            with_data=can_read_images,
            data_limit=max_images,
            # 不做图片描述时不要渲染整页：渲染结果没人用，纯属白耗 CPU
            render_pages=render_pages,
            render_scale=float(opts.get("render_scale", 3.0)),
            min_chars=int(opts.get("min_chars", 50)),
            render_dpi=int(opts.get("render_dpi", 0)) or None,
            ocr_text=bool(opts.get("ocr_text", True)),
            render_limit=int(opts.get("render_limit", 0)),
            structured=render_pages and bool(opts.get("table_structure", True)),
            vision_timeout=opts.get("timeout_s"),
        )
    except Exception:  # noqa: BLE001 图片能力不可用时降级
        images = []
        describe = False
    captions = _collect_captions(images, opts, max_images) if describe else []
    # 扫描页 OCR 文字：比视觉描述准确且可检索，由调用方并入正文
    ocr_pages = {
        int(img["page"]): str(img["ocr_text"])
        for img in images
        if img.get("ocr_text") and img.get("page")
    }
    # 版面文本里已有该页内容（pymupdf4llm 自带 OCR）时不重复写附录
    body_grams = _bigrams(text)
    ocr_in_body = len(ocr_pages)
    ocr_pages = {
        page: page_text
        for page, page_text in ocr_pages.items()
        if _page_text_missing(page_text, body_grams)
    }
    ocr_in_body -= len(ocr_pages)
    # 扫描页视觉识别出的表格接在文本表格之后（同一套回填逻辑）
    tables = tables + _scanned_tables(images)
    # 字节只用于识别，不外泄给调用方（大文档可能几十 MB）
    images = [{k: v for k, v in img.items() if k != "data"} for img in images]
    try:
        size = path.stat().st_size
    except OSError:
        size = 0
    meta = {
        "file_name": path.name,
        "ext": path.suffix.lower(),
        "size": size,
        "char_count": len(text),
        "table_count": len(tables),
        # 只数真实嵌入图片：PDF 的「有文本无图」占位条目不算一张图
        "image_count": sum(1 for img in images if not img.get("placeholder")),
        # 需要渲染却没渲染出来（关闭开关 / 渲染失败 / 预算用尽）的 PDF 页：
        # 整页内容取不到，必须能被看见
        "pages_without_text": sum(
            1 for img in images if img.get("needs_render") and not img.get("render_ok")
        ),
        "ocr_pages": ocr_pages,
        "ocr_chars": sum(len(t) for t in ocr_pages.values()),
        # 文字已由版面解析写进正文的扫描页数（pymupdf4llm 自带 OCR）：
        # 与 ocr_pages 互补，两者相加才是「扫描页总数」
        "ocr_pages_in_body": ocr_in_body,
        # 实际渲染过的页数（渲染预算 render_limit 是否生效看这里）
        "rendered_pages": sum(1 for img in images if img.get("render_ok")),
        # 被判为扫描页 / 稀疏文字页的页数
        "scanned_pages": sum(1 for img in images if img.get("needs_render")),
        "scanned_table_count": sum(
            1 for t in tables if t.get("source") == "vision"
        ),
        "image_captions": captions,
    }
    return {"text": text, "tables": tables, "images": images, "meta": meta}


def _normalize_cached(cached: dict) -> dict:
    """JSON 往返后把 ocr_pages 的字符串键还原成 int（页号排序需要）。"""
    meta = cached.get("meta")
    if isinstance(meta, dict):
        ocr_pages = meta.get("ocr_pages")
        if isinstance(ocr_pages, dict):
            meta["ocr_pages"] = {
                int(k): v for k, v in ocr_pages.items() if str(k).isdigit()
            }
    cached.setdefault("images", [])
    cached.setdefault("tables", [])
    cached.setdefault("text", "")
    return cached


def parse_with_layout(file_path, image_opts: dict | None = None) -> dict:
    """组合解析：返回 {text, tables, images, meta}。

    :param image_opts: 传 {"max_images", "timeout_s", "max_chars"} 时对文档内图片
        调视觉模型生成描述，写进 meta["image_captions"]；None（默认）不做图片描述，
        保持原有「只记引用清单」行为。

    图片提取失败（无依赖 / 解析异常）时降级为空列表，不影响文本与表格；
    图片描述失败只丢描述、不丢文档。

    解析结果按「文件指纹 + 解析配置」缓存（见 `readers.layout_cache`）：
    全量重建时同一文件不会重复渲染 / 重复 OCR / 重复调模型。
    """
    path = Path(file_path)
    try:
        from . import layout_cache

        cached = layout_cache.load(path, image_opts)
    except Exception:  # noqa: BLE001 缓存不可用 → 直接解析
        cached = None
    if cached:
        return _normalize_cached(cached)

    result = _parse_layout_uncached(path, image_opts)
    try:
        from . import layout_cache

        layout_cache.save(path, image_opts, result)
    except Exception:  # noqa: BLE001 缓存写失败不影响解析
        pass
    return result
