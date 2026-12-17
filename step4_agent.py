"""电表知识库 Agent：LlamaIndex 检索 + LangChain 编排，单文件版。

LlamaIndex 负责检索：文档 → 切块 → 向量化 → Milvus 混合检索 → 生成回答。
LangChain 负责编排：create_agent 让模型自己决定何时调用哪个工具（ReAct 循环）。
两框架的桥梁：把 LlamaIndex 的 query_engine 包装成一个 LangChain @tool。

用法：
  python -X utf8 step4_agent.py                   # 交互问答（输入 exit 退出）
  python -X utf8 step4_agent.py --ask "问题"      # 单次问答后退出
  python -X utf8 step4_agent.py --add             # 增量入库尚未入库的新文档
  python -X utf8 step4_agent.py --rebuild-index   # 全量重建 Milvus 索引
  python -X utf8 step4_agent.py --check-milvus    # 只测试 Milvus 连接
  python -X utf8 step4_agent.py --check-embedding # 只测试 Embedding 调用
  python -X utf8 step4_agent.py --mode deep --ask "问题"  # 深度模式（rerank 精排）
"""

import argparse
import os
import winreg
from dataclasses import dataclass
from time import perf_counter
from typing import Any

import requests
from langchain.agents import create_agent
from langchain_core.messages import AIMessageChunk, ToolMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver
from llama_index.core import (
    Settings,
    SimpleDirectoryReader,
    StorageContext,
    VectorStoreIndex,
)
from llama_index.core.base.llms.types import LLMMetadata
from llama_index.core.node_parser import SentenceSplitter
from llama_index.core.schema import NodeWithScore
from llama_index.embeddings.openai import OpenAIEmbedding
from llama_index.llms.openai import OpenAI
from llama_index.vector_stores.milvus import MilvusVectorStore
from llama_index.vector_stores.milvus.utils import BM25BuiltInFunction
from pymilvus import MilvusClient

from meter_kb.config import API_KEY, BASE_URL, MODEL

# ============================ 配置 ============================

EMBEDDING_MODEL = os.getenv("SILICONFLOW_EMBEDDING_MODEL", "BAAI/bge-m3")
EMBEDDING_BASE_URL = "https://api.siliconflow.cn/v1"
EMBEDDING_DIM = 1024  # bge-m3 固定输出 1024 维

MILVUS_URI = os.getenv("MILVUS_URI", "http://localhost:19530")
MILVUS_TOKEN = os.getenv("MILVUS_TOKEN", "root:Milvus")
MILVUS_COLLECTION = os.getenv("MILVUS_COLLECTION", "meter_docs")
# 查询已入库文件名时的单页上限（Milvus 不支持 GROUP BY，全量捞回 Python 端去重）
INDEXED_FILES_QUERY_LIMIT = 16384

DOCS_DIR = os.getenv("DOCS_DIR", "data/docs")
CHUNK_SIZE = 1024  # bge-m3 支持 8192 token，用大 chunk 保留完整上下文
CHUNK_OVERLAP = 100
SUPPORTED_EXTS = [
    ".txt",
    ".md",
    ".docx",
    ".pdf",
    ".xlsx",
    ".xls",
    ".doc",
    ".pptx",
    ".csv",
]

# ========================= 检索模式配置 =========================


@dataclass(frozen=True)
class RetrieveConfig:
    """一次检索的完整参数。用 dataclass 而非裸字典，拼错字段名 IDE 会直接标红。"""

    retrieve_top_k: int  # 粗召回块数
    use_rerank: bool  # 是否走 reranker 精排
    rerank_top_k: int  # 精排后保留块数（use_rerank=False 时忽略）


# fast: 快速模式，top_k=5 不精排，延迟低
# deep: 深度模式，粗召回 40 块 + bge-reranker-v2-m3 精排，按文件覆盖取前 15 块
#       每个相关文件至少保留 1 块进上下文，避免 top_n 块全挤在少数文件里漏掉其余文件
RETRIEVE_MODES: dict[str, RetrieveConfig] = {
    "fast": RetrieveConfig(retrieve_top_k=5, use_rerank=False, rerank_top_k=0),
    "deep": RetrieveConfig(retrieve_top_k=40, use_rerank=True, rerank_top_k=15),
}
RERANK_MODEL = os.getenv("RERANK_MODEL", "BAAI/bge-reranker-v2-m3")
RERANK_BASE_URL = "https://api.siliconflow.cn/v1/rerank"
RERANK_TIMEOUT = 30  # 秒

# ========================= 流式输出常量 =========================

