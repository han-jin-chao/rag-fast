# LangGraph 中的 Node 与 Edge 分别是什么

> 面试题：*LangGraph 中的 Node（节点）和 Edge（边）分别是什么？*
> 本文不是概念复述：每个结论都对应 `meter_kb/multiagent/graph_demo.py` 里**真编译、真运行**的图，
> 输出贴在「实测结果」一节，可在容器内一条命令复现。

---

## 一、一句话回答

- **Node 是干活的单元**：本质是一个函数，签名 `fn(state) -> dict`（或返回 `Command`），
  用 `add_node("名字", fn)` 注册。它可以是普通函数、`Runnable`、一个 Agent、一个编译好的**子图**，
  还能挂 `retry_policy` / `timeout` / `cache_policy`。
- **Edge 是决定下一步走哪的规则**，有三种形态：
  1. `add_edge("a", "b")`：固定边；
  2. `START` / `END`：入口与出口（伪节点）；
  3. `add_conditional_edges("a", router, path_map)`：router 读 state 返回一个 key，
     `path_map` 把 key 映射到目标节点，相当于 if/else 路由。
- **动态跳转**：节点直接 `return Command(goto="b", update={...})`，运行时自己决定去哪、顺便更新状态，
  多 Agent handoff 常用这个；**并行 fan-out** 用 `Send`。
- **执行模型**：LangGraph 按**超步（superstep）**推进，同一个超步里能并行的节点会并行跑；
  它们对同一字段的更新靠 **reducer** 合并（如 `messages: Annotated[list, add_messages]`），
  不配 reducer 就会互相覆盖或直接报错。

---

## 二、Node：干活的单元

### 2.1 最小形态

```python
class State(TypedDict):
    trace: Annotated[list, operator.add]
    score: int

def plan(state: State) -> dict:
    return {"trace": ["plan"], "score": 2}

graph.add_node("plan", plan)
```

- 入参是**当前 state**（不是消息列表），返回值是**状态增量**（partial update），
  由图运行时按 channel 合并，不是整个 state 替换。
- 返回值必须是 `dict` 或 `Command`。1.3.x 里返回 `list[Send]` 会直接抛
  `InvalidUpdateError: Expected dict, got [Send(...)]`（实测见 §四·坑 2）。

### 2.2 Node 的其它形态（`graph_demo.py:348`）

| 形态 | 写法 | 实测结果 |
| --- | --- | --- |
| 普通函数 | `add_node("plan", plan)` | trace `["plan", "fast"]` |
| 子图当节点 | `parent.add_node("sub", sub_app)` | 父图 trace `["sub.step1", "sub.step2", "parent.after"]`，子图内部 `value` 由 1 → 4 |
| `retry_policy` | `add_node("flaky", fn, retry_policy=RetryPolicy(...))` | 默认策略下 1 次就失败；`retry_on=RuntimeError` 时重试到第 3 次成功 |

子图作为节点时，父图与子图的 state schema 字段同名即可直接透传（`trace` / `value`），
不需要手动拆包——这是"把一段流程封装成黑盒节点"的推荐做法。

---

## 三、Edge：决定下一步走哪

### 3.1 三种形态对照

| 形态 | API | 语义 | 适用 |
| --- | --- | --- | --- |
| 固定边 | `add_edge("a", "b")` | 无条件从 a 到 b | 流水线、必经步骤 |
| 入口/出口 | `add_edge(START, "a")`、`add_edge("b", END)` | 伪节点 START/END | 所有图 |
| 条件边 | `add_conditional_edges("a", router, path_map)` | router(state) → key，path_map[key] → 节点 | 分支、返工、终止判断 |

条件边的 `path_map` 是**白名单**：router 返回的 key 不在表里，运行时直接抛
`KeyError: 'unknown-branch'`（实测 §四·坑 1）。所以生产代码里 router 必须自己兜底：

```python
def route(state) -> str:
    branch = classify(state)
    return branch if branch in {"fast", "slow"} else "slow"   # 兜底分支
```

### 3.2 动态跳转：Command

条件边是"图结构上预先声明好的分支"，`Command` 是"节点运行时临时决定去哪"：

```python
def researcher(state) -> Command:
    return Command(goto="writer", update={"trace": ["researcher"], "rounds": state["rounds"] + 1})

def writer(state) -> Command:
    if state["rounds"] < 2:
        return Command(goto="researcher", update={"trace": ["writer-返工"]})
    return Command(goto="finish", update={"trace": ["writer-定稿"]})
```

实测轨迹：`researcher → writer-返工 → researcher → writer-定稿 → finish`，`rounds=2`。
**边界怎么划**：能用条件边表达的（状态路由、终止判断）用条件边，图结构一目了然；
表达不了的（多 Agent handoff、动态目标、需要同时带 update）用 `Command`。
两者不要混着用同一个决策点，否则排查时看不出下一步是谁决定的。

### 3.3 并行分发：Send

```python
def supervisor(state) -> Command:
    return Command(goto=[Send("worker", {"q": q}) for q in state["questions"]])

def worker(payload: dict) -> dict:      # 注意：收的是 Send 的 payload，不是 state
    time.sleep(0.25)
    return {"results": [payload["q"] + "-ok"]}
```

3 个 0.25s 的任务，总耗时 **0.25s**（串行预期 0.75s），说明同一个超步内确实并行。
`Send` 的目标节点签名是 `fn(payload)`，返回值仍然按 state schema 合并。

---

## 四、实测结果（langgraph 1.3.3）

