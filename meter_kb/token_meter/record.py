"""LLM 调用埋点：LangChain 回调采集 token，异步入库。

统一在 meter_kb/llm.py 的 make_chat_llm() 注入 UsageCallback，
一次改造即可覆盖 agent / 摘要压缩 / 技能 / 投标审核 / 视觉 / 评测等全部调用点。
"""

import logging
import queue
import threading
import time

from langchain_core.callbacks import BaseCallbackHandler

from ..config import TOKEN_METER
from ..cost import estimate_cost
from ..observability import observe_llm
from .context import current
from .store import TokenStore
from .trim import count_tokens

logger = logging.getLogger(__name__)

_store: TokenStore | None = None
_queue: queue.Queue | None = None
_flush_thread: threading.Thread | None = None
_dropped = 0
_lock = threading.Lock()


def configure(db_path: str | None = None, queue_size: int | None = None,
             flush_interval: float | None = None, flush_batch: int | None = None) -> TokenStore:
    """初始化存储与后台落库线程（幂等）。"""
    global _store, _queue, _flush_thread
    with _lock:
        if _store is None:
            _store = TokenStore(db_path or TOKEN_METER["db_path"])
        if _queue is None:
            _queue = queue.Queue(maxsize=int(queue_size or TOKEN_METER["queue_size"]))
        if _flush_thread is None or not _flush_thread.is_alive():
            interval = float(flush_interval or TOKEN_METER["flush_interval"])
            batch = int(flush_batch or TOKEN_METER["flush_batch"])

            def _loop() -> None:
                while True:
                    time.sleep(interval)
                    try:
                        drain(batch)
                    except Exception:  # noqa: BLE001 单次异常绝不终止落库线程
                        logger.exception(
                            "token 落库线程单次 flush 异常，已忽略并继续下一轮"
                        )

            _flush_thread = threading.Thread(
                target=_loop, daemon=True, name="token-meter-flush"
            )
            _flush_thread.start()
    return _store


def get_store() -> TokenStore | None:
    return _store


def is_enabled() -> bool:
    return bool(TOKEN_METER.get("enabled"))


def _enqueue(row: dict) -> None:
    global _dropped
    if _queue is None:
        return
    try:
        _queue.put_nowait(row)
    except queue.Full:
        _dropped += 1


def drain(batch: int | None = None) -> int:
    """把队列批量写入库，返回写入条数。"""
    global _dropped
    if _store is None or _queue is None:
        return 0
    batch = int(batch or TOKEN_METER["flush_batch"])
    rows = []
    while len(rows) < batch:
        try:
            rows.append(_queue.get_nowait())
        except queue.Empty:
            break
    try:
        n = _store.insert_many(rows)
    except Exception:  # noqa: BLE001 写库失败不能吞掉已出队的数据
        # 把已出队的记录尽量放回队列头部（后进先出逆序放回，保持原顺序），
        # 下一轮 flush 重试；队列满则计入丢弃。
        logger.exception("token 用量落库失败，%d 条已出队记录回队重试", len(rows))
        for row in reversed(rows):
            try:
                _queue.put_nowait(row)
            except queue.Full:
                _dropped += 1
        return 0
    if _dropped:
        print(f"  [Token] 队列溢出，丢弃 {_dropped} 条用量记录", flush=True)
        _dropped = 0
    return n


def _as_int(obj, *keys) -> int:
    for k in keys:
        v = obj.get(k) if isinstance(obj, dict) else getattr(obj, k, None)
        if isinstance(v, int):
            return v
    return 0


def _extract_usage(response) -> tuple[dict, str]:
    """从 LangChain LlmResult 提取 token 用量，兼容流式/非流式与多种元数据位置。"""
    tu: dict = {}
    model = ""
    llm_output = getattr(response, "llm_output", None) or {}
    if isinstance(llm_output, dict):
        tu = llm_output.get("token_usage") or {}
        model = llm_output.get("model_name") or ""
    for gens in getattr(response, "generations", None) or []:
        for gen in gens or []:
            msg = getattr(gen, "message", None)
            rm = (getattr(msg, "response_metadata", None) or {}) if msg is not None else {}
            gi = getattr(gen, "generation_info", None) or {}
            if not tu:
                tu = rm.get("token_usage") or {}
            if not tu:
                tu = gi.get("usage_metadata") or gi.get("token_usage") or {}
            if not model:
                model = rm.get("model_name") or gi.get("model_name") or ""
    prompt = _as_int(tu, "prompt_tokens", "input_tokens")
    completion = _as_int(tu, "completion_tokens", "output_tokens")
    total = _as_int(tu, "total_tokens")
    if total == 0 and (prompt or completion):
        total = prompt + completion
    return {"prompt": prompt, "completion": completion, "total": total}, model


