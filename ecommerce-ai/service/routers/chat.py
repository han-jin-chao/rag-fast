"""问答路由：单 Agent / 多 Agent 流式输出（SSE）。"""

from __future__ import annotations

import asyncio
import json
import time

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from ecom_kb import usage
from ecom_kb.observability import observe_ttft

from ..app_state import state
from ..schemas import ChatRequest

router = APIRouter(prefix="/api/chat", tags=["chat"])


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/stream")
async def stream_chat(req: ChatRequest, stream: bool = False):
    """流式问答：单 Agent 走工具轨迹 + 回答；多 Agent 走协作事件 + 最终答案。

    stream=true 时多 Agent 事件「边产生边推送」（asyncio.Queue + 后台任务）；
    默认 false 走原有「先跑完再回放」缓冲模式，兼容现有前端。
    """
    if req.multi:
        gen = _multi_stream_live(req) if stream else _multi_stream(req)
        return StreamingResponse(gen, media_type="text/event-stream")
    return StreamingResponse(_single_stream(req), media_type="text/event-stream")


async def _single_stream(req: ChatRequest):
    import queue
    import threading

    agent = state.agent
    config = {"configurable": {"thread_id": req.thread_id}}
    q: queue.Queue = queue.Queue()
    sentinel = object()
    ttft_start = time.perf_counter()
    ttft_recorded = False
    usage_start = time.time()

    def _produce() -> None:
        try:
            for chunk in agent.stream(
                {"messages": [("user", req.question)]}, config=config, stream_mode="messages"
            ):
                q.put(chunk)
        except Exception as exc:  # noqa: BLE001
            q.put(exc)
        finally:
            q.put(sentinel)

    threading.Thread(target=_produce, daemon=True).start()
    # 意图识别：规则优先、无外部依赖，失败静默降级（不影响回答）
    try:
        from ecom_kb.rag_guard.intent import classify_intent

        intent = classify_intent(req.question)
        yield _sse("intent", intent)
    except Exception:  # noqa: BLE001
        pass
    answer = ""
    while True:
        chunk = await asyncio.to_thread(q.get)
        if chunk is sentinel:
            break
        if isinstance(chunk, Exception):
            yield _sse("error", {"message": str(chunk)})
            break
        msg = chunk[0] if isinstance(chunk, (list, tuple)) else chunk
        name = getattr(msg, "name", None)
        content = getattr(msg, "content", "")
        if name:
            yield _sse("tool", {"name": name, "content": str(content)[:500]})
        elif content:
            if not ttft_recorded:
                try:
                    observe_ttft(time.perf_counter() - ttft_start)
                except Exception:  # noqa: BLE001 观测失败不影响流式输出
                    pass
                ttft_recorded = True
            answer += str(content)
            yield _sse("token", {"content": str(content)})
    yield _sse("done", {"answer": answer, "usage": usage.since(usage_start)})


async def _multi_stream(req: ChatRequest):
    from ecom_kb.multiagent.core import new_run_state, set_event_sink

    usage_start = time.time()
    events: list = []
    set_event_sink(events)
    try:
        result = await asyncio.to_thread(
            state.graph.invoke, new_run_state(req.question, req.mode, req.thread_id, state.index)
        )
    finally:
        set_event_sink(None)
    for e in events:
        yield _sse("event", e)
    yield _sse("done", {"answer": result.get("answer") or "", "usage": usage.since(usage_start)})


async def _multi_stream_live(req: ChatRequest):
    """真流式：多 Agent 事件边产生边 yield（asyncio.Queue + 后台任务）。

    core 的 _emit 是同步调用且运行在线程里，这里用一个带 append 的队列 sink
    把事件线程安全地投递回事件循环，消费端逐条 yield，实现「边跑边推」。
    """
    from ecom_kb.multiagent.core import new_run_state, set_event_sink

    loop = asyncio.get_running_loop()
    q: asyncio.Queue = asyncio.Queue()
    sentinel = object()
    usage_start = time.time()

    class _QueueSink:
        """把 core 的 _emit 事件线程安全地投递到事件循环队列。"""

        def append(self, row: dict) -> None:
            loop.call_soon_threadsafe(q.put_nowait, row)

    async def _produce() -> None:
        try:
            result = await asyncio.to_thread(
                state.graph.invoke,
                new_run_state(req.question, req.mode, req.thread_id, state.index),
            )
            await q.put({"__result__": result})
        except Exception as exc:  # noqa: BLE001
            await q.put({"__error__": str(exc)})
        await q.put(sentinel)

    set_event_sink(_QueueSink())
    task = asyncio.create_task(_produce())
    answer = ""
    try:
        while True:
            item = await q.get()
            if item is sentinel:
                break
            if isinstance(item, dict) and "__error__" in item:
                yield _sse("error", {"message": item["__error__"]})
                break
            if isinstance(item, dict) and "__result__" in item:
                answer = (item["__result__"] or {}).get("answer") or ""
                continue
            yield _sse("event", item)
    finally:
        set_event_sink(None)
        if not task.done():
            task.cancel()
    yield _sse("done", {"answer": answer, "usage": usage.since(usage_start)})