复现命令（本地测试环境没装 langgraph，用容器）：

```bash
docker compose build ai-service
docker compose up -d ai-service
docker compose exec -T ai-service python -X utf8 meter_kb/multiagent/graph_demo.py
```

真实输出（节选，`# 通过 6/6`）：

```json
[
  {"case": "A 三种边", "fast": {"trace": ["plan", "fast"], "score": 2},
   "slow": {"trace": ["plan", "slow"], "score": 0}, "ok": true},
  {"case": "B 条件边缺兜底", "error": "KeyError: 'unknown-branch'", "raised": true,
   "fallback_trace": ["plan", "slow"], "ok": true},
  {"case": "C Command 动态跳转",
   "trace": ["researcher", "writer-返工", "researcher", "writer-定稿", "finish"],
   "rounds": 2, "ok": true},
  {"case": "D Send 并行", "results": ["q1-ok", "q2-ok", "q3-ok", "aggregated"],
   "elapsed_s": 0.25, "serial_expected_s": 0.75, "ok": true},
  {"case": "E reducer 坑", "sequential_len": 1, "sequential": ["from-B"],
   "parallel_error": "InvalidUpdateError: At key 'messages': Can receive only one value per step. Use an Annotated key to handle multiple values.",
   "with_reducer_len": 2, "with_reducer": ["from-A", "from-B"], "ok": true},
  {"case": "F 子图 / retry",
   "subgraph_trace": ["sub.step1", "sub.step2", "parent.after"], "subgraph_value": 4,
   "default_retry": {"attempts": 1, "error": "RuntimeError: 模拟第 1 次失败"},
   "explicit_retry": {"attempts": 3, "error": "ok=True"}, "ok": true}
]
```

断言版单测：`tests/test_graph_edges.py`（本地无 langgraph 时整文件 skip，容器内可执行）。

---

## 五、四个坑（都是实测踩出来的）

### 坑 1：条件边没有兜底分支 → 运行时 KeyError

`path_map` 是白名单，不是"默认走第一个"。router 返回表外的 key，图直接崩：

```
KeyError: 'unknown-branch'
```

修法：router 内部把未知值归一到默认分支（`graph_demo.py:90` 的 `_route_with_default`）。

### 坑 2：节点返回 `list[Send]` → InvalidUpdateError

1.3.x 的节点返回值必须是 `dict` / `Command`。`Send` 列表要包进 `Command(goto=[...])`：

```python
return Command(goto=[Send("worker", {"q": q}) for q in state["questions"]])
```

### 坑 3：并行写同一字段，不配 reducer 会怎样

两种表现，取决于写入是否在**同一个超步**：

| 场景 | 结果 |
| --- | --- |
| 串行（A 跑完再 B） | **静默覆盖**：最终只剩 B 写的 `["from-B"]` |
| 并行（同一超步） | **直接报错**：`InvalidUpdateError: At key 'messages': Can receive only one value per step` |
| 配 `Annotated[list, add_messages]` | 两条都保留 `["from-A", "from-B"]` |

所以"忘配 reducer 就互相覆盖"只说对了一半：串行是静默覆盖（最危险），并行是快速失败（反而安全）。
`messages` 一律用 `add_messages`；自定义字段用 `operator.add` / 自定义 reducer。

### 坑 4：`retry_policy` 默认**不重试业务异常**

`RetryPolicy` 的默认 `retry_on` 只认连接类错误（`ConnectionError`、HTTP 5xx）。
节点抛 `RuntimeError` / `ValueError` 时，`max_attempts=3` 也只会跑 1 次：

```python
RetryPolicy(max_attempts=3)                          # RuntimeError → 1 次就失败
RetryPolicy(max_attempts=3, retry_on=RuntimeError)   # → 重试到第 3 次成功
```

业务重试必须显式声明可重试异常，否则会误以为"配了 retry 就一定能扛"。

---

## 六、项目里的真实用法

`meter_kb/multiagent/core.py` 的四角色图（supervisor / research / write / review / revise / finalize）：

| 位置 | 用法 | 为什么 |
| --- | --- | --- |
| `core.py:717-726` | 6 个 `add_node` | 每个角色一个节点，节点内做 `node_guard` 包裹 |
| `core.py:728` | `add_edge(START, "supervisor")` | 唯一入口，调度先决策 |
| `core.py:729-750` | 5 条 `add_conditional_edges` | 调度决策、是否需要返工、是否定稿等分支 |
| `core.py` `AgentState.messages` | `Annotated[list, add_messages]` | 多节点并发写消息不丢 |
| `meter_kb/multiagent/failure.py` | `node_guard` | 单节点异常写 `state.errors` 回 supervisor，不崩整图 |

没有用 `Command` 做 handoff 的原因：这套图的跳转完全由 supervisor 的结构化决策驱动，
用条件边能让"谁在什么条件下跳哪"在图结构上一目了然；`Command` 留给未来
"子 Agent 自己决定呼叫谁"的场景（`graph_demo.py:158` 是可运行样例）。

---

## 七、局限

- 演示脚本依赖真实 `langgraph`，本地测试环境未安装，单测文件会 skip；容器内版本 1.3.3。
- 未演示 `checkpointer` / 断点恢复 / `interrupt` 人机协同，这些属于持久化与人工介入话题，不在本题范围。
- 并行耗时 0.25s 是单进程 `time.sleep` 的观测值，真实 LLM/检索调用的并行度还受连接池与限流约束
  （见 [并发与稳定性](./并发与稳定性.md)）。
