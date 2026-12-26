"""文档读取 + Milvus 索引生命周期（建 / 载 / 增）。"""

import logging
from pathlib import Path
from time import perf_counter, sleep

from llama_index.core import (
    Settings,
    SimpleDirectoryReader,
    StorageContext,
    VectorStoreIndex,
)
from llama_index.core.node_parser import SentenceSplitter
from llama_index.vector_stores.milvus import MilvusVectorStore
from llama_index.vector_stores.milvus.utils import BM25BuiltInFunction
from pymilvus import DataType, MilvusClient

from . import versioning
from .config import (
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    DOCS_DIR,
    EMBEDDING_DIM,
    EMBEDDING_MODEL,
    INDEXED_FILES_QUERY_LIMIT,
    MILVUS_COLLECTION,
    MILVUS_TOKEN,
    MILVUS_URI,
    PARENT_CHILD,
    SUPPORTED_EXTS,
)

logger = logging.getLogger(__name__)


def _node_span(node) -> tuple[int | None, int | None]:
    """取节点的字符偏移区间（SentenceSplitter 切分后写入 metadata）。"""
    start = getattr(node, "start_char_offset", None)
    if start is None:
        start = node.metadata.get("start_char_offset")
    end = getattr(node, "end_char_offset", None)
    if end is None:
        end = node.metadata.get("end_char_offset")
    return start, end


def split_nodes_with_parents(documents, version: str | None = None):
    """双层切块（子母索引）：母块 = 大上下文，子块 = 检索单元。

    检索时命中的是子块；对话时把子块所属母块（更大上下文）喂给模型，
    兼顾「检索精度」与「上下文完整性」。子块 metadata 记录：
      parent_id / parent_text / parent_index / version。
    """
    parent_splitter = SentenceSplitter(
        chunk_size=PARENT_CHILD["chunk_size"], chunk_overlap=0
    )
    child_splitter = SentenceSplitter(
        chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP
    )
    parents = parent_splitter.get_nodes_from_documents(documents)
    children = child_splitter.get_nodes_from_documents(documents)

    parents_by_doc: dict[str, list] = {}
    for p in parents:
        parents_by_doc.setdefault(p.metadata.get("file_name", ""), []).append(p)
    for lst in parents_by_doc.values():
        lst.sort(key=lambda n: (_node_span(n)[0] or 0))

    parent_seq: dict[str, int] = {}
    for c in children:
        # 版本标签：检索按此过滤，回滚 / 清理按此定位
        c.metadata["version"] = version if version else ""
        fn = c.metadata.get("file_name", "")
        plist = parents_by_doc.get(fn, [])
        cs, _ = _node_span(c)
        chosen = None
        if cs is not None:
            for p in plist:
                ps, pe = _node_span(p)
                if ps is not None and ps <= cs < (pe if pe is not None else ps + 1):
                    chosen = p
                    break
        if chosen is None and plist:
            # 偏移缺失时退回文本包含关系，再退回首个母块
            chosen = next(
                (p for p in plist if c.text and c.text[:200] in p.text), plist[0]
            )
        if chosen is not None:
            pid = chosen.node_id
            seq = parent_seq.get(pid, 0)
            parent_seq[pid] = seq + 1
            c.metadata["parent_id"] = pid
            c.metadata["parent_text"] = chosen.text
            c.metadata["parent_index"] = seq
    return children


def _rel_path(file_path: str) -> str:
    """文件相对 DOCS_DIR 的 POSIX 路径（如 subdir/xxx.md）。

    跨目录同名文件靠 rel_path 区分；取不到相对路径时退回文件名。
    """
    try:
        return Path(file_path).resolve().relative_to(Path(DOCS_DIR).resolve()).as_posix()
    except (ValueError, OSError):
        return Path(file_path).name


# 表格内容补写进正文时的小节标题（与 vision.CAPTION_HEADER 并列）
TABLE_APPENDIX_HEADER = "## 附录：文档内表格"


def _table_digest(tables) -> str:
    """把表格结构压成一行摘要（供检索时展示），如 "3 张表；首表：参数|典型值"。"""
    if not tables:
        return ""
    first = tables[0] or {}
    header = first.get("rows") or []
    head = "|".join(header[0]) if header else ""
    return f"{len(tables)} 张表；首表：{head[:80]}"


