"""知识库运维：增量入库 / 入库状态 / 直接检索 / 文档删除。"""

import json
import logging
import threading
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, Response

from meter_kb.config import DOCS_DIR, INGEST_REVIEW, MILVUS_COLLECTION, RETRIEVE_MODES
from meter_kb.readers.doc import read_document_text
from meter_kb.index import (
    add_new_documents,
    get_indexed_file_names,
    make_milvus_client,
    resolve_doc_file,
)
from meter_kb.retriever import build_retriever, rerank_documents

from app_state import state
from identity import current_principal
from schemas import DocumentDeleteRequest, SearchRequest, VectorDeleteRequest

router = APIRouter()

logger = logging.getLogger(__name__)

# 单页捞取上限：Milvus 不支持 GROUP BY，循环分页查全量后在 Python 端聚合
_PAGE_SIZE = 16384

# 全链路进度文件：解析 / 索引 / 完成各阶段实时落盘，运维监控页读取（跨进程共享）
_PROGRESS_PATH = (
    Path(__file__).resolve().parent.parent.parent.parent / "data" / "ingest_progress.json"
)
_progress_lock = threading.Lock()

# 幂等键 → 首次处理结果（内存记录，进程重启后失效；上限防止无限增长）
_idempotency_store: dict[str, dict] = {}
_idempotency_lock = threading.Lock()
_IDEMPOTENCY_MAX = 1024


def _remember_idempotent(key: str, result: dict) -> None:
    with _idempotency_lock:
        if len(_idempotency_store) >= _IDEMPOTENCY_MAX:
            _idempotency_store.clear()
        _idempotency_store[key] = result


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


def _require_admin(p) -> None:
    if (getattr(p, "role", "") or "").upper() != "ADMIN":
        raise HTTPException(403, "仅管理员可执行该操作")


def _iter_all_rows(client, filter: str = "", output_fields=None):
    """循环分页查全量（offset+limit），避免单页 limit 截断。"""
    offset = 0
    while True:
        rows = client.query(
            collection_name=MILVUS_COLLECTION,
            filter=filter,
            output_fields=output_fields,
            limit=_PAGE_SIZE,
            offset=offset,
        )
        if not rows:
            break
        yield from rows
        if len(rows) < _PAGE_SIZE:
            break
        offset += _PAGE_SIZE


def _soft_delete(client, key: str) -> int:
    """把匹配 file_name 或 rel_path 的向量标记为已删除（软删，不动物理向量）。

    Milvus 不支持局部更新，只能取整行（含向量）后 upsert 回写；
    sparse_embedding 是函数输出字段，upsert 时由 Milvus 依据 text 自动重算。
    """
    safe = key.replace('"', '\\"')
    rows = list(
        _iter_all_rows(
            client,
            filter=f'file_name == "{safe}" or rel_path == "{safe}"',
            output_fields=["*"],
        )
    )
    if not rows:
        return 0
    now = datetime.now().isoformat(timespec="seconds")
    payload = []
    for r in rows:
        r.pop("sparse_embedding", None)
        r["deleted"] = True
        r["deleted_at"] = now
        payload.append(r)
    for i in range(0, len(payload), 64):
        client.upsert(collection_name=MILVUS_COLLECTION, data=payload[i : i + 64])
    client.flush(MILVUS_COLLECTION)
    return len(payload)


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
        ingest_result = add_new_documents(state.index) or {}
        result = "success"
        # 质检结果透出到进度 message，运维页可见「质检拦截 N 个」
        review = ingest_result.get("review") or {}
        indexed = ingest_result.get("indexed", 0)
        blocked = 0
        if INGEST_REVIEW.get("reject_block", True):
            blocked += len(review.get("reject", []))
        if INGEST_REVIEW.get("warn_block", False):
            blocked += len(review.get("warn", []))
        message = f"增量入库成功：写入 {indexed} 个文件"
        if blocked:
            message += f"；质检拦截 {blocked} 个"
        elif review.get("warn"):
            message += f"；质检告警 {len(review.get('warn'))} 个（未拦截）"
        failed = ingest_result.get("failed") or []
        if failed:
            message += f"；{len(failed)} 个文件解析失败已跳过：{'、'.join(failed[:5])}"
        _write_progress(running=False, stage="done", stageText="入库完成", parsed=len(parsed_files),
                        files=parsed_files[:200], message=message)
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
def ingest(
    background: BackgroundTasks,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    """触发增量入库；带 Idempotency-Key 时重复请求直接返回上次结果（不重复起任务）。"""
    key = (idempotency_key or "").strip()
    if key:
        with _idempotency_lock:
            cached = _idempotency_store.get(key)
        if cached is not None:
            return cached
    with state.ingest_lock:
        if state.ingest_status["running"]:
            raise HTTPException(status_code=409, detail="已有入库任务在执行")
        state.ingest_status["running"] = True
    background.add_task(_run_ingest)
    result = {"ok": True}
    if key:
        _remember_idempotent(key, result)
    return result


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
def search(req: SearchRequest, response: Response):
    """不经 agent 的直接检索。

    scope=content：向量+BM25 检索切块，按文件聚合（每个文件取最高分块作代表），
                   fast 不精排 / deep 粗召回+精排。
    scope=title  ：对已入库文件名做子串模糊匹配，返回命中的文件列表。
    返回统一为文件级结果：{fileName, score, snippet, matchType}。

    上游 embedding / rerank 服务异常（如额度 402）时降级：返回空数组（保持 list 契约，
    前端仍按数组解析），并通过响应头 X-Degraded=1 区分「检索失败」与「真的无结果」。
    """
    if req.scope == "title":
        kw = req.query.strip().lower()
        matched = sorted(n for n in get_indexed_file_names() if kw and kw in n.lower())
        return [
            {"fileName": n, "score": 1.0, "snippet": "", "matchType": "title"}
            for n in matched
        ]

    try:
        cfg = RETRIEVE_MODES[req.mode]
        retriever = build_retriever(state.index, req.mode)
        nodes = retriever.retrieve(req.query)
        if cfg.use_rerank and nodes:
            nodes = rerank_documents(req.query, nodes, cfg.rerank_top_k)
        # 与送入模型的上下文口径一致：候选池只用于排序，展示用前 context_k 条
        nodes = nodes[: cfg.context_k]
    except Exception as exc:  # noqa: BLE001 上游异常降级，避免抛成纯文本 500
        logger.warning(
            "知识库检索失败（降级返回空结果）：%s: %s", type(exc).__name__, exc
        )
        response.headers["X-Degraded"] = "1"
        response.headers["X-Degraded-Reason"] = "检索服务暂时不可用，请稍后重试"
        return []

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
    """读取已入库文件的全文纯文本，供前端预览。

    file_name 兼容完整相对路径（`分类/xxx.md`）、basename（`xxx.md`）与
    Windows 反斜杠路径，统一由 resolve_doc_file 解析（跨目录重名返回 400）。
    """
    try:
        resolved_name, _ = resolve_doc_file(file_name)
        result = read_document_text(resolved_name)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="文件不存在或尚未入库")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:  # noqa: BLE001 解析库异常五花八门，统一 500 带信息
        raise HTTPException(status_code=500, detail=f"文件解析失败：{exc}")
    return {"fileName": file_name, **result}


