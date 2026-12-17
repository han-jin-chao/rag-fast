"""命令行入口：argparse 解析 + 流式输出分发 + 交互循环 + main。

运行：
  python -X utf8 -m meter_kb.cli                   # 交互问答（输入 exit 退出）
  python -X utf8 -m meter_kb.cli --ask "问题"      # 单次问答后退出
  python -X utf8 -m meter_kb.cli --add             # 增量入库尚未入库的新文档
  python -X utf8 -m meter_kb.cli --rebuild-index   # 全量重建 Milvus 索引
  python -X utf8 -m meter_kb.cli --check-milvus    # 只测试 Milvus 连接
  python -X utf8 -m meter_kb.cli --check-embedding # 只测试 Embedding 调用
  python -X utf8 -m meter_kb.cli --mode deep --ask "问题"  # 深度模式（rerank 精排）

原 step4_agent.py 保留不动，本模块为拆分后的等价 CLI 入口。
流式输出逻辑（ask_question 等）原本独立为 streaming.py，因只被 CLI 使用，已合并进来。

支持两种运行方式（效果相同）：
  · 从项目根：python -X utf8 -m meter_kb.cli ...
  · 进包目录：python cli.py ...
"""

# 直接以脚本运行（python cli.py 或 python meter_kb/cli.py）时，本模块没有父包
# 上下文，下面的 from .xxx 相对导入会报 "no known parent package"。
# 这里把项目根加入 sys.path 并声明所属包，使相对导入在脚本语境下也能生效；
# 以 -m meter_kb.cli 运行时 __package__ 已是 "meter_kb"，跳过本段，零影响。
if __package__ in (None, ""):
    import sys
    from pathlib import Path

    _project_root = str(Path(__file__).resolve().parent.parent)
    if _project_root not in sys.path:
        sys.path.insert(0, _project_root)
    __package__ = "meter_kb"

import argparse
import json
import uuid
from typing import Any

from llama_index.core import Settings
from langchain_core.messages import AIMessageChunk, ToolMessage

from .agent import build_agent
from .config import (
    DEFAULT_THREAD_ID,
    MILVUS_URI,
    RETRIEVE_MODES,
    TOOL_RESULT_PREVIEW_LEN,
)
from .index import add_new_documents, create_or_load_index, make_milvus_client
from .llm import check_embedding, setup_embed, setup_llm
from .memory.runtime import open_checkpointer_and_memory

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


def ask_question(agent, question: str, thread_id: str, memory=None) -> None:
    """向 agent 提一个问题，流式打印工具轨迹和回答。

    memory 不为 None 时，每轮结束写归档 + 触发摘要压缩（交互模式用）；
    单次 --ask 传 None，不归档不压缩，用完即弃。
    """
    config = {"configurable": {"thread_id": thread_id}}
    stream_state = {"answer_started": False}
    printed_tools: set[str] = set()
    answer_parts: list[str] = []  # 收集完整回答，供归档/压缩用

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
            if msg.content:
                answer_parts.append(msg.content)
            _handle_answer_chunk(msg, stream_state)
    print()

    if memory is not None:
        full_answer = "".join(answer_parts)
        memory.archive_append(thread_id, "user", question)
        memory.archive_append(thread_id, "assistant", full_answer)
        memory.compact_if_needed(agent, config, thread_id)


# ---- 参数解析与交互循环 ----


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
        default=None,
        help="检索模式：fast 快速 / deep 深度（问答默认 fast，评测默认 deep）",
    )
    # ---- RAGAS 评测命令 ----
    parser.add_argument(
        "--eval-ragas",
        action="store_true",
        help="运行 RAGAS 评测（检索 + 生成 + 指标 + 门禁）",
    )
    parser.add_argument(
        "--dataset",
        help="评测数据集 JSON 路径（EvalDataset 结构或 cases 数组）",
    )
    parser.add_argument(
        "--cases-json",
        "--cases",
        dest="cases_json",
        help="备用：直接传 cases 数组 JSON 路径（--dataset 未指定时使用）",
    )
    parser.add_argument(
        "--k",
        type=int,
        default=5,
        help="评测检索块数 k（默认 5）",
    )
    parser.add_argument(
        "--no-persist",
        action="store_true",
        help="评测不落库、不出报告",
    )
    parser.add_argument(
        "--show",
        action="store_true",
        help="逐条打印评测用例的分数",
    )
    return parser


def print_mode_banner(mode: str) -> None:
    cfg = RETRIEVE_MODES[mode]
    rerank_note = " + 精排" if cfg.use_rerank else ""
    print(
        f"检索模式：{mode}（粗召回 {cfg.retrieve_top_k} 块{rerank_note}）", flush=True
    )


def run_interactive(agent, index, checkpointer, memory, mode: str) -> None:
    """交互问答循环：支持 /fast /deep 切换模式，exit 退出。"""
    print(f"\n进入交互模式，当前检索模式：{mode}")
    print("（输入 /fast /deep 切换模式，/clear 清空记忆，exit / quit / 空行 退出）")
    config = {"configurable": {"thread_id": DEFAULT_THREAD_ID}}
    while True:
        question = input("\n请输入问题: ").strip()
        if not question or question.lower() in {"exit", "quit"}:
            memory.finalize(agent, config, DEFAULT_THREAD_ID)
            break
        if question.lower() == "/clear":
            try:
                # 参数是 thread_id 字符串，不是 config dict
                checkpointer.delete_thread(DEFAULT_THREAD_ID)  # 清空工作记忆
            except Exception as exc:
                print(f"[警告] 清空工作记忆失败：{exc}", flush=True)
            memory.clear_archive(DEFAULT_THREAD_ID)  # 清空归档原文
            print("已清空当前会话记忆，开始新对话。", flush=True)
            continue
        if question.lower() in {"/fast", "/deep"}:
            mode = question.lower().lstrip("/")
            # 复用同一个 checkpointer + memory，切换模式时对话记忆不丢
            agent = build_agent(index, mode=mode, checkpointer=checkpointer)
            print(f"已切换到 {mode} 模式。", flush=True)
            continue
        ask_question(agent, question, DEFAULT_THREAD_ID, memory)


