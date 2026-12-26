"""LLM / Embedding 模型初始化。

API 启动时调用一次 setup_llm() + setup_embed() 即可；
模型名 / 地址 / Key / 超时全部来自 meter_kb/config.py。
"""

import time

from llama_index.core import Settings
from llama_index.core.base.llms.types import LLMMetadata
from llama_index.embeddings.openai import OpenAIEmbedding
from llama_index.llms.openai import OpenAI
from langchain_openai import ChatOpenAI

from .config import (
    API_KEY,
    BASE_URL,
    CHAT,
    EMBEDDING,
    EMBEDDING_BASE_URL,
    EMBEDDING_BATCH_SIZE,
    EMBEDDING_MODEL,
    EMBEDDING_TIMEOUT,
    MODEL,
    TOKEN_METER,
)
from .token_meter import UsageCallback, configure, is_enabled
from .resilience import (
    CircuitBreaker,
    CircuitBreakerOpen,
    async_retry,
    is_retryable,
    retry,
)

# LLM 调用可靠性参数：全局熔断器（连续失败 5 次打开 30s）+ 重试（最多 3 次，指数退避）
_LLM_RETRY = {"max_attempts": 3, "base_delay": 0.5, "max_delay": 5.0}
_llm_breaker = CircuitBreaker(failure_threshold=5, recovery_timeout=30.0)


class _ResilientChatOpenAI(ChatOpenAI):
    """ChatOpenAI 子类：在底层生成方法外包 retry + 熔断，覆盖所有调用路径。

    langchain 的 invoke / stream / ainvoke 以及 bind_tools 最终都会走
    ``_generate`` / ``_stream`` / ``_agenerate``，因此只需在此收口，
    上层 agent 编排与工具绑定完全无感知。
    """

    @staticmethod
    def _record_failure(exc: BaseException) -> None:
        """只有可重试异常（网络 / 超时 / 5xx）才计入熔断，避免 4xx 业务错误误触发。"""
        if is_retryable(exc):
            _llm_breaker.record_failure()

    def _generate(self, *args, **kwargs):
        if not _llm_breaker.allow():
            raise CircuitBreakerOpen("LLM 熔断器已打开，请稍后重试")
        try:
            result = retry(
                lambda: ChatOpenAI._generate(self, *args, **kwargs), **_LLM_RETRY
            )
        except Exception as exc:  # noqa: BLE001
            self._record_failure(exc)
            raise
        _llm_breaker.record_success()
        return result

    async def _agenerate(self, *args, **kwargs):
        if not _llm_breaker.allow():
            raise CircuitBreakerOpen("LLM 熔断器已打开，请稍后重试")

        async def _once():
            return await ChatOpenAI._agenerate(self, *args, **kwargs)

        try:
            result = await async_retry(_once, **_LLM_RETRY)
        except Exception as exc:  # noqa: BLE001
            self._record_failure(exc)
            raise
        _llm_breaker.record_success()
        return result

    def _stream(self, *args, **kwargs):
        """流式重试：仅在尚未产出任何 chunk 时重试，避免重复输出。"""
        max_attempts = _LLM_RETRY["max_attempts"]
        if not _llm_breaker.allow():
            raise CircuitBreakerOpen("LLM 熔断器已打开，请稍后重试")
        for attempt in range(1, max_attempts + 1):
            produced = False
            try:
                for chunk in ChatOpenAI._stream(self, *args, **kwargs):
                    produced = True
                    yield chunk
            except Exception as exc:  # noqa: BLE001
                self._record_failure(exc)
                if not produced and attempt < max_attempts and is_retryable(exc):
                    time.sleep(
                        min(
                            _LLM_RETRY["max_delay"],
                            _LLM_RETRY["base_delay"] * (2 ** (attempt - 1)),
                        )
                    )
                    continue
                raise
            _llm_breaker.record_success()
            return


class LongCatLLM(OpenAI):
    @property
    def metadata(self):
        return LLMMetadata(
            context_window=CHAT["context_window"],
            num_output=CHAT["num_output"],
            is_chat_model=True,
            is_function_calling_model=False,
            model_name=MODEL,
        )


def get_siliconflow_key() -> str | None:
    """硅基流动 Key 统一在 meter_kb/config.py 的 EMBEDDING["api_key"] 配置。"""
    return EMBEDDING["api_key"] or None