@router.post("/documents/delete")
def delete_document(req: DocumentDeleteRequest):
    """软删已入库文档：metadata 标记 deleted=true + deleted_at，不物理删向量。

    向量保留在库中（可恢复），默认从 /documents 列表与检索中过滤掉；
    需要彻底删除请走 POST /documents/purge（仅管理员）。
    """
    client = make_milvus_client()
    try:
        if not client.has_collection(MILVUS_COLLECTION):
            return {"ok": True, "deleted": 0, "soft_deleted": True}
        deleted = _soft_delete(client, req.file_name)
    finally:
        client.close()
    return {"ok": True, "deleted": deleted, "soft_deleted": True}


@router.get("/documents")
def list_documents(include_deleted: bool = Query(default=False)):
    """列出向量库中的文件及各自向量块数（按 rel_path 聚合，兼容旧数据回退 file_name）。

    include_deleted=false（默认）过滤软删文件；true 时连已删文件一起返回。
    """
    client = make_milvus_client()
    rows: list[dict] = []
    try:
        if client.has_collection(MILVUS_COLLECTION):
            rows = list(
                _iter_all_rows(
                    client,
                    filter="",
                    output_fields=["file_name", "rel_path", "parent_id", "deleted"],
                )
            )
    finally:
        client.close()

    counts: dict[str, int] = {}
    parents: dict[str, set] = {}
    for row in rows:
        if not include_deleted and row.get("deleted"):
            continue
        name = row.get("rel_path") or row.get("file_name")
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


@router.post("/documents/purge")
def purge_documents(req: DocumentDeleteRequest, p=Depends(current_principal)):
    """硬删已入库文档：按 file_name / rel_path 物理删除向量（仅管理员）。"""
    _require_admin(p)
    name = req.file_name
    client = make_milvus_client()
    try:
        if client.has_collection(MILVUS_COLLECTION):
            safe = name.replace('"', '\\"')
            client.delete(
                collection_name=MILVUS_COLLECTION,
                filter=f'file_name == "{safe}" or rel_path == "{safe}"',
            )
    finally:
        client.close()
    return {"ok": True}


@router.get("/documents/{file_name:path}/chunks")
def document_chunks(file_name: str):
    """子母索引结构：返回该文件的母块列表及每个母块下的子块。

    供前端可视化「母块 → 子块」层级与检索命中位置。
    `{file_name:path}` 允许路径参数含 `/`（分类目录前缀）；file_name 兼容
    完整相对路径 / basename / Windows 反斜杠路径，由 resolve_doc_file 统一解析。
    """
    try:
        resolved_name, resolved_rel = resolve_doc_file(file_name)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="文件不存在或尚未入库")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    client = make_milvus_client()
    try:
        if not client.has_collection(MILVUS_COLLECTION):
            return {"fileName": file_name, "parents": [], "childCount": 0}
        # 精确命中 rel_path 时按 rel_path 过滤（跨目录重名不串档），否则按 file_name
        field, value = ("rel_path", resolved_rel) if resolved_rel else ("file_name", resolved_name)
        safe = value.replace('"', '\\"')
        rows = client.query(
            collection_name=MILVUS_COLLECTION,
            filter=f'{field} == "{safe}"',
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
                collection_name=MILVUS_COLLECTION,
                filter=f'file_name == "{safe}" or rel_path == "{safe}"',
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
