"""文档读取 + Milvus 索引生命周期（建 / 载 / 增）。"""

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
    SUPPORTED_EXTS,
)


def load_documents():
    return SimpleDirectoryReader(
        input_dir=DOCS_DIR,
        recursive=True,
        required_exts=SUPPORTED_EXTS,
    ).load_data()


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

        print(f"切分文档（chunk={CHUNK_SIZE}, overlap={CHUNK_OVERLAP}）...", flush=True)
        t0 = perf_counter()
        nodes = SentenceSplitter(
            chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP
        ).get_nodes_from_documents(documents)
        print(f"切分完成：{len(nodes)} 块，用时 {perf_counter() - t0:.1f}s", flush=True)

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
    """查询已入库的文件名集合（增量入库时用来去重）。

    Milvus 不支持 GROUP BY，查出所有节点的 file_name 后在 Python 端用 set 去重。
    """
    client = make_milvus_client()
    try:
        if not client.has_collection(collection_name=MILVUS_COLLECTION):
            return set()
        rows = client.query(
            collection_name=MILVUS_COLLECTION,
            filter="",
            output_fields=["file_name"],
            limit=INDEXED_FILES_QUERY_LIMIT,
        )
        return {r["file_name"] for r in rows if r.get("file_name")}
    finally:
        client.close()


def add_new_documents(index: VectorStoreIndex) -> None:
    """增量入库：只向量化并追加 data/docs 里尚未入库的新文档，不动旧数据。"""
    existing = get_indexed_file_names()
    print(f"已入库 {len(existing)} 个文件，扫描 {DOCS_DIR}...", flush=True)

    new_docs = [
        d for d in load_documents() if d.metadata.get("file_name") not in existing
    ]
    if not new_docs:
        print("没有新文档需要添加。")
        return

    print(f"发现 {len(new_docs)} 个新文档：")
    for doc in new_docs:
        print(f"  - {doc.metadata.get('file_name')}")

    t0 = perf_counter()
    nodes = SentenceSplitter(
        chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP
    ).get_nodes_from_documents(new_docs)
    print(f"切分 {len(nodes)} 块，开始向量化写入...", flush=True)
    index.insert_nodes(nodes)
    print(f"新增完成，用时 {perf_counter() - t0:.1f}s", flush=True)