def _set_doc_text(doc, text: str) -> None:
    """替换文档正文。

    llama_index 的 ``Document.text`` 是只读 property（``get_content()`` 的别名），
    正文实际落在 ``text_resource.text`` 上，直接赋值会抛
    ``AttributeError: property 'text' of 'Document' object has no setter``。
    """
    resource = getattr(doc, "text_resource", None)
    if resource is not None:
        resource.text = text
    else:
        doc.set_content(text)


def _append_doc_text(doc, block: str) -> None:
    """把附加块（图片描述 / 兜底表格附录）拼到正文末尾。"""
    current = getattr(doc, "text", "") or ""
    _set_doc_text(doc, f"{current.rstrip()}\n\n{block}\n")


def _body_has_tables(text: str, tables) -> bool:
    """正文是否已包含这些表格（md/txt 原文自带表格时不再补写，避免重复）。

    用整段表格片段比对而不是「表头首格文本」：后者会被正文里恰好出现的同名词
    误判（如 docx 段落「表 1 关键指标」含「指标」，会误认为表格已在正文里）。
    """
    fragments = [(t.get("html_or_md") or "").strip() for t in tables]
    fragments = [f for f in fragments if f]
    if not fragments:
        return True
    return all(f in text for f in fragments)


def _table_appendix(tables) -> str:
    """把表格序列化成附录块：表标题（如有）+ 原始表格片段。"""
    parts: list[str] = []
    for table in tables:
        fragment = (table.get("html_or_md") or "").strip()
        if not fragment:
            continue
        caption = (table.get("caption") or "").strip()
        parts.append(f"**{caption}**\n\n{fragment}" if caption else fragment)
    return "\n\n".join(parts)


OCR_APPENDIX_HEADER = "## 附录：扫描页 OCR 文字（OCR 识别，可能有误）"
SCANNED_TABLE_APPENDIX_HEADER = "## 附录：扫描页表格结构还原（视觉模型生成，可能有误）"


def _ocr_appendix(ocr_pages: dict) -> str:
    """把扫描页 OCR 文字按页号拼成附录块（页号经 JSON 缓存往返后会变成字符串）。"""
    parts: list[str] = []
    for page in sorted(ocr_pages, key=lambda p: int(p)):
        text = (ocr_pages[page] or "").strip()
        if text:
            parts.append(f"### 第 {page} 页\n\n{text}")
    return "\n\n".join(parts)


def _merge_tables_into_body(doc, tables, layout_text: str, label: str) -> None:
    """把表格写进正文，保住原位置。

    正文缺表格（docx / pdf）时有两种写法：
    1. 优先：用版面解析的完整正文（段落与表格按原顺序）替换 SimpleDirectoryReader
       的正文——表格回到原来的位置，读者/检索都能看到上下文。
       加长度护栏：版面文本不足原文一半时放弃替换，宁可少写也不丢内容。
    2. 兜底：替换不了就把表格序列化追加到文末附录（保住内容，丢位置）。
    """
    original = getattr(doc, "text", "") or ""
    if _body_has_tables(original, tables):
        return  # 正文本来就有表格，不动

    if layout_text.strip() and len(layout_text) >= len(original) * 0.5:
        try:
            _set_doc_text(doc, layout_text)
            doc.metadata["table_merged"] = True
            return
        except Exception as exc:  # noqa: BLE001 替换失败退回附录
            logger.warning(
                "替换正文失败 %s（退回附录追加）：%s: %s",
                label,
                type(exc).__name__,
                exc,
            )

    appendix = _table_appendix(tables)
    if not appendix:
        return
    try:
        _append_doc_text(doc, f"{TABLE_APPENDIX_HEADER}\n\n{appendix}")
        doc.metadata["table_appended"] = True
    except Exception as exc:  # noqa: BLE001 表格补写失败不阻断入库
        logger.warning("写入表格正文失败 %s：%s: %s", label, type(exc).__name__, exc)


