"""提供已入库文件的全文纯文本，供检索结果的「全文预览 / 全文下载」使用。

为什么不直接读 data/docs 下的物理文件：
容器通过 Docker Desktop 的 virtiofs 挂载读取「子目录 + 长中文文件名」的
文件时，读到的内容会与宿主不一致（MD5 对不上、文件头错乱），导致
python-docx / pypdf 等解析失败或得到乱码。Milvus 中保存的是入库时
正确解析出的切块文本，因此改为按 file_name 查出该文件的全部切块，
按 block_idx 升序拼接还原全文，完全不依赖容器读物理文件。
"""

import re
from html.parser import HTMLParser
from pathlib import Path

from ..config import MILVUS_COLLECTION
from ..index import make_milvus_client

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
# 仅依赖标准库 + 项目已有依赖（pypdf / python-docx），不引入 pymupdf 等重型依赖。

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
    """读取文件文本：md/txt/csv 直接读，其余走 attachment 解析。"""
    from . import attachment

    data = path.read_bytes()
    suffix = path.suffix.lower()
    if suffix in (".txt", ".md", ".csv"):
        return attachment._read_text_like(path.name, data)
    return attachment.extract_text(path.name, data)


def parse_with_layout(file_path) -> dict:
    """组合解析：返回 {text, tables, images, meta}。

    图片提取失败（无依赖 / 解析异常）时降级为空列表，不影响文本与表格。
    """
    path = Path(file_path)
    text = _read_layout_text(path)
    tables = extract_tables(text)
    try:
        from .vision import extract_images

        images = extract_images(str(path))
    except Exception:  # noqa: BLE001 图片能力不可用时降级
        images = []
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
        "image_count": len(images),
    }
    return {"text": text, "tables": tables, "images": images, "meta": meta}