# 单次问答用的会话 id（用完即弃，不需要跨轮记忆）
SINGLE_THREAD_ID = "single"
# 交互模式的默认会话 id（贯穿整个交互循环）
DEFAULT_THREAD_ID = "default"
# 工具返回内容在终端的预览长度（超出截断，避免刷屏）
TOOL_RESULT_PREVIEW_LEN = 120


# ========================== LLM / Embedding ==========================


class LongCatLLM(OpenAI):
    @property
    def metadata(self):
        return LLMMetadata(
            context_window=128000,
            num_output=4096,
            is_chat_model=True,
            is_function_calling_model=False,
            model_name=MODEL,
        )


def _read_user_env(name: str) -> str | None:
    """从 Windows 注册表的用户级环境变量取值。

    IDE 开的终端经常没继承到进程环境变量，os.getenv 读不到时用这个兜底。
    """
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            value, _ = winreg.QueryValueEx(key, name)
            return value
    except OSError:
        return None


def get_siliconflow_key() -> str | None:
    """获取硅基流动 API Key（进程环境变量优先，兜底读注册表用户级变量）。"""
    return os.getenv("SILICONFLOW_API_KEY") or _read_user_env("SILICONFLOW_API_KEY")


def make_embed_model() -> OpenAIEmbedding:
    api_key = get_siliconflow_key()
    if not api_key:
        raise RuntimeError("未找到 SILICONFLOW_API_KEY，请先设置硅基流动 API Key。")
    return OpenAIEmbedding(
        model_name=EMBEDDING_MODEL,
        api_key=api_key,
        api_base=EMBEDDING_BASE_URL,
        embed_batch_size=32,
        timeout=120.0,
    )


def check_embedding(embed_model: OpenAIEmbedding) -> None:
    print(f"正在测试 Embedding：{EMBEDDING_MODEL}", flush=True)
    vector = embed_model.get_text_embedding("电表的负荷曲线数据如何读取？")
    print(f"Embedding 调用成功，向量维度：{len(vector)}")


def setup_llm() -> None:
    Settings.llm = LongCatLLM(
        model=MODEL,
        api_key=API_KEY,
        api_base=BASE_URL,
        temperature=0.1,
        additional_kwargs={"thinking": {"type": "disabled"}},
    )


def setup_embed() -> None:
    Settings.embed_model = make_embed_model()


# ========================= 文档读取与索引 =========================


def load_documents():
    return SimpleDirectoryReader(
        input_dir=DOCS_DIR,
        recursive=True,
        required_exts=SUPPORTED_EXTS,
    ).load_data()


def make_milvus_client() -> MilvusClient:
    try:
        return MilvusClient(uri=MILVUS_URI, token=MILVUS_TOKEN)
    except Exception as exc:
        raise RuntimeError(
            f"无法连接 Milvus ({MILVUS_URI})，请先启动 Milvus 2.6 并确认 19530 端口可用。"
        ) from exc


def make_vector_store(overwrite: bool = False) -> MilvusVectorStore:
    # 混合检索：bge-m3 密集向量 + Milvus 内置 BM25（中文分词），RRF 融合
    return MilvusVectorStore(
        uri=MILVUS_URI,
        token=MILVUS_TOKEN,
        collection_name=MILVUS_COLLECTION,
        dim=EMBEDDING_DIM,
        overwrite=overwrite,
        enable_sparse=True,
        sparse_embedding_function=BM25BuiltInFunction(
            analyzer_params={"type": "chinese"}
        ),
        hybrid_ranker="RRFRanker",
    )


def create_or_load_index(rebuild: bool = False) -> VectorStoreIndex:
    client = make_milvus_client()
    exists = client.has_collection(collection_name=MILVUS_COLLECTION)
    if exists and not rebuild:
        print(f"加载已有向量索引：{MILVUS_COLLECTION}", flush=True)
        return VectorStoreIndex.from_vector_store(
            make_vector_store(), embed_model=Settings.embed_model
        )

    print(f"读取 {DOCS_DIR} 文档...", flush=True)
    t0 = perf_counter()
    documents = load_documents()
    print(f"读取完成：{len(documents)} 个，用时 {perf_counter() - t0:.1f}s", flush=True)

    print(f"切分文档（chunk={CHUNK_SIZE}, overlap={CHUNK_OVERLAP}）...", flush=True)
    t0 = perf_counter()
    nodes = SentenceSplitter(
        chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP
    ).get_nodes_from_documents(documents)
    print(f"切分完成：{len(nodes)} 块，用时 {perf_counter() - t0:.1f}s", flush=True)

    print(f"向量化 {len(nodes)} 块（{EMBEDDING_MODEL}）...", flush=True)
    t0 = perf_counter()
    storage = StorageContext.from_defaults(
        vector_store=make_vector_store(overwrite=rebuild)
    )
    index = VectorStoreIndex(
        nodes,
        storage_context=storage,
        embed_model=Settings.embed_model,
        show_progress=True,
        insert_batch_size=64,
    )
    print(f"写入完成：{MILVUS_COLLECTION}，用时 {perf_counter() - t0:.1f}s", flush=True)
    client.close()
    return index


