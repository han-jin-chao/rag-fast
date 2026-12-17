"""Token 计量与配额接口：用量看板 + 管理员配额分配。

身份来自后端透传的请求头（identity.current_principal）：
  · 普通用户：只能查自己的用量与配额；
  · 管理员（ADMIN）：可看全局看板、给任意用户分配/重置配额。

数据源：meter_kb.token_meter（SQLite data/tokens.db）。
"""

from fastapi import APIRouter, Depends, Query

from identity import current_principal
from meter_kb.config import TOKEN_METER
from meter_kb.skills import Principal
from meter_kb.token_meter import (
    get_or_create,
    get_store,
    is_enabled,
    list_quotas,
    precheck,
    reset_used,
    set_quota,
)
from schemas import QuotaAssignRequest

router = APIRouter()


def _admin(p: Principal) -> bool:
    return (p.role or "").upper() == "ADMIN"


def _store_or_404():
    store = get_store()
    if store is None:
        raise RuntimeError("Token 计量未启用")
    return store


@router.get("/token/status")
def token_status(p: Principal = Depends(current_principal)) -> dict:
    """计量与降本开关全貌（所有登录用户可见）。"""
    return {
        "enabled": is_enabled(),
        "quotaEnabled": bool(TOKEN_METER.get("quota_enabled")),
        "quotaPeriod": TOKEN_METER.get("quota_period"),
        "quotaDefault": int(TOKEN_METER.get("quota_default")),
        "trimContext": bool(TOKEN_METER.get("trim_context")),
        "contextTokenBudget": int(TOKEN_METER.get("context_token_budget")),
        "cacheEnabled": bool(TOKEN_METER.get("cache_enabled")),
        "cacheSimilarity": float(TOKEN_METER.get("cache_similarity")),
        "dbPath": TOKEN_METER.get("db_path"),
        "role": (p.role or "").upper(),
    }


@router.get("/token/overview")
def token_overview(
    days: int = Query(default=30, ge=1, le=365),
    p: Principal = Depends(current_principal),
) -> dict:
    """管理员总览：全局用量 + 配额清单 + 计量开关。"""
    if not _admin(p):
        return {"detail": "需要管理员权限"}
    store = _store_or_404()
    return {
        "status": token_status(p),
        "summary": store.summary(days=days),
        "quotas": list_quotas(store),
    }


@router.get("/token/usage/summary")
def usage_summary(
    days: int = Query(default=30, ge=1, le=365),
    user_id: str = Query(default=""),
    p: Principal = Depends(current_principal),
) -> dict:
    """用量汇总：管理员可传 user_id 查任意用户，普通用户强制查自己。"""
    store = _store_or_404()
    if not _admin(p):
        user_id = p.user_id or "anonymous"
    elif not user_id:
        user_id = None
    return store.summary(user_id=user_id, days=days)


@router.get("/token/usage/records")
def usage_records(
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    scene: str = Query(default=""),
    p: Principal = Depends(current_principal),
) -> dict:
    """调用明细流水（最近 N 条）。"""
    store = _store_or_404()
    user_id = None if _admin(p) else (p.user_id or "anonymous")
    return {
        "records": store.records(
            limit=limit, offset=offset, user_id=user_id, scene=scene or None
        )
    }


@router.get("/token/usage/daily")
def usage_daily(
    days: int = Query(default=30, ge=1, le=365),
    p: Principal = Depends(current_principal),
) -> dict:
    """按天用量曲线（画趋势图用）。"""
    store = _store_or_404()
    user_id = None if _admin(p) else (p.user_id or "anonymous")
    return {"series": store.daily_series(days=days, user_id=user_id)}


@router.get("/token/quota")
def my_quota(p: Principal = Depends(current_principal)) -> dict:
    """我的配额与已用量（含周期剩余）。"""
    store = _store_or_404()
    user_id = p.user_id or "anonymous"
    return precheck(store, user_id, p.username, 0)


@router.get("/token/quota/list")
def quota_list(p: Principal = Depends(current_principal)) -> dict:
    """全部用户的配额清单（管理员）。"""
    if not _admin(p):
        return {"detail": "需要管理员权限"}
    store = _store_or_404()
    return {"quotas": list_quotas(store)}


@router.post("/token/quota")
def assign_quota(
    body: QuotaAssignRequest, p: Principal = Depends(current_principal)
) -> dict:
    """管理员分配 / 调整某用户的 Token 配额。"""
    if not _admin(p):
        return {"detail": "需要管理员权限"}
    store = _store_or_404()
    row = set_quota(
        store,
        body.user_id,
        body.quota,
        username=body.username,
        period=body.period,
        status=body.status,
    )
    return {"quota": row, "operator": p.user_id}


@router.post("/token/quota/{user_id}/reset")
def reset_quota(user_id: str, p: Principal = Depends(current_principal)) -> dict:
    """管理员把某用户当前周期的已用量清零（不修改配额上限）。"""
    if not _admin(p):
        return {"detail": "需要管理员权限"}
    store = _store_or_404()
    get_or_create(store, user_id)
    reset_used(store, user_id)
    return {"userId": user_id, "reset": True}