def _attach_layout_metadata(doc) -> None:
    """为单个文档附加版面摘要 metadata（表格/图片数量与摘要）；失败静默跳过。

    - 表格：`table_count` / `table_digest`；正文本来没有表格（docx / pdf）时把表格
      写进正文（优先按原位置替换，失败退回文末附录），否则「知道有 3 张表」但内容检索不到。
      扫描页的表格来自视觉模型 JSON，不在版面文本里，单独作为附录补写。
    - 图片：`LAYOUT_SUMMARY["image_describe"]` 开启时由视觉模型生成描述，
      拼进正文末尾，让「图里写了什么」可检索。
    - 扫描页：OCR 文字（RapidOCR）与表格结构（视觉模型）分别进附录。
    两者失败都只丢附加内容，文档仍按原文入库。
    """
    file_path = doc.metadata.get("file_path")
    if not file_path:
        return
    from .config import LAYOUT_SUMMARY

    image_opts = None
    if LAYOUT_SUMMARY.get("image_describe", False):
        image_opts = {
            "max_images": int(LAYOUT_SUMMARY.get("image_max", 6)),
            "timeout_s": float(LAYOUT_SUMMARY.get("image_timeout_s", 30.0)),
            "max_chars": int(LAYOUT_SUMMARY.get("image_caption_chars", 600)),
            "render_pages": bool(LAYOUT_SUMMARY.get("pdf_render_pages", True)),
            "render_scale": float(LAYOUT_SUMMARY.get("pdf_render_scale", 3.0)),
            "min_chars": int(LAYOUT_SUMMARY.get("pdf_min_chars_per_page", 50)),
            "render_dpi": int(LAYOUT_SUMMARY.get("pdf_render_dpi", 300)),
            "ocr_text": bool(LAYOUT_SUMMARY.get("ocr_text", True)),
            "render_limit": int(LAYOUT_SUMMARY.get("pdf_render_max_pages", 20)),
            "table_structure": bool(LAYOUT_SUMMARY.get("pdf_table_structure", True)),
        }
    try:
        from .readers.doc import parse_with_layout

        layout = parse_with_layout(file_path, image_opts=image_opts)
    except Exception:  # noqa: BLE001 版面解析失败不影响入库
        return
    meta = layout.get("meta") or {}
    tables = layout.get("tables") or []
    label = meta.get("file_name") or file_path
    doc.metadata["table_count"] = meta.get("table_count", 0)
    doc.metadata["image_count"] = meta.get("image_count", 0)
    doc.metadata["table_digest"] = _table_digest(tables)
    no_text_pages = int(meta.get("pages_without_text", 0) or 0)
    if no_text_pages:
        doc.metadata["pages_without_text"] = no_text_pages
        logger.warning(
            "文档 %s 有 %d 页既无文字层也无嵌入图（扫描页未取到），内容将不可检索",
            label,
            no_text_pages,
        )

    # 扫描页的表格结构不在版面文本里（文字层本来就没有），必须单独补写，
    # 否则会被上面的「整篇替换正文」一起丢掉
    scanned_tables = [t for t in tables if t.get("source") == "vision"]
    text_tables = [t for t in tables if t.get("source") != "vision"]
    if text_tables:
        _merge_tables_into_body(doc, text_tables, layout.get("text") or "", label)
    if scanned_tables:
        appendix = _table_appendix(scanned_tables)
        if appendix:
            try:
                _append_doc_text(
                    doc, f"{SCANNED_TABLE_APPENDIX_HEADER}\n\n{appendix}"
                )
                doc.metadata["scanned_table_count"] = len(scanned_tables)
            except Exception as exc:  # noqa: BLE001 补写失败不阻断入库
                logger.warning(
                    "写入扫描页表格失败 %s：%s: %s", label, type(exc).__name__, exc
                )

    # 扫描页 OCR 文字并入正文（比视觉描述准、可检索）
    ocr_pages = meta.get("ocr_pages") or {}
    ocr_block = _ocr_appendix(ocr_pages)
    if ocr_block:
        try:
            _append_doc_text(doc, f"{OCR_APPENDIX_HEADER}\n\n{ocr_block}")
            doc.metadata["ocr_page_count"] = len(ocr_pages)
        except Exception as exc:  # noqa: BLE001 OCR 写入失败不阻断入库
            logger.warning("写入 OCR 文字失败 %s：%s: %s", label, type(exc).__name__, exc)

    captions = meta.get("image_captions") or []
    if not captions:
        return
    try:
        from .readers.vision import caption_block

        _append_doc_text(doc, caption_block(captions))
        doc.metadata["image_caption_count"] = len(captions)
        doc.metadata["image_captions"] = "；".join(captions)
    except Exception as exc:  # noqa: BLE001 描述写入失败不阻断入库
        logger.warning("写入图片描述失败 %s：%s: %s", label, type(exc).__name__, exc)
        return
    logger.info("文档 %s：识别 %d 张图片并写入正文", label, len(captions))