def get_indexed_file_names() -> set[str]:
    """查询已入库的文件名集合（增量入库时用来去重）。

    Milvus 不支持 GROUP BY，查出所有节点的 file_name 后在 Python 端用 set 去重。
    """
    client = make_milvus_client()
    try:
        if not client.has_collection(collection_name=MILVUS_COLLECTION):
            return set()
        rows = client.query(
            collection_name=MILVUS_COLLECTION,
            filter="",
            output_fields=["file_name"],
            limit=INDEXED_FILES_QUERY_LIMIT,
        )
        return {r["file_name"] for r in rows if r.get("file_name")}
    finally:
        client.close()


def add_new_documents(index: VectorStoreIndex) -> None:
    """增量入库：只向量化并追加 data/docs 里尚未入库的新文档，不动旧数据。"""
    existing = get_indexed_file_names()
    print(f"已入库 {len(existing)} 个文件，扫描 {DOCS_DIR}...", flush=True)

    new_docs = [
        d for d in load_documents() if d.metadata.get("file_name") not in existing
    ]
    if not new_docs:
        print("没有新文档需要添加。")
        return

    print(f"发现 {len(new_docs)} 个新文档：")
    for doc in new_docs:
        print(f"  - {doc.metadata.get('file_name')}")

    t0 = perf_counter()
    nodes = SentenceSplitter(
        chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP
    ).get_nodes_from_documents(new_docs)
    print(f"切分 {len(nodes)} 块，开始向量化写入...", flush=True)
    index.insert_nodes(nodes)
    print(f"新增完成，用时 {perf_counter() - t0:.1f}s", flush=True)


# ========================== LangChain Agent ==========================


def make_kb_tool(retriever, mode: str):
    """桥梁：闭包持有 retriever 和检索模式，@tool 把它变成 LangChain 工具。

    注意：docstring 不是普通注释，@tool 会把它当"工具说明书"发给模型，
    模型全靠这段话判断什么问题该调这个工具；参数注解会转成 JSON Schema。
    """
    cfg = RETRIEVE_MODES[mode]

    @tool
    def search_meter_kb(question: str) -> str:
        """检索电表知识库（产品说明书、通信协议、检定规程等）。
        需要电表型号参数、功能说明、接线、协议、故障处理等资料时调用，返回回答和来源文件。"""
        nodes = retriever.retrieve(question)
        if not nodes:
            return "未检索到相关内容"
        if cfg.use_rerank:
            raw_count = len(nodes)
            nodes = rerank_documents(question, nodes, cfg.rerank_top_k)
            files = len({n.node.metadata.get("file_name") for n in nodes})
            print(
                f"  [精排] 粗召回 {raw_count} 块 → {RERANK_MODEL} → "
                f"取 {len(nodes)} 块覆盖 {files} 个文件",
                flush=True,
            )
        return format_retrieved_nodes(nodes)

    return search_meter_kb


def format_retrieved_nodes(nodes: list[NodeWithScore]) -> str:
    """把检索命中的节点拼成带来源标记的文本，喂给 LLM。"""
    parts = []
    for n in nodes:
        file_name = n.node.metadata.get("file_name", "未知")
        parts.append(f"[来源:{file_name}]\n{n.node.text}")
    return "\n\n----\n\n".join(parts)


def _ensure_file_coverage(
    nodes: list[NodeWithScore], top_n: int
) -> list[NodeWithScore]:
    """精排后按文件覆盖选块：每个文件先保留最高分 1 块，再按相关性补满 top_n。

    解决"top_n 块全挤在少数几个文件里，漏掉大部分相关文件"的问题。
    例如粗召回 40 块来自 10 个文件，若直接取前 15 块可能只覆盖 4 个文件；
    用本函数后 10 个文件各取 1 块 + 补 5 块高相关的，覆盖全部 10 个文件。

    前提：nodes 已按相关性降序排列。
    """
    seen_files: set[str] = set()
    result: list[NodeWithScore] = []

    # 第一轮：每个文件取精排后最高分的 1 块（保证文件覆盖）
    for n in nodes:
        fn = n.node.metadata.get("file_name", "未知")
        if fn not in seen_files:
            seen_files.add(fn)
            result.append(n)

    # 第二轮：还没到 top_n，按原精排顺序从剩余块里补满
    if len(result) < top_n:
        selected = {id(n) for n in result}
        for n in nodes:
            if len(result) >= top_n:
                break
            if id(n) not in selected:
                result.append(n)
                selected.add(id(n))

    return result[:top_n]


