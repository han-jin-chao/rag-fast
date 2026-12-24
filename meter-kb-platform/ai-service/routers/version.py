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


def _state_payload(state: dict) -> dict:
    """把 versioning.load_state() 的原始结构转成前端字段名。"""
    return {
        "activeVersion": state.get("active_version"),
        "versions": state.get("versions", []),
        "enabled": True,
    }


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
    """当前版本状态：激活版本 + 全部版本列表；版本模块未就绪时 enabled=false。"""
    try:
        state = _versioning().load_state()
    except Exception:  # noqa: BLE001 模块未就绪 / 状态文件缺失都视为未启用
        return {"activeVersion": None, "versions": [], "enabled": False}
    return _state_payload(state)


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