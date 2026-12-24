"""文档读取 + Milvus 索引生命周期（建 / 载 / 增）。"""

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
from pymilvus import MilvusClient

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


def _node_span(node) -> tuple[int | None, int | None]:
    """取节点的字符偏移区间（SentenceSplitter 切分后写入 metadata）。"""
    start = getattr(node, "start_char_offset", None)
    if start is None:
        start = node.metadata.get("start_char_offset")
    end = getattr(node, "end_char_offset", None)
    if end is None:
        end = node.metadata.get("end_char_offset")
    return start, end


def split_nodes_with_parents(documents):
    """双层切块（子母索引）：母块 = 大上下文，子块 = 检索单元。

    检索时命中的是子块；对话时把子块所属母块（更大上下文）喂给模型，
    兼顾「检索精度」与「上下文完整性」。子块 metadata 记录：
      parent_id / parent_text / parent_index。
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


def load_documents():
    documents = SimpleDirectoryReader(
        input_dir=DOCS_DIR,
        recursive=True,
        required_exts=SUPPORTED_EXTS,
    ).load_data()
    # 写入 rel_path：增量去重 / 列表聚合按此区分跨目录同名文件
    for doc in documents:
        file_path = doc.metadata.get("file_path")
        if file_path:
            doc.metadata["rel_path"] = _rel_path(file_path)
    return documents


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


def create_or_load_index(rebuild: bool = False) -> VectorStoreIndex:
    client = make_milvus_client()
    try:
        exists = client.has_collection(collection_name=MILVUS_COLLECTION)
        if exists and not rebuild:
            print(f"加载已有向量索引：{MILVUS_COLLECTION}", flush=True)
            return VectorStoreIndex.from_vector_store(
                make_vector_store(), embed_model=Settings.embed_model
            )

        print(f"读取 {DOCS_DIR} 文档...", flush=True)
        t0 = perf_counter()
        documents = load_documents()
        print(
            f"读取完成：{len(documents)} 个，用时 {perf_counter() - t0:.1f}s",
            flush=True,
        )

        print(
            f"切分文档（子块={CHUNK_SIZE}/母块={PARENT_CHILD['chunk_size']}, overlap={CHUNK_OVERLAP}）...",
            flush=True,
        )
        t0 = perf_counter()
        nodes = split_nodes_with_parents(documents)
        print(f"切分完成：{len(nodes)} 子块（含母块上下文），用时 {perf_counter() - t0:.1f}s", flush=True)

        print(f"向量化 {len(nodes)} 块（{EMBEDDING_MODEL}）...", flush=True)
        t0 = perf_counter()
        storage = StorageContext.from_defaults(
            vector_store=make_vector_store(overwrite=rebuild)
        )
        index = VectorStoreIndex(
            nodes,
            storage_context=storage,
            embed_model=Settings.embed_model,
            show_progress=True,
            insert_batch_size=64,
        )
        print(
            f"写入完成：{MILVUS_COLLECTION}，用时 {perf_counter() - t0:.1f}s",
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


def add_new_documents(index: VectorStoreIndex) -> None:
    """增量入库：只向量化并追加 data/docs 里尚未入库的新文档，不动旧数据。"""
    existing = get_indexed_file_names()
    print(f"已入库 {len(existing)} 个文件，扫描 {DOCS_DIR}...", flush=True)

    new_docs = [
        d
        for d in load_documents()
        if (d.metadata.get("rel_path") or d.metadata.get("file_name")) not in existing
    ]
    if not new_docs:
        print("没有新文档需要添加。")
        return

    print(f"发现 {len(new_docs)} 个新文档：")
    for doc in new_docs:
        print(f"  - {doc.metadata.get('rel_path') or doc.metadata.get('file_name')}")

    t0 = perf_counter()
    nodes = split_nodes_with_parents(new_docs)
    print(f"切分 {len(nodes)} 子块（含母块上下文），开始向量化写入...", flush=True)
    index.insert_nodes(nodes)
    print(f"新增完成，用时 {perf_counter() - t0:.1f}s", flush=True)
