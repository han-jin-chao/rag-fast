"""运行时配置中心路由：管理员在页面上调整所有可配置参数，无需改代码或重启。

覆盖写入 data/runtime_config.json（./data 已挂载），进程内即时热更新；
密钥字段仅管理员可读，普通用户访问一律 403。
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from identity import current_principal
from meter_kb import config as cfg

router = APIRouter(prefix="/config", tags=["配置中心"])


def _require_admin(p) -> None:
    if (getattr(p, "role", "") or "").upper() != "ADMIN":
        raise HTTPException(403, "仅管理员可查看或修改系统配置")


class ConfigUpdateIn(BaseModel):
    chat: dict | None = None
    embedding: dict | None = None
    rerank: dict | None = None
    rag: dict | None = None
    parent_child: dict | None = None
    token: dict | None = None
    ragas: dict | None = None
    agent: dict | None = None
    agent_failure: dict | None = None
    agent_tiering: dict | None = None
    agent_concurrency: dict | None = None
    quota: dict | None = None
    web: dict | None = None
    terminology: dict | None = None
    layout_summary: dict | None = None
    ingest_review: dict | None = None
    memory_enhance: dict | None = None
    intent: dict | None = None
    answer_guard: dict | None = None
    context_compress: dict | None = None
    memory_compact: dict | None = None


@router.get("")
def get_config(p=Depends(current_principal)) -> dict:
    """当前生效配置 + 前端渲染 schema + 覆盖文件路径。"""
    _require_admin(p)
    return cfg.effective_config()


@router.put("")
def update_config(body: ConfigUpdateIn, p=Depends(current_principal)) -> dict:
    """按段部分更新：只提交需要改的段与键，未提交的段保持原值。"""
    _require_admin(p)
    patch = body.model_dump(exclude_unset=True, exclude_none=True)
    if not patch:
        raise HTTPException(400, "没有需要更新的配置项")
    saved = cfg.save_runtime_config(patch)
    return {"saved": sorted(saved.keys()), "changed": cfg.apply_runtime_config(), "config": cfg.effective_config()}


@router.post("/reload")
def reload_config(p=Depends(current_principal)) -> dict:
    """从覆盖文件重新加载（外部手工编辑文件后的同步入口）。"""
    _require_admin(p)
    changed = cfg.apply_runtime_config()
    return {"changed": changed, "config": cfg.effective_config()}


@router.delete("")
def reset_config(p=Depends(current_principal)) -> dict:
    """清空覆盖文件并恢复代码默认值（危险操作，二次确认由前端负责）。"""
    _require_admin(p)
    try:
        path = cfg.Path(cfg.RUNTIME_CONFIG_PATH)
        if path.exists():
            path.unlink()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, f"清除覆盖文件失败：{exc}")
    changed = cfg.apply_runtime_config({})
    return {"reset": True, "config": cfg.effective_config()}