def _iter_doc_files() -> list[Path]:
    """枚举 DOCS_DIR 下受支持的文件（与 SimpleDirectoryReader 的扩展名口径一致）。"""
    root = Path(DOCS_DIR)
    exts = {ext.lower() for ext in SUPPORTED_EXTS}
    if not root.exists():
        return []
    return sorted(
        p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in exts
    )


def _resolved(path) -> str:
    """路径归一化（大小写 / 分隔符 / 软链），用于目录文件集与已读文档集求差。"""
    try:
        return str(Path(path).resolve()).lower()
    except OSError:
        return str(path).lower()


def _find_skipped_files(documents) -> list[str]:
    """找出「目录里有、但没被读成 Document」的文件（解析失败被 reader 跳过的）。

    SimpleDirectoryReader 内部对单文件解析失败只打印 ``Skipping...`` 并继续，
    不抛异常，所以调用方拿不到失败清单；这里用目录文件集与已读文档集求差得到。
    """
    loaded = {
        _resolved(doc.metadata["file_path"])
        for doc in documents
        if doc.metadata.get("file_path")
    }
    return [
        _rel_path(str(path))
        for path in _iter_doc_files()
        if _resolved(path) not in loaded
    ]


def load_documents(with_layout: bool = False, failed: list[str] | None = None):
    """读取全部文档。

    :param with_layout: 是否附加表格/图片摘要 metadata（默认关闭，保持原有行为）。
    :param failed: 传入 list 时，把未能读成 Document 的文件（rel_path）追加进去，
        供调用方告警——否则「坏了 3 个文件」只会躺在服务日志里，页面上看不出来。
    """
    documents = list(
        SimpleDirectoryReader(
            input_dir=DOCS_DIR,
            recursive=True,
            required_exts=SUPPORTED_EXTS,
        ).load_data()
    )

    # 写入 rel_path：增量去重 / 列表聚合按此区分跨目录同名文件
    for doc in documents:
        file_path = doc.metadata.get("file_path")
        if file_path:
            doc.metadata["rel_path"] = _rel_path(file_path)
        # 可选：附加表格/图片摘要 metadata（默认关闭，保持原有行为）
        if with_layout:
            _attach_layout_metadata(doc)

    if failed is not None:
        failed.extend(_find_skipped_files(documents))
        if failed:
            logger.warning(
                "本次跳过 %d 个无法解析的文档：%s", len(failed), "、".join(failed)
            )
    return documents


