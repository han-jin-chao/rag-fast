"""LLM / Embedding 模型初始化。

API 启动时调用一次 setup_llm() + setup_embed() 即可；
模型名 / 地址 / Key / 超时全部来自 meter_kb/config.py。
"""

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
    return ChatOpenAI(**kwargs)


def make_chat_llm(temperature: float = 0.1, streaming: bool = True) -> ChatOpenAI:
    """构建对话用 ChatOpenAI（统一收口 MODEL/KEY/URL/超时/thinking 配置）。

    agent 编排、记忆摘要压缩等所有需要调 LLM 的地方都走这个工厂，
    避免配置散落在多处、改一处忘一处。
    token 计量：注入 UsageCallback，流式自动打开 stream_usage 以采集末帧用量。
    """
    return _build_chat_llm(MODEL, BASE_URL, API_KEY, temperature, streaming)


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
