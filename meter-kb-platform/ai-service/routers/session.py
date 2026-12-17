"""会话记忆管理：删除会话即删记忆（工作记忆 + 归档），历史消息从归档读取。"""

from fastapi import APIRouter, HTTPException

from app_state import state

router = APIRouter()


def _check_thread_id(thread_id: str) -> None:
    """thread_id 会拼进文件路径，拒绝路径分隔符防目录穿越。"""
    if "/" in thread_id or "\\" in thread_id or ".." in thread_id:
        raise HTTPException(status_code=400, detail="非法 thread_id")


@router.delete("/sessions/{thread_id}")
def delete_session(thread_id: str):
    _check_thread_id(thread_id)
    try:
        state.checkpointer.delete_thread(thread_id)  # 清工作记忆
    except Exception:
        pass  # 线程不存在视为已删除
    state.memory.clear_archive(thread_id)  # 清归档原文
    state.drop_thread_lock(thread_id)
    return {"ok": True}


@router.get("/sessions/{thread_id}/messages")
def list_messages(thread_id: str):
    _check_thread_id(thread_id)
    # 归档层对上层透明：SQLite 读 jsonl、SQL Server 读 chat_archive 表，接口一致
    return state.memory.list_archive(thread_id)