def _review_documents(
    docs, block_reject: bool, block_warn: bool
) -> tuple[list, dict]:
    """入库质检门禁：按 rag_guard.review_document 的 verdict 分级处置文档。

    :param block_reject: reject 文档是否剔除（不写入向量）。
    :param block_warn: warn 文档是否剔除。
    :return: (保留的文档列表, 统计 {"pass": n, "warn": [文件名], "reject": [文件名]})。

    质检能力不可用 / 单个文档质检抛异常时按 pass 处理——不能因为质检失败而
    让原本能入库的文档入不了库。INGEST_REVIEW.enabled=False 时整体跳过质检。
    """
    from .config import INGEST_REVIEW
    from .rag_guard.review import review_document

    stats: dict = {"pass": 0, "warn": [], "reject": []}
    if not INGEST_REVIEW.get("enabled", False):
        stats["pass"] = len(docs)
        return docs, stats

    kept = []
    for doc in docs:
        meta = getattr(doc, "metadata", None) or {}
        name = meta.get("file_name") or meta.get("rel_path") or ""
        try:
            result = review_document(name, doc.text)
        except Exception as exc:  # noqa: BLE001 质检失败降级放行，绝不阻断入库
            logger.warning(
                "入库质检跳过 %s（质检异常，按 pass 处理）：%s: %s",
                name or "<未知文件>",
                type(exc).__name__,
                exc,
            )
            stats["pass"] += 1
            kept.append(doc)
            continue
        verdict = (result or {}).get("verdict", "pass")
        if verdict == "warn":
            stats["warn"].append(name)
            if not block_warn:
                kept.append(doc)
        elif verdict == "reject":
            stats["reject"].append(name)
            if not block_reject:
                kept.append(doc)
        else:
            stats["pass"] += 1
            kept.append(doc)

    logger.info(
        "入库质检：pass=%d warn=%d reject=%d；warn 文件：%s；reject 文件：%s",
        stats["pass"],
        len(stats["warn"]),
        len(stats["reject"]),
        "、".join(stats["warn"]) or "-",
        "、".join(stats["reject"]) or "-",
    )
    return kept, stats


def make_milvus_client(retries: int = 60, delay: float = 2.0) -> MilvusClient:
    """创建 Milvus 客户端。

    Milvus 跑在宿主机 / 独立容器，可能比本服务慢启动；启动即失败会导致容器
    崩溃重启循环（后端调用 ai-service 报 Connection refused）。这里主动探测并
    等待就绪，避免因启动时序问题退出。
    """
    last_exc: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            client = MilvusClient(uri=MILVUS_URI, token=MILVUS_TOKEN)
            # 主动探测一次，避免懒连接假成功
            client.has_collection(collection_name=MILVUS_COLLECTION)
            if attempt > 1:
                print(f"  [Milvus] 第 {attempt} 次尝试已就绪：{MILVUS_URI}", flush=True)
            return client
        except Exception as exc:
            last_exc = exc
            print(f"  [Milvus] 等待就绪 ({attempt}/{retries})：{MILVUS_URI}", flush=True)
            sleep(delay)
    raise RuntimeError(
        f"无法连接 Milvus ({MILVUS_URI})，已重试 {retries} 次，"
        "请确认 Milvus 2.6 已启动且 19530 端口可用。"
    ) from last_exc


def make_vector_store(overwrite: bool = False) -> MilvusVectorStore:
    # 混合检索：bge-m3 密集向量 + Milvus 内置 BM25（中文分词），RRF 融合
    return MilvusVectorStore(
        uri=MILVUS_URI,
        token=MILVUS_TOKEN,
        collection_name=MILVUS_COLLECTION,
        dim=EMBEDDING_DIM,
        overwrite=overwrite,
        enable_sparse=True,
        sparse_embedding_function=BM25BuiltInFunction(
            analyzer_params={"type": "chinese"}
        ),
        hybrid_ranker="RRFRanker",
    )


def _add_version_field(client: MilvusClient) -> None:
    """在 meter_docs 上新增 version 字段（VARCHAR, max_length=64, nullable, default=''）。

    不同 pymilvus 版本方法名不同：优先 add_collection_field，回退 add_field。
    """
    kwargs = dict(
        collection_name=MILVUS_COLLECTION,
        field_name="version",
        max_length=64,
        nullable=True,
        default_value="",
    )
    if hasattr(client, "add_collection_field"):
        client.add_collection_field(data_type=DataType.VARCHAR, **kwargs)
    elif hasattr(client, "add_field"):
        client.add_field(field_type=DataType.VARCHAR, **kwargs)
    else:
        raise AttributeError("MilvusClient 不支持新增字段（无 add_collection_field / add_field）")


