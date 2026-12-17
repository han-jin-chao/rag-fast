"""配额：查询 / 分配 / 校验 / 扣减 / 周期重置。

配额与用量同库存放，保证「校验—扣减」一致；
period=day/month/total，跨周期自动清零。
"""

from ..config import TOKEN_METER
from .store import TokenStore


def get_or_create(store: TokenStore, user_id: str, username: str = "") -> dict:
    row = store.get_quota(user_id)
    if row is None:
        row = store.upsert_quota(
            user_id,
            int(TOKEN_METER["quota_default"]),
            username=username,
            period=TOKEN_METER["quota_period"],
        )
    return row


def precheck(store: TokenStore, user_id: str, username: str = "",
             estimated: int = 0) -> dict:
    """请求前预估校验：已用 + 本次预估 是否超配额。"""
    row = get_or_create(store, user_id, username)
    key = store.period_key(row["period"])
    used = 0 if row["period_key"] != key else int(row["used"])
    limit = int(row["quota"])
    enable = bool(TOKEN_METER.get("quota_enabled")) and int(row["status"]) == 1
    remaining = max(limit - used, 0)
    return {
        "allowed": (not enable) or (used + estimated) <= limit,
        "userId": user_id,
        "quota": limit,
        "used": used,
        "estimated": int(estimated),
        "remaining": remaining,
        "period": row["period"],
        "periodKey": key,
        "enabled": enable,
    }


def consume(store: TokenStore, user_id: str, tokens: int, username: str = "") -> dict:
    """请求后按实际 token 扣减。"""
    row = get_or_create(store, user_id, username)
    return store.consume(
        user_id,
        int(tokens),
        row["period"],
        int(row["quota"]),
        username=username,
        enable=bool(TOKEN_METER.get("quota_enabled")),
    )


def set_quota(store: TokenStore, user_id: str, quota: int, username: str = "",
              period: str | None = None, status: int = 1) -> dict:
    return store.upsert_quota(
        user_id, int(quota), username=username,
        period=period or TOKEN_METER["quota_period"], status=int(status),
    )


def list_quotas(store: TokenStore) -> list[dict]:
    rows = store.list_quotas()
    for r in rows:
        key = store.period_key(r["period"])
        r["effectiveUsed"] = 0 if r["period_key"] != key else int(r["used"])
        r["remaining"] = max(int(r["quota"]) - r["effectiveUsed"], 0)
    return rows


def reset_used(store: TokenStore, user_id: str) -> None:
    store.reset_used(user_id)