def rerank_documents(
    query: str, nodes: list[NodeWithScore], top_n: int
) -> list[NodeWithScore]:
    """用硅基流动 bge-reranker-v2-m3 对召回节点精排，再按文件覆盖选前 top_n 个。

    先让 API 对全部召回块精排（不在 API 端截断），拿到完整排序后，
    本地用 _ensure_file_coverage 保证每个相关文件至少 1 块进上下文。
    失败时降级：直接返回粗排的前 top_n 个，不影响主流程。
    """
    api_key = get_siliconflow_key()
    if not api_key:
        print("[警告] 未找到 SILICONFLOW_API_KEY，跳过精排，使用粗排结果。", flush=True)
        return nodes[:top_n]

    texts = [n.node.text for n in nodes]
    try:
        resp = requests.post(
            RERANK_BASE_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": RERANK_MODEL,
                "query": query,
                "documents": texts,
                "top_n": len(nodes),  # 取全部精排结果，本地再按文件覆盖选
                "return_documents": False,
            },
            timeout=RERANK_TIMEOUT,
        )
        resp.raise_for_status()
        results = resp.json().get("results", [])
    except Exception as exc:
        print(f"[警告] rerank 调用失败（{exc}），降级使用粗排结果。", flush=True)
        return nodes[:top_n]

    # results 已按 relevance_score 降序，每项的 index 指向原 nodes 下标
    reranked = []
    for r in results:
        idx = r.get("index")
        if idx is not None and 0 <= idx < len(nodes):
            reranked.append(nodes[idx])
    return _ensure_file_coverage(reranked, top_n)


@tool
def read_meter_file(path: str) -> str:
    """读取电表数据文件（Excel/CSV），返回前 20 行。"""
    import pandas as pd

    df = pd.read_excel(path) if path.endswith(".xlsx") else pd.read_csv(path)
    return df.head(20).to_string()


@tool
def calc_peak_valley(peak: float, valley: float, flat: float) -> str:
    """按峰/谷/平三段电量计算总用电量（单位：度）。"""
    return f"总电量{peak + valley + flat:.2f}度，峰{peak}，谷{valley}，平{flat}"


SYSTEM_PROMPT = (
    "你是电表领域的智能助手。涉及电表型号、说明书、协议、规程等知识时，"
    "必须先调用 search_meter_kb 查知识库，不得凭空编造；"
    "读数据文件用 read_meter_file，算峰谷平电量用 calc_peak_valley。"
    "回答用中文，结论要明确。"
)


def build_agent(index, mode: str = "fast", checkpointer=None):
    cfg = RETRIEVE_MODES[mode]
    llm = ChatOpenAI(
        model=MODEL,
        api_key=API_KEY,
        base_url=BASE_URL,
        temperature=0.1,
        streaming=True,
        extra_body={"thinking": {"type": "disabled"}},
    )
    retriever = index.as_retriever(
        vector_store_query_mode="hybrid", similarity_top_k=cfg.retrieve_top_k
    )
    if checkpointer is None:
        checkpointer = InMemorySaver()
    return create_agent(
        llm,
        tools=[make_kb_tool(retriever, mode), read_meter_file, calc_peak_valley],
        system_prompt=SYSTEM_PROMPT,
        checkpointer=checkpointer,
    )


# ---- 流式输出：把三种消息拆开处理，主循环只做分发 ----


def _extract_tool_name(tool_chunk: Any) -> str | None:
    """从 tool_call_chunk 里取出工具名（兼容 dict 和对象两种形态）。"""
    if isinstance(tool_chunk, dict):
        return tool_chunk.get("name")
    return getattr(tool_chunk, "name", None)


def _handle_tool_call(msg, printed_tools: set[str]) -> None:
    """处理「模型发起工具调用」的流式片段，每个工具只打印一次开始提示。"""
    for tc in getattr(msg, "tool_call_chunks", None) or []:
        name = _extract_tool_name(tc)
        if name and name not in printed_tools:
            printed_tools.add(name)
            print(f"\n  [工具] {name} 正在执行...", flush=True)


