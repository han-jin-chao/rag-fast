"""LangGraph Node / Edge 可运行演示（面试题：Node 和 Edge 分别是什么）。

每个 case 都是「真编译、真运行」的图，不是伪代码：

  A. 三种边：``add_edge`` 普通边 / ``START``、``END`` 入口出口 / ``add_conditional_edges`` 条件边
  B. 条件边缺兜底：router 返回 path_map 里没有的 key，运行时直接报错（真实现象）
  C. ``Command(goto=..., update=...)``：节点自己决定下一步去哪，多 Agent handoff 的写法
  D. ``Send``：一次 fan-out 给多个节点，同一个超步内并行执行
  E. reducer 坑：同一字段并行写，没配 reducer 会互相覆盖（对比 add_messages）
  F. Node 的其它形态：子图当节点、``retry_policy`` 自动重试

运行（需要 langgraph 环境，本地无 langgraph 时用容器）：
  python -X utf8 meter_kb/multiagent/graph_demo.py
  # 容器内：docker compose exec -T ai-service python -X utf8 meter_kb/multiagent/graph_demo.py
"""

from __future__ import annotations

import json
import operator
import time
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import Command, RetryPolicy, Send


# --------------------------------------------------------------------------- #
# A. 三种边
# --------------------------------------------------------------------------- #
class RouteState(TypedDict):
    trace: Annotated[list, operator.add]  # 用 reducer 收集轨迹，并行/多节点写入不丢
    score: int


def _plan(state: RouteState) -> dict:
    return {"trace": ["plan"], "score": 2}


def _fast(state: RouteState) -> dict:
    return {"trace": ["fast"]}


def _slow(state: RouteState) -> dict:
    return {"trace": ["slow"]}


def _route(state: RouteState) -> str:
    return "fast" if state["score"] >= 2 else "slow"


def _plan_zero(state: RouteState) -> dict:
    return {"trace": ["plan"], "score": 0}


def _build_route_graph(plan_fn) -> Any:
    graph = StateGraph(RouteState)
    graph.add_node("plan", plan_fn)
    graph.add_node("fast", _fast)
    graph.add_node("slow", _slow)
    graph.add_edge(START, "plan")  # 入口边：START -> plan
    graph.add_conditional_edges("plan", _route, {"fast": "fast", "slow": "slow"})
    graph.add_edge("fast", END)  # 出口边：fast -> END
    graph.add_edge("slow", END)
    return graph.compile()


def demo_three_edges() -> dict:
    """普通边 + START/END + 条件边（path_map 映射）。"""
    fast_run = _build_route_graph(_plan).invoke({"trace": [], "score": 0})
    slow_run = _build_route_graph(_plan_zero).invoke({"trace": [], "score": 0})

    return {
        "case": "A 三种边",
        "fast": {"trace": fast_run["trace"], "score": fast_run["score"]},
        "slow": {"trace": slow_run["trace"], "score": slow_run["score"]},
        "ok": fast_run["trace"] == ["plan", "fast"]
        and slow_run["trace"] == ["plan", "slow"],
    }


# --------------------------------------------------------------------------- #
# B. 条件边缺兜底：router 返回 path_map 里没有的 key
# --------------------------------------------------------------------------- #
def _route_unknown(state: RouteState) -> str:
    return "unknown-branch"


def demo_router_fallback() -> dict:
    """path_map 没有兜底分支时，router 返回未知 key 会怎样（真跑，抓异常）。"""
    graph = StateGraph(RouteState)
    graph.add_node("plan", _plan)
    graph.add_node("fast", _fast)
    graph.add_edge(START, "plan")
    graph.add_conditional_edges("plan", _route_unknown, {"fast": "fast"})
    graph.add_edge("fast", END)

    error = ""
    try:
        graph.compile().invoke({"trace": [], "score": 0})
    except Exception as exc:  # noqa: BLE001 这里就是要观察运行时行为
        error = f"{type(exc).__name__}: {exc}"

    # 兜底写法：router 内把未知值映射到默认分支，path_map 再补一个 DEFAULT
    def _route_with_default(state: RouteState) -> str:
        branch = _route_unknown(state)
        return branch if branch in {"fast", "slow"} else "slow"

    graph2 = StateGraph(RouteState)
    graph2.add_node("plan", _plan)
    graph2.add_node("fast", _fast)
    graph2.add_node("slow", _slow)
    graph2.add_edge(START, "plan")
    graph2.add_conditional_edges(
        "plan", _route_with_default, {"fast": "fast", "slow": "slow"}
    )
    graph2.add_edge("fast", END)
    graph2.add_edge("slow", END)
    fallback_run = graph2.compile().invoke({"trace": [], "score": 0})

    return {
        "case": "B 条件边缺兜底",
        "error": error,
        "raised": bool(error),
        "fallback_trace": fallback_run["trace"],
        "ok": bool(error) and fallback_run["trace"] == ["plan", "slow"],
    }


# --------------------------------------------------------------------------- #
# C. Command 动态跳转（多 Agent handoff）
# --------------------------------------------------------------------------- #
class HandoffState(TypedDict):
    task: str
    trace: Annotated[list, operator.add]
    rounds: int