def _base_row(ctx, scene: str, model: str, usage: dict, latency_ms: int,
              cache_hit: bool = False) -> dict:
    prompt_tokens = usage.get("prompt", 0)
    completion_tokens = usage.get("completion", 0)
    return {
        "ts": time.time(),
        "user_id": ctx.user_id or "anonymous",
        "username": ctx.username or "",
        "role": ctx.role or "USER",
        "department": ctx.department or "",
        "scene": scene or ctx.scene or "",
        "mode": ctx.mode or "",
        "thread_id": ctx.thread_id or "",
        "run_id": ctx.run_id or "",
        "model": model or "",
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": usage.get("total", 0),
        "latency_ms": latency_ms,
        "cache_hit": 1 if cache_hit else 0,
        # 成本（元）：按模型单价表估算，未知模型为 0
        "cost": estimate_cost(model, prompt_tokens, completion_tokens),
    }


def _flatten_prompt_text(prompts) -> str:
    """把 LangChain 的 prompts（字符串或消息对象）拍平成纯文本。"""
    parts: list[str] = []
    for p in prompts or []:
        if isinstance(p, str):
            parts.append(p)
            continue
        content = getattr(p, "content", None)
        if isinstance(content, str):
            parts.append(content)
        elif isinstance(content, list):
            for c in content:
                parts.append(str(c.get("text", "")) if isinstance(c, dict) else str(c))
        else:
            parts.append(str(p))
    return "\n".join(parts)


def _estimate_usage(response, prompts) -> dict:
    """流式响应未回传 usage 时，用本地 tokenizer 估算 prompt / completion。"""
    try:
        prompt_tokens = count_tokens(_flatten_prompt_text(prompts))
    except Exception:  # noqa: BLE001 估算失败按 0 处理，不影响主流程
        prompt_tokens = 0
    chunks: list[str] = []
    for g in getattr(response, "generations", None) or []:
        for item in g or []:
            text = getattr(item, "text", None)
            if not text:
                text = getattr(item, "content", None)  # AIMessageChunk 用 content
            chunks.append(str(text or ""))
    try:
        completion_tokens = count_tokens("\n".join(chunks))
    except Exception:  # noqa: BLE001
        completion_tokens = 0
    return {
        "prompt": prompt_tokens,
        "completion": completion_tokens,
        "total": prompt_tokens + completion_tokens,
    }


class UsageCallback(BaseCallbackHandler):
    """采集单次 LLM 调用的 token 用量与耗时。"""

    def __init__(self, scene: str = ""):
        super().__init__()
        self.scene = scene
        self._starts: dict = {}
        self._prompts: dict = {}

    def on_llm_start(self, serialized, prompts, *, run_id, **kwargs) -> None:
        self._starts[run_id] = time.time()
        self._prompts[run_id] = prompts

    def on_llm_end(self, response, *, run_id, **kwargs) -> None:
        started = self._starts.pop(run_id, None)
        prompts = self._prompts.pop(run_id, None)
        latency = int((time.time() - started) * 1000) if started else 0
        usage, model = _extract_usage(response)
        if not usage.get("total") or not usage.get("completion"):
            # 部分国产模型流式只回传部分 usage（LongCat 等）：缺失部分用本地
            # tokenizer 估算补齐，保证 Token 中台有真实量级数据而不是恒为 0
            est = _estimate_usage(response, prompts)
            for key in ("prompt", "completion"):
                if not usage.get(key) and est.get(key):
                    usage[key] = est[key]
            usage["total"] = usage.get("prompt", 0) + usage.get("completion", 0)
        _enqueue(_base_row(current(), self.scene, model, usage, latency))
        # 可观测性：LLM 调用次数 / 延迟 / token 消耗（按模型分）
        observe_llm(model, latency, usage.get("total", 0))

    def on_llm_error(self, error, *, run_id, **kwargs) -> None:
        started = self._starts.pop(run_id, None)
        latency = int((time.time() - started) * 1000) if started else 0
        _enqueue(_base_row(current(), self.scene, "", {"prompt": 0, "completion": 0, "total": 0},
                           latency))
        observe_llm("", latency, 0)


def record_cache_hit(scene: str = "", question: str = "") -> None:
    """缓存命中：不消耗 LLM token，但留一条记录用于统计命中率与节省量。"""
    if not is_enabled():
        return
    _enqueue(_base_row(current(), scene, "cache", {"prompt": 0, "completion": 0, "total": 0}, 0,
                       cache_hit=True))


def record_manual(scene: str, model: str, usage: dict, latency_ms: int = 0,
                  cache_hit: bool = False) -> None:
    """供非 LangChain 路径手动记账（如 ragas judge）。"""
    if not is_enabled():
        return
    _enqueue(_base_row(current(), scene, model, usage, latency_ms, cache_hit))