def _handle_tool_result(msg: ToolMessage) -> None:
    """处理「工具返回结果」，只预览前 N 字符避免刷屏。"""
    raw = str(msg.content)
    snippet = raw.replace("\n", " ")[:TOOL_RESULT_PREVIEW_LEN]
    ellipsis = "..." if len(raw) > TOOL_RESULT_PREVIEW_LEN else ""
    print(f"  [工具返回] {snippet}{ellipsis}", flush=True)


def _handle_answer_chunk(msg: AIMessageChunk, state: dict) -> None:
    """处理「模型回答」的流式片段，首次输出时先打印「回答：」前缀。"""
    if not msg.content:
        return
    if not state["answer_started"]:
        print("\n回答：", end="", flush=True)
        state["answer_started"] = True
    print(msg.content, end="", flush=True)


def ask_question(agent, question: str, thread_id: str) -> None:
    """向 agent 提一个问题，流式打印工具轨迹和回答。"""
    config = {"configurable": {"thread_id": thread_id}}
    stream_state = {"answer_started": False}
    printed_tools: set[str] = set()

    for chunk in agent.stream(
        {"messages": [("user", question)]},
        config=config,
        stream_mode="messages",
    ):
        msg = chunk[0] if isinstance(chunk, (list, tuple)) else chunk

        if getattr(msg, "tool_call_chunks", None):
            _handle_tool_call(msg, printed_tools)
        elif isinstance(msg, ToolMessage) and msg.content:
            _handle_tool_result(msg)
        elif isinstance(msg, AIMessageChunk):
            _handle_answer_chunk(msg, stream_state)
    print()


# ============================== 入口 ==============================


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="电表知识库 Agent：LlamaIndex 检索 + LangChain 编排"
    )
    parser.add_argument("--ask", help="问一个问题后退出（不进入交互模式）")
    parser.add_argument(
        "--add", action="store_true", help="增量入库 data/docs 里尚未入库的新文档"
    )
    parser.add_argument(
        "--rebuild-index",
        action="store_true",
        help="全量重建 Milvus 索引（重新向量化全部文档）",
    )
    parser.add_argument(
        "--check-milvus", action="store_true", help="只测试 Milvus 连接"
    )
    parser.add_argument(
        "--check-embedding", action="store_true", help="只测试 Embedding 调用"
    )
    parser.add_argument(
        "--mode",
        choices=["fast", "deep"],
        default="fast",
        help="检索模式：fast 快速(不精排) / deep 深度(rerank 精排)",
    )
    return parser


def print_mode_banner(mode: str) -> None:
    cfg = RETRIEVE_MODES[mode]
    rerank_note = " + 精排" if cfg.use_rerank else ""
    print(
        f"检索模式：{mode}（粗召回 {cfg.retrieve_top_k} 块{rerank_note}）", flush=True
    )


def run_interactive(agent, index, checkpointer, mode: str) -> None:
    """交互问答循环：支持 /fast /deep 切换模式，exit 退出。"""
    print(f"\n进入交互模式，当前检索模式：{mode}")
    print("（输入 /fast 或 /deep 切换模式，exit / quit / 空行 退出）")
    while True:
        question = input("\n请输入问题: ").strip()
        if not question or question.lower() in {"exit", "quit"}:
            break
        if question.lower() in {"/fast", "/deep"}:
            mode = question.lower().lstrip("/")
            # 复用同一个 checkpointer，切换模式时对话记忆不丢
            agent = build_agent(index, mode=mode, checkpointer=checkpointer)
            print(f"已切换到 {mode} 模式。", flush=True)
            continue
        ask_question(agent, question, thread_id=DEFAULT_THREAD_ID)


def main() -> None:
    args = build_parser().parse_args()

    setup_llm()

    # ---- 纯检查类命令：不需要建索引，跑完就退 ----
    if args.check_milvus:
        client = make_milvus_client()
        print(f"Milvus 连接成功：{MILVUS_URI}")
        print(f"现有 collections：{client.list_collections()}")
        client.close()
        return

    setup_embed()

    if args.check_embedding:
        check_embedding(Settings.embed_model)
        return

    # ---- 需要索引的命令 ----
    index = create_or_load_index(rebuild=args.rebuild_index)

    if args.add:
        add_new_documents(index)
        return

    # ---- 问答类命令 ----
    print_mode_banner(args.mode)
    checkpointer = InMemorySaver()
    agent = build_agent(index, mode=args.mode, checkpointer=checkpointer)

    if args.ask:
        ask_question(agent, args.ask, thread_id=SINGLE_THREAD_ID)
        return

    run_interactive(agent, index, checkpointer, args.mode)


if __name__ == "__main__":
    main()