def make_embed_model() -> OpenAIEmbedding:
    api_key = get_siliconflow_key()
    if not api_key:
        raise RuntimeError(
            "未找到 Embedding API Key，请填写 meter_kb/config.py 的 "
            "EMBEDDING['api_key']。"
        )
    return OpenAIEmbedding(
        model_name=EMBEDDING_MODEL,
        api_key=api_key,
        api_base=EMBEDDING_BASE_URL,
        embed_batch_size=EMBEDDING_BATCH_SIZE,
        timeout=EMBEDDING_TIMEOUT,
    )


def check_embedding(embed_model: OpenAIEmbedding) -> None:
    print(f"正在测试 Embedding：{EMBEDDING_MODEL}（{EMBEDDING_BASE_URL}）", flush=True)
    vector = embed_model.get_text_embedding("电表的负荷曲线数据如何读取？")
    print(f"Embedding 调用成功，向量维度：{len(vector)}")


def setup_llm() -> None:
    # thinking=False 时显式关闭思考模式省 token；为 True 时不传该参数，走模型默认
    additional_kwargs = {} if CHAT["thinking"] else {"thinking": {"type": "disabled"}}
    Settings.llm = LongCatLLM(
        model=MODEL,
        api_key=API_KEY,
        api_base=BASE_URL,
        temperature=CHAT["temperature"],
        timeout=CHAT["timeout"],
        additional_kwargs=additional_kwargs,
    )


def setup_embed() -> None:
    Settings.embed_model = make_embed_model()


def _build_chat_llm(model: str, base_url: str, api_key: str, temperature: float,
                    streaming: bool, timeout: float | None = None) -> ChatOpenAI:
    """统一构建参数：计量埋点 + 流式用量采集 + 关闭思考模式，三处调用点共用。"""
    enabled = is_enabled()
    if enabled:
        configure()
    kwargs: dict = {
        "model": model,
        "api_key": api_key,
        "base_url": base_url,
        "temperature": temperature,
        "streaming": streaming,
        "timeout": CHAT["timeout"] if timeout is None else timeout,
    }
    if streaming:
        # 流式必须在客户端开 stream_usage，末帧才带 token 用量
        kwargs["stream_usage"] = True
    if enabled:
        kwargs["callbacks"] = [UsageCallback()]
    if not CHAT["thinking"]:
        kwargs["extra_body"] = {"thinking": {"type": "disabled"}}
    return _ResilientChatOpenAI(**kwargs)


def make_chat_llm(
    temperature: float = 0.1, streaming: bool = True, timeout: float | None = None
) -> ChatOpenAI:
    """构建对话用 ChatOpenAI（统一收口 MODEL/KEY/URL/超时/thinking 配置）。

    timeout 用于「图片识别」这类后台批处理：主链路沿用 CHAT["timeout"]，
    批处理需要更短的单次超时（避免一张图卡住整次入库）。

    agent 编排、记忆摘要压缩等所有需要调 LLM 的地方都走这个工厂，
    避免配置散落在多处、改一处忘一处。
    token 计量：注入 UsageCallback，流式自动打开 stream_usage 以采集末帧用量。

    配额降级：当本轮处于「配额超额降级」状态（`quotas.state.is_degraded()`）且配了
    `TOKEN_METER.lite_model` 时，自动改用轻量模型——超额的代价是质量降级，而不是直接失败。
    """
    try:
        from .quotas.state import is_degraded

        if is_degraded() and (TOKEN_METER.get("lite_model") or "").strip():
            return make_lite_llm(temperature=temperature, streaming=streaming)
    except Exception:  # noqa: BLE001 降级判断失败不影响正常调用
        pass
    return _build_chat_llm(MODEL, BASE_URL, API_KEY, temperature, streaming, timeout)


def make_lite_llm(temperature: float = 0.0, streaming: bool = False) -> ChatOpenAI:
    """低成本模型：用于摘要压缩等后台高频、低难度任务，把昂贵的主模型留给用户对话。

    配置项见 config.py 的 TOKEN_METER：lite_model / lite_base_url / lite_api_key /
    lite_temperature。lite_model 留空表示未启用分级，自动回退主模型（功能不受影响）。
    """
    lite_model = (TOKEN_METER.get("lite_model") or "").strip()
    if not lite_model:
        return make_chat_llm(temperature=temperature, streaming=streaming)
    return _build_chat_llm(
        lite_model,
        (TOKEN_METER.get("lite_base_url") or BASE_URL),
        (TOKEN_METER.get("lite_api_key") or API_KEY),
        float(TOKEN_METER.get("lite_temperature") or temperature),
        streaming,
    )
