"""向量索引：Milvus 集合创建 / 加载、文档入库、增量入库（参考 meter_kb.index）。

骨架保留核心链路：
  · make_milvus_client       建 Milvus 连接
  · create_or_load_index     集合存在则加载，否则建集合并入库 DOCS_DIR 全部文档
  · add_new_documents        增量入库（跳过已存在文件）

相比项目A 精简：去掉子母索引、标注文档、评测专用接口等。
"""

from __future__ import annotations

from pathlib import Path

from llama_index.core import (
    SimpleDirectoryReader,
    StorageContext,
    VectorStoreIndex,
)
from llama_index.core.node_parser import SentenceSplitter
from llama_index.vector_stores.milvus import MilvusVectorStore

from .config import (
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    DOCS_DIR,
    EMBEDDING_DIM,
    INDEXED_FILES_QUERY_LIMIT,
    MILVUS_COLLECTION,
    MILVUS_TOKEN,
    MILVUS_URI,
)


def make_milvus_client():
    """创建 Milvus 连接（pymilvus）。"""
    from pymilvus import MilvusClient

    return MilvusClient(uri=MILVUS_URI, token=MILVUS_TOKEN)


def _build_vector_store() -> MilvusVectorStore:
    """构建项目B 专属 Milvus 向量库（独立 collection）。"""
    return MilvusVectorStore(
        uri=MILVUS_URI,
        token=MILVUS_TOKEN,
        collection_name=MILVUS_COLLECTION,
        dim=EMBEDDING_DIM,
        overwrite=False,
    )


def _list_indexed_files(index: VectorStoreIndex) -> set[str]:
    """从 Milvus 捞回已入库文件名（Milvus 不支持 GROUP BY，全量捞回 Python 去重）。"""
    files: set[str] = set()
    try:
        client = make_milvus_client()
        res = client.query(
            collection_name=MILVUS_COLLECTION,
            filter="",
            output_fields=["file_name"],
            limit=INDEXED_FILES_QUERY_LIMIT,
        )
        for row in res:
            name = (row or {}).get("file_name")
            if name:
                files.add(name)
    except Exception as exc:  # noqa: BLE001 查询失败按空集合处理，退化为全量入库
        print(f"  [索引] 读取已入库文件失败（{exc}），本次按全量处理", flush=True)
    return files


def _read_docs(docs_dir: Path) -> list:
    """用 SimpleDirectoryReader 读取目录下的受支持文档。"""
    if not docs_dir.exists():
        return []
    return SimpleDirectoryReader(
        input_dir=str(docs_dir),
        recursive=True,
        required_exts=None,
    ).load_data()


def create_or_load_index(rebuild: bool = False) -> VectorStoreIndex:
    """加载或创建项目B 的向量索引。

    rebuild=True 时删除旧 collection 并全量重建；否则有数据则直接加载。
    """
    vector_store = _build_vector_store()
    client = make_milvus_client()

    exists = client.has_collection(MILVUS_COLLECTION)
    if rebuild and exists:
        client.drop_collection(MILVUS_COLLECTION)
        exists = False

    if exists:
        # 已建集合：从存量向量直接构建索引（不重复入库）
        return VectorStoreIndex.from_vector_store(vector_store)

    # 首次建库：读取 DOCS_DIR 文档 → 按配置分块 → 向量化写入
    docs_dir = Path(DOCS_DIR)
    documents = _read_docs(docs_dir)
    splitter = SentenceSplitter(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)
    storage_ctx = StorageContext.from_defaults(vector_store=vector_store)
    index = VectorStoreIndex.from_documents(
        documents,
        storage_context=storage_ctx,
        transformations=[splitter],
    )
    print(
        f"  [索引] 已建集合 {MILVUS_COLLECTION}，入库 {len(documents)} 个文档块",
        flush=True,
    )
    return index


def add_new_documents(index: VectorStoreIndex) -> dict:
    """增量入库：只入库尚未入库的文件，返回统计。"""
    docs_dir = Path(DOCS_DIR)
    documents = _read_docs(docs_dir)
    indexed = _list_indexed_files(index)
    new_docs = [d for d in documents if (d.metadata or {}).get("file_name") not in indexed]
    for doc in new_docs:
        index.insert(doc)
    return {"total": len(documents), "new": len(new_docs), "skipped": len(documents) - len(new_docs)}


__all__ = [
    "make_milvus_client",
    "create_or_load_index",
    "add_new_documents",
]