# ---- RAGAS 评测命令 ----


def _load_eval_dataset(args) -> tuple:
    """读取评测数据集：优先 --dataset，其次 --cases-json。

    兼容两种 JSON 结构：含 cases 字段的 EvalDataset，或直接是 cases 数组。
    返回 (EvalDataset, runner 契约的 snake_case 用例列表)。
    """
    from pathlib import Path

    from .ragas_eval.dataset import dataset_from_cases, load_dataset

    path = args.dataset or args.cases_json
    if not path:
        raise SystemExit("评测需要数据集：请用 --dataset 或 --cases-json 指定 JSON 路径")

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    # 含 cases 字段：走 load_dataset 保留 id/name/version 等元信息
    if isinstance(data, dict) and "cases" in data:
        ds = load_dataset(path)
    else:
        # 裸 cases 数组：临时构造数据集
        cases = data if isinstance(data, list) else []
        ds = dataset_from_cases(cases, name=Path(path).stem, version="1.0")

    # runner 契约使用 snake_case 的 expected_answer / expected_docs
    rows = [
        {
            "id": c.id,
            "group": c.group,
            "question": c.question,
            "expected_answer": c.expected_answer,
            "expected_docs": list(c.expected_docs),
        }
        for c in ds.cases
    ]
    return ds, rows


def _print_eval_result(run: dict, show: bool) -> None:
    """打印评测结果：能力状态 / 耗时 / 通过率 / 指标均值 / 门禁 / 报告路径。"""
    from .ragas_eval.report import metric_label

    summary = run.get("summary") or {}
    gate = run.get("gate") or {}
    print(f"RAGAS 评测：{'已启用' if run.get('ragasEnabled') else '已降级（离线指标）'}")
    if run.get("errorMsg"):
        print(f"提示：{run['errorMsg']}")
    print(f"耗时：{run.get('durationMs')} ms")
    print(
        f"通过率：{summary.get('passed')}/{summary.get('total')} "
        f"（{summary.get('passRate')}）"
    )
    avg = summary.get("avg") or {}
    if avg:
        print("指标均值：" + "，".join(f"{metric_label(k)}={v}" for k, v in avg.items()))
    print(
        f"门禁结论：{'通过' if gate.get('passed') else '未通过'}"
        f"（score={gate.get('score')}）"
    )
    for v in gate.get("violations") or []:
        print(
            f"  - 违规：{metric_label(v.get('metric'))} {v.get('op')} "
            f"{v.get('threshold')}（实际 {v.get('actual')}）"
        )

    reports = run.get("reports") or {}
    if reports.get("html"):
        print(f"HTML 报告：{reports['html']}")
    elif reports.get("error"):
        print(f"报告生成失败：{reports['error']}")

    if show:
        print("\n逐条用例：")
        for c in run.get("cases") or []:
            print(f"  [{'通过' if c.get('passed') else '不通过'}] {c.get('question')}")
            if c.get("failReason"):
                print(f"      原因：{c['failReason']}")
            scores = c.get("scores") or {}
            if scores:
                print(
                    "      分数："
                    + "，".join(f"{metric_label(k)}={v}" for k, v in scores.items())
                )


def run_eval_ragas(index, args) -> None:
    """执行一次 RAGAS 评测并打印结果。"""
    from .ragas_eval import runner

    ds, cases = _load_eval_dataset(args)
    if not cases:
        raise SystemExit("评测用例为空，请检查数据集 JSON")
    mode = args.mode or "deep"
    print(f"评测数据集：{ds.name}（{ds.id} v{ds.version}，{len(cases)} 条用例）")
    print(f"检索模式：{mode}，k={args.k}")

    run = runner.run_ragas_evaluation(
        index,
        cases,
        mode=mode,
        k=args.k,
        dataset=ds,
        persist=not args.no_persist,
    )
    _print_eval_result(run, args.show)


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

    # ---- RAGAS 评测：复用同一索引，跑完即退 ----
    if args.eval_ragas:
        run_eval_ragas(index, args)
        return

    if args.add:
        add_new_documents(index)
        return

    # ---- 问答类命令 ----
    mode = args.mode or "fast"
    print_mode_banner(mode)
    # 根据 MEMORY_BACKEND 选择 SQLite（默认）或 SQL Server 作为记忆后端
    with open_checkpointer_and_memory() as (checkpointer, memory):
        agent = build_agent(index, mode=mode, checkpointer=checkpointer)

        if args.ask:
            # 单次问答用唯一线程 id，避免多次 --ask 互相污染历史；不归档不压缩
            ask_question(agent, args.ask, f"single-{uuid.uuid4().hex[:8]}")
            return

        run_interactive(agent, index, checkpointer, memory, mode)


if __name__ == "__main__":
    main()