def ensure_version_field() -> dict:
    """确保 meter_docs 有 version 字段；返回报告 dict。

    字段 schema：VARCHAR, max_length=64, nullable=True, default_value=''。
    新增字段失败时保留原集合（不重建，避免清空线上索引），置 rebuilt=False /
    field_present=False 并给出人工备份后重建的提示，然后抛 RuntimeError。
    """
    report = {"field_present": False, "added": False, "rebuilt": False, "message": ""}
    client = make_milvus_client()
    try:
        if not client.has_collection(collection_name=MILVUS_COLLECTION):
            report["message"] = f"集合 {MILVUS_COLLECTION} 不存在，无需处理"
            return report
        names = {
            f.get("name")
            for f in client.describe_collection(collection_name=MILVUS_COLLECTION).get("fields", [])
        }
        if "version" in names:
            report["field_present"] = True
            report["message"] = "version 字段已存在"
            return report
        try:
            _add_version_field(client)
            report["added"] = True
            report["field_present"] = True
            report["message"] = "已新增 version 字段（VARCHAR/64, nullable, default=''）"
            print(f"  [版本] {report['message']}", flush=True)
            return report
        except Exception as exc:  # noqa: BLE001 新增字段失败 → 保留原集合，交由人工处理
            report["rebuilt"] = False
            report["field_present"] = False
            report["message"] = (
                f"新增 version 字段失败，已保留原集合，需人工备份后重建"
                f"（{exc}）"
            )
            print(f"  [版本] {report['message']}", flush=True)
            raise RuntimeError(
                f"新增 version 字段失败，已保留原集合 {MILVUS_COLLECTION}，"
                f"需人工备份后重建；原始异常：{exc}"
            ) from exc
    finally:
        client.close()


def _count_version_chunks(version: str) -> int:
    """统计某版本已写入的 chunk 数（Milvus 不支持 GROUP BY，分页查回计数）。"""
    if not version:
        return 0
    client = make_milvus_client()
    try:
        if not client.has_collection(collection_name=MILVUS_COLLECTION):
            return 0
        expr = f'version == "{version}"'
        total = 0
        offset = 0
        while True:
            rows = client.query(
                collection_name=MILVUS_COLLECTION,
                filter=expr,
                output_fields=["id"],
                limit=INDEXED_FILES_QUERY_LIMIT,
                offset=offset,
            )
            if not rows:
                break
            total += len(rows)
            if len(rows) < INDEXED_FILES_QUERY_LIMIT:
                break
            offset += INDEXED_FILES_QUERY_LIMIT
        return total
    finally:
        client.close()


def create_or_load_index(
    rebuild: bool = False, version: str | None = None, force: bool = False
) -> VectorStoreIndex:
    """建 / 载向量索引。

    :param rebuild: True=覆盖重建（overwrite，旧数据被清掉，用于 CLI --rebuild-index）。
    :param version: 写入块携带的版本号；为空时取 active 版本，再退化为新建版本号。
    :param force: True=强制走写入路径（不覆盖旧数据），用于版本全量重建（旧版本保留可回滚）。
    """
    client = make_milvus_client()
    try:
        exists = client.has_collection(collection_name=MILVUS_COLLECTION)
        if exists and not rebuild and not force:
            print(f"加载已有向量索引：{MILVUS_COLLECTION}", flush=True)
            return VectorStoreIndex.from_vector_store(
                make_vector_store(), embed_model=Settings.embed_model
            )

        # 写入路径：确定本次写入的版本号（入参 → active → 新建）
        version = version or versioning.get_active_version() or versioning.new_version()

        from .config import INGEST_REVIEW, LAYOUT_SUMMARY

        print(f"读取 {DOCS_DIR} 文档...", flush=True)
        t0 = perf_counter()
        failed: list[str] = []
        documents = load_documents(
            with_layout=LAYOUT_SUMMARY.get("enabled", False), failed=failed
        )
        print(
            f"读取完成：{len(documents)} 个，用时 {perf_counter() - t0:.1f}s",
            flush=True,
        )
        if failed:
            print(f"  跳过 {len(failed)} 个无法解析的文件：{'、'.join(failed)}", flush=True)

        # 全量重建同样过入库质检门禁，保证与增量入库口径一致
        documents, _ = _review_documents(
            documents,
            block_reject=INGEST_REVIEW.get("reject_block", True),
            block_warn=INGEST_REVIEW.get("warn_block", False),
        )

        print(
            f"切分文档（子块={CHUNK_SIZE}/母块={PARENT_CHILD['chunk_size']}, overlap={CHUNK_OVERLAP}）...",
            flush=True,
        )
        t0 = perf_counter()
        nodes = split_nodes_with_parents(documents, version=version)
        print(f"切分完成：{len(nodes)} 子块（含母块上下文），用时 {perf_counter() - t0:.1f}s", flush=True)

        print(f"向量化 {len(nodes)} 块（{EMBEDDING_MODEL}）...", flush=True)
        t0 = perf_counter()
        storage = StorageContext.from_defaults(
            vector_store=make_vector_store(overwrite=rebuild)
        )
        # 集合已建 / 重建，补 version 字段（overwrite 会重建集合，必须在其后执行）
        ensure_version_field()
        index = VectorStoreIndex(
            nodes,
            storage_context=storage,
            embed_model=Settings.embed_model,
            show_progress=True,
            insert_batch_size=64,
        )
        print(
            f"写入完成：{MILVUS_COLLECTION}（version={version}），用时 {perf_counter() - t0:.1f}s",
            flush=True,
        )
        return index
    finally:
        client.close()


