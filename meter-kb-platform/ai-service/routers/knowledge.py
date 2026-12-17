"""知识库运维：增量入库 / 入库状态 / 直接检索 / 文档删除。"""

from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query

from meter_kb.config import DOCS_DIR, MILVUS_COLLECTION, RETRIEVE_MODES
from meter_kb.readers.doc import read_document_text
from meter_kb.index import add_new_documents, get_indexed_file_names, make_milvus_client
from meter_kb.retriever import build_retriever, rerank_documents

from app_state import state
from schemas import DocumentDeleteRequest, SearchRequest, VectorDeleteRequest

router = APIRouter()


def _run_ingest() -> None:
    """后台执行增量入库，结果写回全局状态供 /ingest/status 轮询。"""
    try:
        add_new_documents(state.index)
        result = "success"
    except Exception as exc:
        result = f"failed: {exc}"
    with state.ingest_lock:
        state.ingest_status.update(
            running=False,
            last_result=result,
            last_time=datetime.now().isoformat(timespec="seconds"),
        )


@router.post("/ingest")
def ingest(background: BackgroundTasks):
    with state.ingest_lock:
        if state.ingest_status["running"]:
            raise HTTPException(status_code=409, detail="已有入库任务在执行")
        state.ingest_status["running"] = True
    background.add_task(_run_ingest)
    return {"ok": True}


@router.get("/ingest/status")
def ingest_status():
    with state.ingest_lock:
        return dict(state.ingest_status)


@router.post("/search")
def search(req: SearchRequest):
    """不经 agent 的直接检索。

    scope=content：向量+BM25 检索切块，按文件聚合（每个文件取最高分块作代表），
                   fast 不精排 / deep 粗召回+精排。
    scope=title  ：对已入库文件名做子串模糊匹配，返回命中的文件列表。
    返回统一为文件级结果：{fileName, score, snippet, matchType}。
    """
    if req.scope == "title":
        kw = req.query.strip().lower()
        matched = sorted(n for n in get_indexed_file_names() if kw and kw in n.lower())
        return [
            {"fileName": n, "score": 1.0, "snippet": "", "matchType": "title"}
            for n in matched
        ]

    cfg = RETRIEVE_MODES[req.mode]
    retriever = build_retriever(state.index, req.mode)
    nodes = retriever.retrieve(req.query)
    if cfg.use_rerank and nodes:
        nodes = rerank_documents(req.query, nodes, cfg.rerank_top_k)

    # 按文件聚合：同一文件可能命中多块，只保留相关性最高的一块作为代表
    best: dict[str, tuple[float, str]] = {}
    for n in nodes:
        fn = n.node.metadata.get("file_name", "未知")
        sc = float(n.score or 0.0)
        if fn not in best or sc > best[fn][0]:
            best[fn] = (sc, n.node.text)
    ordered = sorted(best.items(), key=lambda x: x[1][0], reverse=True)
    return [
        {"fileName": fn, "score": sc, "snippet": text, "matchType": "content"}
        for fn, (sc, text) in ordered
    ]


@router.get("/document/content")
def document_content(file_name: str = Query(min_length=1, max_length=255)):
    """读取已入库文件的全文纯文本，供前端预览。"""
    try:
        result = read_document_text(file_name)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="文件不存在或尚未入库")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:  # noqa: BLE001 解析库异常五花八门，统一 500 带信息
        raise HTTPException(status_code=500, detail=f"文件解析失败：{exc}")
    return {"fileName": file_name, **result}


@router.post("/documents/delete")
def delete_document(req: DocumentDeleteRequest):
    """删除已入库文档：Milvus 按 file_name 删向量 + 删 data/docs 物理文件。"""
    name = req.file_name
    client = make_milvus_client()
    try:
        if client.has_collection(MILVUS_COLLECTION):
            safe = name.replace('"', '\\"')
            client.delete(
                collection_name=MILVUS_COLLECTION, filter=f'file_name == "{safe}"'
            )
    finally:
        client.close()
    # 物理文件存在才删（可能已被人工移走）
    removed = False
    for p in Path(DOCS_DIR).rglob(name):
        p.unlink()
        removed = True
    return {"ok": True, "file_removed": removed}


@router.get("/documents")
def list_documents():
    """列出向量库中的文件及各自向量块数（按 file_name 聚合），供管理端展示。"""
    client = make_milvus_client()
    try:
        if not client.has_collection(MILVUS_COLLECTION):
            return []
        # 匹配全部非空 file_name（Milvus 删除/查询表达式不允许空串）
        rows = client.query(
            collection_name=MILVUS_COLLECTION,
            filter='file_name != ""',
            output_fields=["file_name"],
            limit=16384,
        )
    finally:
        client.close()

    counts: dict[str, int] = {}
    for row in rows:
        name = row.get("file_name")
        if name:
            counts[name] = counts.get(name, 0) + 1
    total_chunks = sum(counts.values())
    return {
        "files": [
            {"fileName": name, "chunks": chunks}
            for name, chunks in sorted(counts.items(), key=lambda kv: kv[0])
        ],
        "fileCount": len(counts),
        "chunkCount": total_chunks,
    }


@router.post("/vectors/delete")
def delete_vectors(req: VectorDeleteRequest):
    """只删某个文件的向量，保留 data/docs 下的物理文件（便于重新入库）。"""
    client = make_milvus_client()
    try:
        if client.has_collection(MILVUS_COLLECTION):
            safe = req.file_name.replace('"', '\\"')
            client.delete(
                collection_name=MILVUS_COLLECTION, filter=f'file_name == "{safe}"'
            )
    finally:
        client.close()
    return {"ok": True}


@router.post("/documents/clear")
def clear_documents():
    """一键清空全部向量（保留物理文档），文件需重新增量入库才会再次可被检索。"""
    client = make_milvus_client()
    try:
        before = 0
        if client.has_collection(MILVUS_COLLECTION):
            client.delete(collection_name=MILVUS_COLLECTION, filter='file_name != ""')
            stats = client.get_collection_stats(MILVUS_COLLECTION)
            before = stats.get("row_count", 0)
    finally:
        client.close()
    return {"ok": True, "remaining": before}
