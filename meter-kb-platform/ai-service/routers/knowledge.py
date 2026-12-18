"""知识库运维：增量入库 / 入库状态 / 直接检索 / 文档删除。"""

import json
import threading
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

# 全链路进度文件：解析 / 索引 / 完成各阶段实时落盘，运维监控页读取（跨进程共享）
_PROGRESS_PATH = (
    Path(__file__).resolve().parent.parent.parent.parent / "data" / "ingest_progress.json"
)
_progress_lock = threading.Lock()


def _write_progress(**fields) -> None:
    with _progress_lock:
        payload = {
            "updatedAt": datetime.now().isoformat(timespec="seconds"),
            "running": False,
            "stage": "idle",
            "stageText": "空闲",
            "parsed": 0,
            "total": 0,
            "files": [],
            "message": "",
        }
        if _PROGRESS_PATH.exists():
            try:
                payload.update(json.loads(_PROGRESS_PATH.read_text(encoding="utf-8")))
            except Exception:  # noqa: BLE001
                pass
        payload.update(fields)
        _PROGRESS_PATH.parent.mkdir(parents=True, exist_ok=True)
        _PROGRESS_PATH.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )


def _run_ingest() -> None:
    """后台执行增量入库，结果与分阶段进度写入全局状态 / 进度文件供前端轮询。"""
    _write_progress(running=True, stage="parse", stageText="扫描并解析文档", message="开始解析")
    parsed_files: list[str] = []
    try:
        docs_root = Path(DOCS_DIR)
        total = sum(1 for p in docs_root.rglob("*") if p.is_file()) if docs_root.exists() else 0
        _write_progress(total=total, parsed=0, stage="parse", stageText="解析文档内容")
        # 解析阶段的可见反馈：先扫出待处理文件清单（add_new_documents 内部完成真正的解析+切块）
        parsed_files = sorted(p.name for p in docs_root.rglob("*") if p.is_file()) if docs_root.exists() else []
        _write_progress(parsed=len(parsed_files), files=parsed_files[:200], stage="index",
                        stageText="构建向量索引")
        add_new_documents(state.index)
        result = "success"
        _write_progress(running=False, stage="done", stageText="入库完成", parsed=len(parsed_files),
                        files=parsed_files[:200], message="增量入库成功")
    except Exception as exc:
        result = f"failed: {exc}"
        _write_progress(running=False, stage="error", stageText="入库失败", message=str(exc))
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


@router.get("/ingest/progress")
def ingest_progress():
    """全链路入库进度：解析 → 索引 → 完成/异常，含文件清单与阶段文案。"""
    try:
        if _PROGRESS_PATH.exists():
            return json.loads(_PROGRESS_PATH.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        pass
    with state.ingest_lock:
        status = dict(state.ingest_status)
    return {
        "running": status.get("running", False),
        "stage": "idle",
        "stageText": "空闲",
        "parsed": 0,
        "total": 0,
        "files": [],
        "message": "",
        "updatedAt": None,
    }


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
    best: dict[str, tuple[float, str, dict]] = {}
    for n in nodes:
        meta = n.node.metadata
        fn = meta.get("file_name", "未知")
        sc = float(n.score or 0.0)
        if fn not in best or sc > best[fn][0]:
            extra = {}
            if meta.get("parent_id"):
                extra = {
                    "parentId": meta["parent_id"],
                    "parentText": meta.get("parent_text", ""),
                }
            best[fn] = (sc, n.node.text, extra)
    ordered = sorted(best.items(), key=lambda x: x[1][0], reverse=True)
    return [
        {"fileName": fn, "score": sc, "snippet": text, "matchType": "content", **extra}
        for fn, (sc, text, extra) in ordered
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
            output_fields=["file_name", "parent_id"],
            limit=16384,
        )
    finally:
        client.close()

    counts: dict[str, int] = {}
    parents: dict[str, set] = {}
    for row in rows:
        name = row.get("file_name")
        if name:
            counts[name] = counts.get(name, 0) + 1
            pid = row.get("parent_id")
            if pid:
                parents.setdefault(name, set()).add(pid)
    total_chunks = sum(counts.values())
    total_parents = sum(len(v) for v in parents.values())
    return {
        "files": [
            {
                "fileName": name,
                "chunks": chunks,
                "parentCount": len(parents.get(name, ())),
            }
            for name, chunks in sorted(counts.items(), key=lambda kv: kv[0])
        ],
        "fileCount": len(counts),
        "chunkCount": total_chunks,
        "parentCount": total_parents,
    }


@router.get("/documents/{file_name}/chunks")
def document_chunks(file_name: str):
    """子母索引结构：返回该文件的母块列表及每个母块下的子块。

    供前端可视化「母块 → 子块」层级与检索命中位置。
    """
    client = make_milvus_client()
    try:
        if not client.has_collection(MILVUS_COLLECTION):
            return {"fileName": file_name, "parents": [], "childCount": 0}
        safe = file_name.replace('"', '\\"')
        rows = client.query(
            collection_name=MILVUS_COLLECTION,
            filter=f'file_name == "{safe}"',
            output_fields=["id", "text", "parent_id", "parent_text", "parent_index"],
            limit=16384,
        )
    finally:
        client.close()

    parents: dict[str, dict] = {}
    for row in rows:
        pid = row.get("parent_id")
        if not pid:
            continue
        if pid not in parents:
            parents[pid] = {
                "parentId": pid,
                "text": row.get("parent_text", ""),
                "children": [],
            }
        parents[pid]["children"].append(
            {
                "id": row.get("id"),
                "text": row.get("text", ""),
                "index": row.get("parent_index", 0),
            }
        )
    for p in parents.values():
        p["children"].sort(key=lambda c: c.get("index") or 0)
    return {
        "fileName": file_name,
        "parents": list(parents.values()),
        "childCount": len(rows),
    }


@router.post("/documents/rebuild")
def rebuild_documents(background: BackgroundTasks):
    """重建索引：清空全部向量后重新入库，使子母切块/母块关系立即生效。"""
    client = make_milvus_client()
    try:
        if client.has_collection(MILVUS_COLLECTION):
            client.delete(collection_name=MILVUS_COLLECTION, filter='file_name != ""')
    finally:
        client.close()
    with state.ingest_lock:
        if state.ingest_status["running"]:
            raise HTTPException(status_code=409, detail="已有入库任务在执行")
        state.ingest_status["running"] = True
    background.add_task(_run_ingest)
    return {"ok": True}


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
