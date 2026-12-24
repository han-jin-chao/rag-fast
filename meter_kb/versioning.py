"""索引版本状态管理：JSON 落盘 + 原子切换 + 回滚。

状态文件（默认 data/version_state.json）结构::

    {
      "active_version": "v20261224-093000",
      "prev_active": "v20261218-101010",
      "versions": [
        {"version": "v20261218-101010", "status": "retired",
         "chunk_count": 120, "created_at": "...", "activated_at": "..."},
        {"version": "v20261224-093000", "status": "active",
         "chunk_count": 130, "created_at": "...", "activated_at": "..."}
      ]
    }

status ∈ building / active / retired。写入采用「临时文件 + os.replace」原子替换，
避免进程中断导致状态文件损坏。
"""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime
from pathlib import Path

from .config import INDEXED_FILES_QUERY_LIMIT, MILVUS_COLLECTION, VERSION_STATE_PATH

__all__ = [
    "activate",
    "begin_build",
    "cleanup",
    "get_active_version",
    "list_versions",
    "load_state",
    "new_version",
    "rollback",
    "save_state",
]

STATUS_BUILDING = "building"
STATUS_ACTIVE = "active"
STATUS_RETIRED = "retired"

# 读-改-写串行化：避免并发激活 / 回滚互相覆盖（同进程内有效）
_LOCK = threading.Lock()


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _empty_state() -> dict:
    return {"active_version": None, "prev_active": None, "versions": []}


def _state_path() -> Path:
    return Path(VERSION_STATE_PATH)


def _find(state: dict, version: str) -> dict | None:
    return next((v for v in state["versions"] if v.get("version") == version), None)


def load_state() -> dict:
    """读取版本状态；文件缺失 / 损坏都返回空状态（不抛异常，保证服务可启动）。"""
    path = _state_path()
    if not path.exists():
        return _empty_state()
    try:
        with path.open(encoding="utf-8") as f:
            data = json.load(f)
    except Exception as exc:  # noqa: BLE001 损坏状态不能拖垮服务
        print(f"[版本] 状态文件解析失败（{exc}），按空状态处理", flush=True)
        return _empty_state()
    if not isinstance(data, dict):
        return _empty_state()
    data.setdefault("active_version", None)
    data.setdefault("prev_active", None)
    if not isinstance(data.get("versions"), list):
        data["versions"] = []
    return data


def save_state(state: dict) -> None:
    """原子写回状态：先写同目录临时文件，再 os.replace 覆盖（同盘保证原子）。"""
    path = _state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def new_version() -> str:
    """生成版本号：v{YYYYmmdd-HHMMSS}（本地时间）。

    同一秒内重复生成时追加 -1 / -2 后缀，保证版本号唯一（否则会覆盖同一版本）。
    """
    base = "v" + datetime.now().strftime("%Y%m%d-%H%M%S")
    existing = {v.get("version") for v in load_state()["versions"]}
    if base not in existing:
        return base
    i = 1
    while f"{base}-{i}" in existing:
        i += 1
    return f"{base}-{i}"


def begin_build(version: str) -> None:
    """登记一个新版本，状态置为 building（已存在则重置为 building）。"""
    with _LOCK:
        state = load_state()
        entry = _find(state, version)
        if entry is None:
            state["versions"].append(
                {
                    "version": version,
                    "status": STATUS_BUILDING,
                    "chunk_count": 0,
                    "created_at": _now(),
                    "activated_at": None,
                }
            )
        else:
            entry["status"] = STATUS_BUILDING
        save_state(state)


def activate(version: str, chunk_count: int | None = None) -> None:
    """把 version 设为 active，其余 active 改 retired；记录 activated_at。

    同时把切换前的 active 记入 prev_active，供 rollback 使用。
    """
    with _LOCK:
        state = load_state()
        prev = state.get("active_version")
        if prev and prev != version:
            state["prev_active"] = prev
        now = _now()
        entry = _find(state, version)
        if entry is None:
            entry = {
                "version": version,
                "status": STATUS_ACTIVE,
                "chunk_count": 0,
                "created_at": now,
                "activated_at": now,
            }
            state["versions"].append(entry)
        for v in state["versions"]:
            if v is entry:
                v["status"] = STATUS_ACTIVE
                v["activated_at"] = now
                if chunk_count is not None:
                    v["chunk_count"] = int(chunk_count)
            elif v.get("status") == STATUS_ACTIVE:
                v["status"] = STATUS_RETIRED
        state["active_version"] = version
        save_state(state)


def rollback() -> str | None:
    """回到上一个 active 版本（prev_active），返回回滚到的版本；无则 None。

    回滚后 prev_active 指向被回滚掉的版本，因此可再次 rollback 切回（可逆）。
    """
    with _LOCK:
        state = load_state()
        target = state.get("prev_active")
        if not target or _find(state, target) is None:
            return None
        current = state.get("active_version")
        now = _now()
        for v in state["versions"]:
            if v.get("version") == target:
                v["status"] = STATUS_ACTIVE
                v["activated_at"] = now
            elif v.get("status") == STATUS_ACTIVE or v.get("version") == current:
                v["status"] = STATUS_RETIRED
        state["active_version"] = target
        state["prev_active"] = current
        save_state(state)
        return target


def list_versions() -> list:
    """返回全部版本记录（按创建顺序）。"""
    return load_state()["versions"]


def get_active_version() -> str | None:
    """返回当前 active 版本号；无则 None。"""
    return load_state().get("active_version")


def cleanup(version: str) -> int:
    """删除指定版本的 chunk，返回删除条数；集合不存在或无匹配返回 0。"""
    from .index import make_milvus_client  # 延迟导入，避免与 index 循环依赖

    client = make_milvus_client()
    try:
        if not client.has_collection(collection_name=MILVUS_COLLECTION):
            return 0
        expr = f'version == "{version}"'
        total = 0
        offset = 0
        while True:
            rows = client.query(
                collection_name=MILVUS_COLLECTION,
                filter=expr,
                output_fields=["id"],
                limit=INDEXED_FILES_QUERY_LIMIT,
                offset=offset,
            )
            if not rows:
                break
            total += len(rows)
            if len(rows) < INDEXED_FILES_QUERY_LIMIT:
                break
            offset += INDEXED_FILES_QUERY_LIMIT
        if total == 0:
            return 0
        client.delete(collection_name=MILVUS_COLLECTION, filter=expr)
        return total
    finally:
        client.close()