def get_indexed_file_names() -> set[str]:
    """查询已入库文件的去重键集合（增量入库时用来去重）。

    去重键优先用 rel_path（跨目录同名文件可区分），旧数据没有 rel_path 时
    回退用 file_name。Milvus 不支持 GROUP BY，循环分页查全量后在 Python 端去重。
    """
    client = make_milvus_client()
    try:
        if not client.has_collection(collection_name=MILVUS_COLLECTION):
            return set()
        keys: set[str] = set()
        page_size = INDEXED_FILES_QUERY_LIMIT
        offset = 0
        while True:
            rows = client.query(
                collection_name=MILVUS_COLLECTION,
                filter="",
                output_fields=["file_name", "rel_path"],
                limit=page_size,
                offset=offset,
            )
            if not rows:
                break
            for r in rows:
                key = r.get("rel_path") or r.get("file_name")
                if key:
                    keys.add(key)
            if len(rows) < page_size:
                break
            offset += page_size
        return keys
    finally:
        client.close()


def _normalize_doc_key(file_name: str) -> str:
    """规范化文件标识：反斜杠转 `/`，去掉开头 `./` 与 `/`，统一为 POSIX 相对路径。"""
    key = (file_name or "").strip().replace("\\", "/")
    key = key.lstrip("/")
    while key.startswith("./"):
        key = key[len("./") :]
    return key.strip()


def resolve_doc_file(file_name: str, client=None) -> tuple[str, str]:
    """把外部传入的文件标识解析为索引中真实存储的 (file_name, rel_path)。

    兼容三种入参写法：
      1. 完整相对路径（/documents 列表返回的 fileName）：`分类/xxx.md`
      2. basename：`xxx.md`
      3. Windows 风格路径：`分类\\xxx.md`

    匹配策略：先精确匹配 rel_path（跨目录同名文件靠它区分）；未命中再按
    basename 兜底——唯一 rel_path 才命中，跨目录重名抛 ValueError（调用方转 400）。
    完全无命中抛 FileNotFoundError。返回的 rel_path 可能为空串（旧数据未写该字段）。
    """
    key = _normalize_doc_key(file_name)
    base = key.rsplit("/", 1)[-1]
    if not key or not base or base in (".", ".."):
        raise ValueError("文件名不合法，请提供完整路径")

    own_client = client is None
    query_client = client if client is not None else make_milvus_client()
    rows: list[dict] = []
    try:
        if query_client.has_collection(collection_name=MILVUS_COLLECTION):
            safe_key = key.replace('"', '\\"')
            safe_base = base.replace('"', '\\"')
            # rel_path / file_name 精确键 + basename 兜底，一次查回后本地判唯一
            rows = (
                query_client.query(
                    collection_name=MILVUS_COLLECTION,
                    filter=(
                        f'rel_path == "{safe_key}" or '
                        f'file_name == "{safe_key}" or '
                        f'file_name == "{safe_base}"'
                    ),
                    output_fields=["file_name", "rel_path"],
                    limit=INDEXED_FILES_QUERY_LIMIT,
                )
                or []
            )
    finally:
        if own_client:
            query_client.close()

    # 1) 精确命中 rel_path（/documents 列表返回的 fileName 即此形态）
    rel_names = {
        r["rel_path"]: (r.get("file_name") or "")
        for r in rows
        if r.get("rel_path")
    }
    if rel_names.get(key):
        return rel_names[key], key

    # 2) 按 basename 兜底
    matched = [r for r in rows if (r.get("file_name") or "") == base]
    if not matched:
        raise FileNotFoundError(f"索引中不存在该文件：{file_name}")
    rels = sorted({r["rel_path"] for r in matched if r.get("rel_path")})
    if len(rels) > 1:
        raise ValueError(
            f"文件名不唯一：{base} 命中 {len(rels)} 个文件，请提供完整路径"
        )
    if rels:
        rel = rels[0]
        return next(r["file_name"] for r in matched if r.get("rel_path") == rel), rel
    # 旧数据未写 rel_path：按 file_name 命中，无法判重，直接返回
    return base, ""


