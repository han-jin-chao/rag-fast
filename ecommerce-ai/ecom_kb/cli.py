"""命令行入口（项目B）：参考 meter_kb.cli，精简为核心命令。

运行（在 ecommerce-ai 目录下）：
  python -X utf8 -m ecom_kb.cli                    # 交互问答
  python -X utf8 -m ecom_kb.cli --ask "DTZ1352 报价和交期？"
  python -X utf8 -m ecom_kb.cli --multi --ask "为 DTZ1352 生成宣传文案"  # 多 Agent 模式
  python -X utf8 -m ecom_kb.cli --add              # 增量入库 data/docs
  python -X utf8 -m ecom_kb.cli --rebuild-index    # 全量重建索引
  python -X utf8 -m ecom_kb.cli --check-milvus / --check-embedding
  python -X utf8 -m ecom_kb.cli --ask "..." --mode deep
"""

# 脚本语境（python ecom_kb/cli.py）下补包上下文 + 切换工作目录
if __package__ in (None, ""):
    import os
    import sys
    from pathlib import Path

    _root = Path(__file__).resolve().parent.parent  # ecommerce-ai/
    if str(_root) not in sys.path:
        sys.path.insert(0, str(_root))
    os.chdir(_root)  # DOCS_DIR / MEMORY_DIR 是相对路径
    __package__ = "ecom_kb"

import argparse
import json
import uuid

from llama_index.core import Settings
from langchain_core.messages import AIMessageChunk, ToolMessage

from .agent import build_agent, build_multiagent
from .config import RETRIEVE_MODES, TOOL_RESULT_PREVIEW_LEN
from .index import add_new_documents, create_or_load_index, make_milvus_client
from .llm import check_embedding, setup_embed, setup_llm
from .multiagent.core import new_run_state, set_event_sink
from .products import query_product


def _extract_tool_name(tc):
    if isinstance(tc, dict):
        return tc.get("name")
    return getattr(tc, "name", None)


def ask_single(agent, question: str, thread_id: str) -> None:
    """向单 Agent 提问，流式打印工具轨迹与回答。"""
    config = {"configurable": {"thread_id": thread_id}}
    printed: set[str] = set()
    started = {"v": False}
    for chunk in agent.stream({"messages": [("user", question)]},
                              config=config, stream_mode="messages"):
        msg = chunk[0] if isinstance(chunk, (list, tuple)) else chunk
        if getattr(msg, "tool_call_chunks", None):
            for tc in msg.tool_call_chunks:
                name = _extract_tool_name(tc)
                if name and name not in printed:
                    printed.add(name)
                    print(f"\n  [工具] {name} 正在执行...", flush=True)
        elif isinstance(msg, ToolMessage) and msg.content:
            snippet = str(msg.content).replace("\n", " ")[:TOOL_RESULT_PREVIEW_LEN]
            print(f"  [工具返回] {snippet}", flush=True)
        elif isinstance(msg, AIMessageChunk) and msg.content:
            if not started["v"]:
                print("\n回答：", end="", flush=True)
                started["v"] = True
            print(msg.content, end="", flush=True)
    print()


def ask_multi(graph, index, question: str) -> dict:
    """向多 Agent 图提问，收集协作事件并返回最终答案。"""
    events: list = []
    set_event_sink(events)
    try:
        state = graph.invoke(new_run_state(question, "fast", "single", index))
    finally:
        set_event_sink(None)
    for e in events:
        tag = {"dispatch": "调度", "agent_start": "开始", "agent_end": "完成",
               "tool": "工具", "warn": "告警", "error": "错误"}.get(e["type"], e["type"])
        print(f"  [{tag}] {e['agent']}：{e['text']}", flush=True)
    print(f"\n最终答案：\n{state.get('answer') or ''}")
    return state


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="工业品电商平台 Agent（ecom_kb）")
    p.add_argument("--ask", help="问一个问题后退出")
    p.add_argument("--multi", action="store_true", help="使用多 Agent 协作模式")
    p.add_argument("--add", action="store_true", help="增量入库 data/docs 新文档")
    p.add_argument("--rebuild-index", action="store_true", help="全量重建 Milvus 索引")
    p.add_argument("--check-milvus", action="store_true")
    p.add_argument("--check-embedding", action="store_true")
    p.add_argument("--mode", choices=["fast", "deep"], default="fast")
    p.add_argument("--product", help="直接查商品型号（不走 LLM）")
    return p


def main() -> None:
    args = build_parser().parse_args()
    setup_llm()

    if args.product:
        print(json.dumps(query_product(args.product), ensure_ascii=False, indent=2))
        return

    if args.check_milvus:
        client = make_milvus_client()
        print(f"Milvus 连接成功，现有 collections：{client.list_collections()}")
        client.close()
        return

    setup_embed()
    if args.check_embedding:
        check_embedding(Settings.embed_model)
        return

    index = create_or_load_index(rebuild=args.rebuild_index)

    if args.add:
        print("增量入库结果：", add_new_documents(index))
        return

    if args.multi:
        graph = build_multiagent(index, mode=args.mode)
        if args.ask:
            ask_multi(graph, index, args.ask)
            return
        print("多 Agent 交互模式（exit 退出）")
        while True:
            q = input("\n请输入任务: ").strip()
            if not q or q.lower() in {"exit", "quit"}:
                break
            ask_multi(graph, index, q)
        return

    from .memory.runtime import open_checkpointer_and_memory

    with open_checkpointer_and_memory() as (checkpointer, memory):
        agent = build_agent(index, mode=args.mode, checkpointer=checkpointer)
        cfg = RETRIEVE_MODES[args.mode]
        print(f"检索模式：{args.mode}（粗召回 {cfg.retrieve_top_k} 块"
              f"{' + 精排' if cfg.use_rerank else ''}）")
        if args.ask:
            ask_single(agent, args.ask, f"single-{uuid.uuid4().hex[:8]}")
            return
        print("交互模式（exit 退出）")
        while True:
            q = input("\n请输入问题: ").strip()
            if not q or q.lower() in {"exit", "quit"}:
                memory.finalize(agent, {"configurable": {"thread_id": "default"}}, "default")
                break
            ask_single(agent, q, "default")


if __name__ == "__main__":
    main()
