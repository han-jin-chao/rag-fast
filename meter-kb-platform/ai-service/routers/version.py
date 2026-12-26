"""版本管理路由：查询 / 重建 / 激活 / 回滚 / 清理向量索引版本。

版本能力的具体实现在 meter_kb.versioning（状态与切换）与
meter_kb.index.rebuild_with_version（按版本重建索引）。本路由只做 HTTP 编排：
- 重建是耗时操作，用后台线程执行，立即返回 started，进度由 /rebuild/status 轮询；
- versioning 模块尚未就绪时，延迟导入保证本服务仍可启动（读接口返回 enabled=false）。
"""

import threading
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from meter_kb import index as index_module

from security import require_internal

router = APIRouter(prefix="/version", tags=["版本管理"])

# 重建任务状态（内存态，进程重启后失效）：单任务串行，避免并发重建互相踩踏
_rebuild_lock = threading.Lock()
_rebuild_task: dict = {
    "status": "idle",  # idle / running / done / error
    "running": False,
    "version": None,
    "error": None,
    "started_at": None,
    "finished_at": None,
}


def _versioning():
    """延迟导入版本模块：模块未就绪时本路由仍可加载，不影响服务启动。"""
    from meter_kb import versioning

    return versioning


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


# building 状态超过该秒数仍无数据，视为重建中断遗留的脏状态
_BUILDING_STALE_SECONDS = 10 * 60


def _safe_version_chunks(version: str) -> int:
    """查询该版本在向量库中的真实 chunk 数；查询失败返回 -1（未知，不做校正）。"""
    if not version:
        return 0
    try:
        from meter_kb.index import _count_version_chunks

        return int(_count_version_chunks(version))
    except Exception:  # noqa: BLE001 向量库不可用时不做状态校正，避免误判
        return -1


def _stale_building(entry: dict, now: datetime) -> bool:
    """判断 building 是否已超过 10 分钟；created_at 缺失或无法解析时按超时处理。"""
    created = entry.get("created_at")
    if not created:
        return True
    try:
        t = datetime.fromisoformat(str(created))
    except ValueError:
        return True
    if t.tzinfo is not None:
        t = t.replace(tzinfo=None)
    return (now - t).total_seconds() > _BUILDING_STALE_SECONDS


def _correct_state(versioning, state: dict) -> tuple[dict, str | None]:
    """校正重建中断遗留的 building 脏状态（不重建、不删数据，仅订正状态）。

    - building 且向量库中确有该版本数据（>0）：说明构建已完成但切换未落盘，
      补成可用状态（无 active 版本时置为 active，否则置为 retired）；
    - building 且无数据且超过 10 分钟：标记为 failed，并在 hint 中提示可清理后重建。
    """
    building = [
        v for v in (state.get("versions") or [])
        if v.get("status") == versioning.STATUS_BUILDING
    ]
    if not building:
        return state, None

    changed = False
    hint = None
    now = datetime.now()
    for entry in building:
        version = entry.get("version")
        actual = _safe_version_chunks(version)
        if actual > 0:
            # 索引里确有数据：视为构建完成，补上可用状态
            if not state.get("active_version"):
                entry["status"] = versioning.STATUS_ACTIVE
                entry["activated_at"] = entry.get("activated_at") or _now()
                state["active_version"] = version
            else:
                entry["status"] = versioning.STATUS_RETIRED
            entry["chunk_count"] = actual
            changed = True
        elif actual == 0 and _stale_building(entry, now):
            entry["status"] = "failed"
            hint = "存在构建中断的历史版本（status=failed），可手动「清理」后重新「重建」"
            changed = True

    if changed:
        try:
            versioning.save_state(state)
        except Exception as exc:  # noqa: BLE001 写回失败仅内存生效，不影响本次响应
            print(f"[版本] 状态校正写回失败（{exc}），本次仅内存生效", flush=True)
    return state, hint


def _state_payload(state: dict, hint: str | None = None) -> dict:
    """把 versioning.load_state() 的原始结构转成前端字段名。"""
    payload = {
        "activeVersion": state.get("active_version"),
        "versions": state.get("versions", []),
        "enabled": True,
    }
    if hint:
        payload["hint"] = hint
    return payload


def _run_rebuild(version: str | None) -> None:
    """后台线程执行按版本重建索引，结果写回内存任务状态。"""
    try:
        built = index_module.rebuild_with_version(version)
        with _rebuild_lock:
            _rebuild_task.update(
                status="done",
                running=False,
                version=built or version,
                error=None,
                finished_at=_now(),
            )
    except Exception as exc:  # noqa: BLE001 后台线程必须吞掉异常，否则线程静默退出
        with _rebuild_lock:
            _rebuild_task.update(
                status="error",
                running=False,
                error=str(exc),
                finished_at=_now(),
            )


class RebuildRequest(BaseModel):
    version: str | None = Field(default=None, description="目标版本；缺省由底层新建版本")


class ActivateRequest(BaseModel):
    version: str = Field(min_length=1, max_length=64)


@router.get("/status")
def version_status() -> dict:
    """当前版本状态：激活版本 + 全部版本列表；版本模块未就绪时 enabled=false。

    读取时做一次「状态校正」：修复重建中断遗留的 building 脏状态（见 _correct_state），
    不触发重建、不删除数据；校正为 failed 时在响应中给出 hint。
    """
    try:
        versioning = _versioning()
        state = versioning.load_state()
    except Exception:  # noqa: BLE001 模块未就绪 / 状态文件缺失都视为未启用
        return {"activeVersion": None, "versions": [], "enabled": False}
    state, hint = _correct_state(versioning, state)
    return _state_payload(state, hint)


@router.post("/rebuild", dependencies=[Depends(require_internal)])
def rebuild(req: RebuildRequest) -> dict:
    """触发按版本重建索引：后台线程执行，立即返回 started。"""
    with _rebuild_lock:
        if _rebuild_task["running"]:
            raise HTTPException(status_code=409, detail="已有重建任务在执行")
        _rebuild_task.update(
            status="running",
            running=True,
            version=req.version,
            error=None,
            started_at=_now(),
            finished_at=None,
        )
    threading.Thread(
        target=_run_rebuild, args=(req.version,), daemon=True, name="version-rebuild"
    ).start()
    return {"started": True, "version": req.version}


@router.get("/rebuild/status")
def rebuild_status() -> dict:
    """查询后台重建任务状态（idle / running / done / error）。"""
    with _rebuild_lock:
        return dict(_rebuild_task)


@router.post("/activate", dependencies=[Depends(require_internal)])
def activate(req: ActivateRequest) -> dict:
    """激活指定版本，返回激活后的完整状态。"""
    try:
        versioning = _versioning()
        versioning.activate(req.version)
        state = versioning.load_state()
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"激活版本失败：{exc}")
    return _state_payload(state)


@router.post("/rollback", dependencies=[Depends(require_internal)])
def rollback() -> dict:
    """回滚到上一个版本，返回回滚到的版本（无历史版本时为 null）。"""
    try:
        version = _versioning().rollback()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"回滚失败：{exc}")
    return {"version": version}


@router.delete("/{version}", dependencies=[Depends(require_internal)])
def cleanup(version: str) -> dict:
    """清理指定版本的向量数据，返回删除数量。"""
    try:
        deleted = _versioning().cleanup(version)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"清理版本失败：{exc}")
    return {"version": version, "deleted": deleted}