def _researcher(state: HandoffState) -> Command:
    # 节点返回 Command：既更新状态，又直接指定下一个节点（不经过条件边）
    return Command(
        goto="writer",
        update={"trace": ["researcher"], "rounds": state["rounds"] + 1},
    )


def _writer(state: HandoffState) -> Command:
    if state["rounds"] < 2:
        return Command(goto="researcher", update={"trace": ["writer-返工"]})
    return Command(goto="finish", update={"trace": ["writer-定稿"]})


def _finish(state: HandoffState) -> dict:
    return {"trace": ["finish"]}


def demo_command_handoff() -> dict:
    graph = StateGraph(HandoffState)
    graph.add_node("researcher", _researcher)
    graph.add_node("writer", _writer)
    graph.add_node("finish", _finish)
    graph.add_edge(START, "researcher")
    graph.add_edge("finish", END)
    result = graph.compile().invoke({"task": "写一份故障分析", "trace": [], "rounds": 0})
    return {
        "case": "C Command 动态跳转",
        "trace": result["trace"],
        "rounds": result["rounds"],
        "ok": result["trace"] == ["researcher", "writer-返工", "researcher", "writer-定稿", "finish"],
    }


# --------------------------------------------------------------------------- #
# D. Send 并行 fan-out
# --------------------------------------------------------------------------- #
class FanoutState(TypedDict):
    questions: list
    results: Annotated[list, operator.add]


def _supervisor(state: FanoutState) -> Command:
    # 一次返回多个 Send：每个包独立路由到 worker，同一个超步内并行。
    # 注意：LangGraph 1.3+ 节点返回值必须是 dict / Command，Send 列表要包在 Command(goto=[...]) 里。
    return Command(
        goto=[Send("worker", {"q": q}) for q in state["questions"]]
    )


def _worker(payload: dict) -> dict:
    time.sleep(0.25)  # 模拟检索/调用耗时
    return {"results": [payload["q"] + "-ok"]}


def _aggregate(state: FanoutState) -> dict:
    # 注意：results 带 operator.add reducer，这里只能返回「增量」，再返回全量会被追加一遍
    return {"results": ["aggregated"]}


def demo_send_fanout() -> dict:
    graph = StateGraph(FanoutState)
    graph.add_node("supervisor", _supervisor)
    graph.add_node("worker", _worker)
    graph.add_node("aggregate", _aggregate)
    graph.add_edge(START, "supervisor")
    graph.add_edge("worker", "aggregate")
    graph.add_edge("aggregate", END)
    app = graph.compile()

    started = time.perf_counter()
    result = app.invoke({"questions": ["q1", "q2", "q3"], "results": []})
    elapsed = round(time.perf_counter() - started, 2)
    return {
        "case": "D Send 并行",
        "results": result["results"],
        "elapsed_s": elapsed,
        "serial_expected_s": 0.75,
        "ok": len([r for r in result["results"] if r.endswith("-ok")]) == 3
        and elapsed < 0.6,
    }


# --------------------------------------------------------------------------- #
# E. reducer 坑：并行写同一字段
# --------------------------------------------------------------------------- #
class NoReducerState(TypedDict):
    messages: list  # 没有 reducer：后写覆盖先写


class WithReducerState(TypedDict):
    messages: Annotated[list, add_messages]  # add_messages = 追加而不是覆盖


def _write_a(state) -> dict:
    return {"messages": [{"role": "assistant", "content": "from-A", "id": "a"}]}


def _write_b(state) -> dict:
    return {"messages": [{"role": "assistant", "content": "from-B", "id": "b"}]}


def _build_reducer_graph(schema, parallel: bool):
    graph = StateGraph(schema)
    graph.add_node("A", _write_a)
    graph.add_node("B", _write_b)
    graph.add_edge(START, "A")
    if parallel:
        # 同一个超步内并行：START 同时 fan-out 到 A 和 B
        graph.add_edge(START, "B")
        graph.add_edge("A", END)
    else:
        # 串行：A 跑完再跑 B（两个超步，后写覆盖前写）
        graph.add_edge("A", "B")
    graph.add_edge("B", END)
    return graph.compile()


def _content(message) -> str:
    """add_messages 会把 dict 归一成 AIMessage，这里统一取文本。"""
    if isinstance(message, dict):
        return str(message.get("content"))
    return str(getattr(message, "content", message))


def demo_reducer_pitfall() -> dict:
    """串行写=静默覆盖；并行写=直接报错；配 add_messages 才正确累加。"""
    # 1) 串行 + 无 reducer：B 覆盖 A，最终只剩一条（最容易被忽略的坑）
    sequential = _build_reducer_graph(NoReducerState, parallel=False).invoke(
        {"messages": []}
    )
    # 2) 并行 + 无 reducer：LangGraph 直接抛 InvalidUpdateError，不让你带病上线
    parallel_error = ""
    try:
        _build_reducer_graph(NoReducerState, parallel=True).invoke({"messages": []})
    except Exception as exc:  # noqa: BLE001 观察运行时行为
        parallel_error = f"{type(exc).__name__}: {str(exc).splitlines()[0]}"
    # 3) 并行 + add_messages：两条都保留
    parallel = _build_reducer_graph(WithReducerState, parallel=True).invoke(
        {"messages": []}
    )
    return {
        "case": "E reducer 坑",
        "sequential_len": len(sequential["messages"]),
        "sequential": [_content(m) for m in sequential["messages"]],
        "parallel_error": parallel_error,
        "with_reducer_len": len(parallel["messages"]),
        "with_reducer": [_content(m) for m in parallel["messages"]],
        "ok": len(sequential["messages"]) == 1
        and bool(parallel_error)
        and len(parallel["messages"]) == 2,
    }