def add_new_documents(index: VectorStoreIndex, version: str | None = None) -> dict:
    """增量入库：只向量化并追加 data/docs 里尚未入库的新文档，不动旧数据。

    新块带 version（默认取当前 active 版本）；无 active 版本时 version 为空串。
    入库前过质检门禁（INGEST_REVIEW），返回
    {"indexed": n, "review": stats, "failed": [无法解析的文件]}。
    """
    from .config import INGEST_REVIEW, LAYOUT_SUMMARY

    version = version or versioning.get_active_version()
    ensure_version_field()
    existing = get_indexed_file_names()
    print(f"已入库 {len(existing)} 个文件，扫描 {DOCS_DIR}...", flush=True)

    failed: list[str] = []
    new_docs = [
        d
        for d in load_documents(
            with_layout=LAYOUT_SUMMARY.get("enabled", False), failed=failed
        )
        if (d.metadata.get("rel_path") or d.metadata.get("file_name")) not in existing
    ]

    # 入库质检门禁：reject 默认剔除，warn 默认放行（见 INGEST_REVIEW）
    new_docs, review_stats = _review_documents(
        new_docs,
        block_reject=INGEST_REVIEW.get("reject_block", True),
        block_warn=INGEST_REVIEW.get("warn_block", False),
    )

    if not new_docs:
        print("没有新文档需要添加。")
        return {"indexed": 0, "review": review_stats, "failed": failed}

    print(f"发现 {len(new_docs)} 个新文档：")
    for doc in new_docs:
        print(f"  - {doc.metadata.get('rel_path') or doc.metadata.get('file_name')}")
    if failed:
        print(f"  跳过 {len(failed)} 个无法解析的文件：{'、'.join(failed)}", flush=True)

    t0 = perf_counter()
    nodes = split_nodes_with_parents(new_docs, version=version)
    print(f"切分 {len(nodes)} 子块（含母块上下文），开始向量化写入...", flush=True)
    index.insert_nodes(nodes)
    print(f"新增完成（version={version}），用时 {perf_counter() - t0:.1f}s", flush=True)
    return {"indexed": len(new_docs), "review": review_stats, "failed": failed}


def rebuild_with_version(version: str | None = None) -> str:
    """全量重建并原子切换版本：新建版本 → begin_build → 全量重建 → activate。

    重建走「追加写入」（不覆盖旧数据），旧版本 chunk 保留，切换失败可回滚。
    失败时回滚到上一个 active 版本并抛出异常。返回本次构建的版本号。
    """
    version = version or versioning.new_version()
    versioning.begin_build(version)
    try:
        # force=True：强制全量写入且不 overwrite，旧版本数据保留供回滚
        create_or_load_index(rebuild=False, version=version, force=True)
        chunk_count = _count_version_chunks(version)
        versioning.activate(version, chunk_count=chunk_count)
    except Exception:
        versioning.rollback()
        raise
    print(f"  [版本] 重建完成并激活：{version}（{chunk_count} 块）", flush=True)
    return version