# --------------------------------------------------------------------------- #
# F. Node 的其它形态：子图当节点 + retry_policy
# --------------------------------------------------------------------------- #
class SubState(TypedDict):
    trace: Annotated[list, operator.add]
    value: int


class ParentState(TypedDict):
    trace: Annotated[list, operator.add]
    value: int


def _sub_step1(state: SubState) -> dict:
    return {"trace": ["sub.step1"], "value": state["value"] + 1}


def _sub_step2(state: SubState) -> dict:
    return {"trace": ["sub.step2"], "value": state["value"] * 2}


def _parent_after(state: ParentState) -> dict:
    return {"trace": ["parent.after"]}


class _Flaky(TypedDict):
    attempts: int
    ok: bool


_flaky_counter = {"n": 0}


def _flaky(state: _Flaky) -> dict:
    _flaky_counter["n"] += 1
    if _flaky_counter["n"] < 3:
        raise RuntimeError(f"模拟第 {_flaky_counter['n']} 次失败")
    return {"attempts": _flaky_counter["n"], "ok": True}


def _run_flaky(retry_policy: RetryPolicy | None) -> tuple[int, str]:
    """跑一次会连续失败两次的节点，返回 (尝试次数, 异常文本)。"""
    _flaky_counter["n"] = 0
    graph = StateGraph(_Flaky)
    graph.add_node("flaky", _flaky, retry_policy=retry_policy)
    graph.add_edge(START, "flaky")
    graph.add_edge("flaky", END)
    try:
        result = graph.compile().invoke({"attempts": 0, "ok": False})
        return _flaky_counter["n"], f"ok={result['ok']}"
    except Exception as exc:  # noqa: BLE001 观察默认重试策略下的真实行为
        return _flaky_counter["n"], f"{type(exc).__name__}: {exc}"


def demo_node_forms() -> dict:
    # 子图：两个节点先编译，再整体挂到父图当「一个节点」
    sub = StateGraph(SubState)
    sub.add_node("step1", _sub_step1)
    sub.add_node("step2", _sub_step2)
    sub.add_edge(START, "step1")
    sub.add_edge("step1", "step2")
    sub.add_edge("step2", END)
    sub_app = sub.compile()

    parent = StateGraph(ParentState)
    parent.add_node("sub", sub_app)  # 子图作为节点挂载
    parent.add_node("after", _parent_after)
    parent.add_edge(START, "sub")
    parent.add_edge("sub", "after")
    parent.add_edge("after", END)
    parent_result = parent.compile().invoke({"trace": [], "value": 1})

    # retry_policy 默认只重试连接类错误（ConnectionError / 5xx），RuntimeError 不会重试
    default_attempts, default_error = _run_flaky(
        RetryPolicy(max_attempts=3, initial_interval=0.01)
    )
    # 显式 retry_on 指定可重试异常后，才真正重试到成功
    retried_attempts, retried_error = _run_flaky(
        RetryPolicy(max_attempts=3, initial_interval=0.01, retry_on=RuntimeError)
    )

    return {
        "case": "F 子图 / retry",
        "subgraph_trace": parent_result["trace"],
        "subgraph_value": parent_result["value"],
        "default_retry": {"attempts": default_attempts, "error": default_error},
        "explicit_retry": {"attempts": retried_attempts, "error": retried_error},
        "ok": parent_result["trace"] == ["sub.step1", "sub.step2", "parent.after"]
        and parent_result["value"] == 4
        and default_attempts == 1
        and retried_attempts == 3,
    }


CASES = (
    demo_three_edges,
    demo_router_fallback,
    demo_command_handoff,
    demo_send_fanout,
    demo_reducer_pitfall,
    demo_node_forms,
)


def main() -> int:
    print(f"# langgraph 版本：{_langgraph_version()}")
    results = []
    for case in CASES:
        try:
            results.append(case())
        except Exception as exc:  # noqa: BLE001 单个 case 失败不影响其余演示
            results.append({"case": case.__name__, "ok": False, "error": f"{type(exc).__name__}: {exc}"})
    print(json.dumps(results, ensure_ascii=False, indent=2))
    failed = [r for r in results if not r.get("ok")]
    print(f"\n# 通过 {len(results) - len(failed)}/{len(results)}")
    return 1 if failed else 0


def _langgraph_version() -> str:
    try:
        from importlib.metadata import version

        return version("langgraph")
    except Exception:  # noqa: BLE001
        return "unknown"


if __name__ == "__main__":
    raise SystemExit(main())
