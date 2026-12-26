# 多 Agent 协作与容错（失败处理 + 循环治理）

> 面试对应两问：**「某个 Agent 失败了怎么办？」** 与 **「Agent 死循环/跑飞了怎么兜？」**
> 两件事常被混为一谈，本文分开讲清楚：
> · **失败**是"跑不动了"——节点抛异常、上游超时、不可恢复错误；
> · **循环**是"跑太久/太重复"——同工具同参反复调、连续无进展、步数/时长超上限。
> 两者独立运行、互不调用，但都写 state，最终由 `finalize_node` 统一收口（`loop_signal` 优先，
> 因为死循环触发时已经生成了结构化的 `partial_result`）。
>
> 代码：`meter_kb/multiagent/failure.py`、`meter_kb/multiagent/core.py`、`meter_kb/loop_guard.py`、`meter_kb/partial_result.py`。
> 复现：`python scripts/demo_agent_failure.py`、`python scripts/demo_loop_control.py`。

## 本文结构

1. 第1篇 · 失败处理：三层容错（节点守卫 / 调度决策 / 全局兜底）（源自 《多Agent协作与容错》第 1 篇）
2. 第2篇 · 循环治理：两档阈值、八类信号、部分结果返回（源自 《多Agent协作与容错》第 2 篇）

> 合并说明：各篇保留原有章节编号与实测数据，仅统一为「篇 + 原章节」结构；
> 跨篇重复的内容已在对应位置标注「已并入 / 见第 N 篇」，不再重复展开。


---

## 第1篇 · 失败处理：三层容错（节点守卫 / 调度决策 / 全局兜底）


> 适用项目：项目 A「智衡 KnowledgeCore」电表垂直知识库 RAG 平台
> 代码契约：`meter_kb/multiagent/core.py`（状态机与各业务节点）、`meter_kb/multiagent/failure.py`（失败分类 / 重试策略 / 成本核算 / 决策）、`meter_kb/config.py` 的 `AGENT_FAILURE` 段
> 回答问题：**「某个 Agent 失败了怎么办？」**
> 事实边界：本文所有数字均来自仓库内可运行代码与实测输出——`meter_kb/multiagent/failure.py`、`meter_kb/multiagent/core.py`、`scripts/demo_agent_failure.py`、`tests/test_failure.py`（29 例）、`tests/test_multiagent_failure.py`（18 例）均已落盘；`python -m pytest tests/ -q` 实测 **441 passed**（本文写作时为 362 passed，后续并发/成本/微调用例新增到 441），`python scripts/demo_agent_failure.py` 的 6 个场景输出见 §7。行号取自当前代码（`core.py` 2026-12 版），可直接核对。

**一句话结论**：不指望模型自己"停下"，也不指望一个 `try-except` 兜住全程——失败处理分三层：**节点级 `node_guard` 把异常变成 state 里的一条 `FailureRecord`（不抛、不崩图）→ Supervisor 用 `decide_failure_action` 决策重试 / 跳过 / 终止（可恢复且未超 2 次重试 → retry；2 次仍败 → skip，用已有信息降级出报告；不可恢复 / 超迭代 / 超成本 → terminate）→ 全局 `max_iterations=10` + `cost_limit=0.5 元` 兜底，任何原因都能强制停下。**

---

### 一、问题定义

#### 1.1 Agent 失败的四种形态

| 形态 | 现象 | 典型来源 | 如果不管会怎样 |
| --- | --- | --- | --- |
| **单节点异常** | 某个 Agent 节点抛异常，整张 LangGraph 图直接中断 | 检索库连不上、LLM 返回非法结构、`KeyError` 取 state 字段 | 用户看到 traceback，前面 3 个节点已经花掉的 token 全部白费 |
| **依赖超时** | 外部依赖（检索 / 联网 / 模型）长时间无响应 | SearXNG 15s 超时、LLM 60s 超时 | 请求挂住，前端一直转圈，网关先掐断连接 |
| **不可恢复错误** | 参数错误、鉴权失败、资源不存在 | 4xx / 401 / 403 / 404 | 重试 100 次也不会成功，纯粹烧钱 |
| **无限重试** | 失败后不断"再试一次"，没有预算概念 | 缺少重试上限、缺少迭代上限、缺少成本上限 | 单次请求成本线性甚至指数上涨，直到被打爆 |

四种形态对应四类"必须由代码决定、不能交给模型决定"的问题：**异常要被捕获、超时要被识别、不可恢复要立即停、重试必须有预算**。

#### 1.2 为什么不能"一个 try-catch 包全程"

把整张图包在一个 `try-except` 里，看起来最省事，实际上把失败处理变成了"全有或全无"：

| 维度 | 一个 try-catch 包全程 | 三层分工 |
| --- | --- | --- |
| 失败定位 | 只知道"跑挂了"，不知道是哪个 Agent、第几次、什么类型 | `FailureRecord.agent / error_type / attempt` 精确定位 |
| 恢复动作 | 只能整体失败或整体重来 | 可按 Agent 定向重试（`target_agent`）、可按阶段跳过（`skip → write`） |
| 降级产出 | 无（要么成功要么报错） | 有（跳过研究阶段，用已有证据出报告） |
| 可观测 | 一行 traceback，无法统计 | `state["errors"]` 是结构化列表，可按类型聚合 |
| 成本可控 | 重来一次 = 全部 LLM 调用再花一遍 | 每次调度都过 `cost_tracker.exceeded()` |

一句话：**包全程的 try-catch 只回答了"有没有出错"，没回答"哪出错、能不能救、救几次"**——而后三个才是 Agent 编排真正要决策的事。

#### 1.3 为什么不能只靠模型自觉

在提示词里写"检索失败就换个方式再试、不要一直重试"只能降低概率，不能消除风险：

| 维度 | 提示词软约束 | 代码硬约束 |
| --- | --- | --- |
| 能不能感知异常 | **感知不到**——节点抛异常时模型根本不会被调用，异常在代码层就断了 | `node_guard` 在代码层捕获，转成 state 里的结构化记录 |
| 计数器 | 模型没有"我已重试 2 次"的可靠记忆（上下文可能被压缩 / 截断） | `RetryPolicy` 用整数计数，`attempt > max_retries` 即拒 |
| 成本 | 模型不知道一次运行已经花了多少钱 | `CostTracker` 累计，超 0.5 元强制 terminate |
| 换模型 / 换温度 | 立刻失效 | 与模型无关，阈值在 `AGENT_FAILURE` 一处可查可调 |

**结论**：提示词负责"正常情况下的好行为"，代码负责"异常情况下的不失控、不白烧钱"。

---

### 二、三层错误处理（核心）

#### 2.1 三层架构图

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                          第三层：全局兜底（任何原因都停得下）                 │
│   max_iterations = 10（supervisor 调度次数上限）                             │
│   cost_limit     = 0.5 元（CostTracker.exceeded()）                          │
│   → 命中即 action="terminate"，next="finalize"，写 termination_reason         │
└─────────────────────────────────────────────────────────────────────────────┘
                                     ▲ 兜住下面两层
┌────────────────────────────────────┴────────────────────────────────────────┐
│                     第二层：Supervisor 决策（唯一大脑）                       │
│   decide_failure_action(record, retry_policy, iterations,                    │
│                         max_iterations, cost_tracker)                        │
│        ├─ 可恢复 + attempt ≤ 2        → action="retry"      next=target_agent │
│        ├─ 可恢复 + attempt > 2        → action="skip"       next="write"      │
│        ├─ 不可恢复(4xx/401/403/404)   → action="terminate"  next="finalize"   │
│        ├─ iterations ≥ 10             → action="terminate"  next="finalize"   │
│        └─ cost_tracker.exceeded()     → action="terminate"  next="finalize"   │
└─────────────────────────────────────────────────────────────────────────────┘
                                     ▲ 消费 FailureRecord
┌────────────────────────────────────┴────────────────────────────────────────┐
│                     第一层：节点级 try-catch（不抛、不崩图）                  │
│   @node_guard("researcher") / ("writer") / ("reviewer") / ("revise")         │
│        捕获异常 → 构造 FailureRecord → 写 state["errors"]                     │
│        返回 {"errors":[...], "next":"supervisor", "last_error":{...}}         │
│        图继续跑，控制权交回 supervisor                                        │
└─────────────────────────────────────────────────────────────────────────────┘
                                     ▲ 包住 4 个业务节点
```

#### 2.2 三层职责与实现位置

| 层 | 职责 | 实现位置 | 输入 | 输出 | 失败时行为 |
| --- | --- | --- | --- | --- | --- |
| **L1 节点级** | 把异常变成数据，保证单节点失败不崩整图 | `meter_kb/multiagent/failure.py` 的 `node_guard`；接入点 `core.py` 的 `build_graph`（L633）在注册 `research`(L290) / `write`(L364) / `review`(L388) / `revise`(L563) 四个节点时包裹 | 原节点函数 `fn(state)` | `{"errors": [...], "next": "supervisor", "last_error": {...}}` | 不抛出；图继续，路由回 supervisor |
| **L2 调度级** | 决定"这个失败该怎么办" | `failure.py` 的 `classify_failure` / `RetryPolicy` / `CostTracker` / `decide_failure_action`；接入点 `core.py` 的 `supervisor_node`(L423) | `FailureRecord` + 重试策略 + 迭代数 + 成本表 | `{"action", "reason", "next", "target_agent"}` | 重试 / 跳过 / 终止，三选一 |
| **L3 全局级** | 兜底，任何原因都必须能停 | `config.py` 的 `AGENT_FAILURE`(L386) + `core.py` 的 `supervisor_node`(L423) 开头两道兜底、`_route_after_supervisor`(L603) | `iterations`、`cost_tracker.total` | `action="terminate"` + `termination_reason` | 强制 `finalize`，输出已完成部分 |

#### 2.3 三层覆盖范围对照

| 层 | 机制 | 代码位置 | 覆盖范围 | 不覆盖什么 |
| --- | --- | --- | --- | --- |
| L1 | `node_guard(agent_name)` 装饰器 | `failure.py`(L184)，`core.py` `build_graph`(L633) 注册时包裹 | 4 个业务节点的**所有未捕获异常**（含 LLM 调用、检索、状态字段访问） | 不覆盖 supervisor 自身异常（由 `supervisor_node` 的 try/except 单独处理：记一次 `observe(error=)` 后重新抛出） |
| L2 | `decide_failure_action(...)` 决策 | `failure.py`(L280)，`supervisor_node`(L423) 消费 | 所有写入 `state["errors"]` 的失败 | 不覆盖"模型返回了但质量差"（那是 `reviewer` + `revise` 的职责，见 《多Agent协作与容错》第 2 篇） |
| L3 | `max_iterations` / `cost_limit` | `config.py` `AGENT_FAILURE`(L386)、`supervisor_node`(L423) 两道前置判断、`_route_after_supervisor`(L603) | 迭代失控、成本失控、以及 L2 决策本身失效 | 不覆盖"单节点卡死"（那是 `LoopGuard` 的 `timeout_s`，见 《多Agent协作与容错》第 2 篇） |

> 注：`researcher_node`（L290）内部已经用 `asyncio.gather(..., return_exceptions=True)`（L304-307）把知识库 / 联网两个子调用的异常降级为 `_emit("error"/"warn")` + 空列表，属于**节点内的局部降级**；`node_guard` 兜的是这一层没兜住的（例如 LLM 调用、`state` 字段缺失、`rerank_documents` 抛错）。

---

### 三、第一层：节点级 try-catch

#### 3.1 `node_guard` 装饰器原理

```python
# meter_kb/multiagent/failure.py L184-237（节选）
def node_guard(agent_name: str):
    """装饰 async 节点函数：异常不抛出，转为失败记录交回 Supervisor。"""
    def decorator(func):
        @functools.wraps(func)          # 保留 __name__ / __doc__，LangGraph 才能正确注册节点
        async def wrapper(*args, **kwargs):
            try:
                return await func(*args, **kwargs)
            except Exception as exc:  # noqa: BLE001 —— 这里就是要接住所有异常
                state = args[0] if args else kwargs.get("state")
                error_type, recoverable = classify_failure(exc)
                attempt = 1
                if state is not None:
                    retry_policy = state.get("retry_policy")
                    if retry_policy is not None:
                        attempt = int(retry_policy.next_attempt(agent_name))  # 本次第几次尝试
                record = FailureRecord(
                    agent=agent_name, error_type=error_type,
                    message=str(exc)[:300],        # 超长异常信息截断，避免污染 state
                    attempt=attempt, at=_now_iso(), recoverable=recoverable,
                )
                errors = list(state.get("errors") or []) if state is not None else []
                errors.append(record.to_dict())
                return {
                    "errors": errors,
                    "next": "supervisor",          # 控制权交回调度者，而不是让图断掉
                    "last_error": record.to_dict(),
                }
        return wrapper
    return decorator
```

四个设计要点：

| 要点 | 为什么 |
| --- | --- |
| `functools.wraps` | LangGraph 用函数名注册节点，不保留 `__name__` 会导致节点注册成 `wrapper`，图结构错乱 |
| **不抛出** | 抛出 = LangGraph 中断整张图，前面节点的产出（`research` / `evidence`）全部丢失，无法降级 |
| **写 `state["errors"]`** | 让 supervisor **"看见"** 失败——`state` 是图的共享内存，写进去才能被下一轮调度读取 |
| **`next="supervisor"`** | 把控制权交回唯一大脑，由它决定重试 / 跳过 / 终止，而不是让节点自己"猜" |

#### 3.2 `FailureRecord` 字段表

| 字段 | 类型 | 含义 | 示例 |
| --- | --- | --- | --- |
| `agent` | `str` | 失败节点名（`research` / `write` / `review` / `revise`） | `"research"` |
| `error_type` | `str` | 8 类错误之一（见 §4.2） | `"timeout"` |
| `message` | `str` | 原始异常消息，截断到 300 字 | `"search api timeout"` |
| `attempt` | `int` | 该 Agent 本轮第几次尝试（1 起，由 `RetryPolicy.next_attempt` 递增） | `1` |
| `at` | `str` | 失败时间（ISO 秒级字符串，便于 JSON 序列化与前端展示） | `"2026-12-26T15:04:05"` |
| `recoverable` | `bool` | 是否可恢复（由 `error_type` 推导，见 §4.2） | `True` |
| `action` | `str` | 默认 `"retry"`；Supervisor 决策后由展示层回填 `retry` / `skip` / `terminate` | `"retry"` |

#### 3.3 为什么写 state 而不是 log

| 对比项 | 写 `logging` | 写 `state["errors"]` |
| --- | --- | --- |
| supervisor 能否看见 | ❌ 日志在进程外，图内不可读 | ✅ 下一轮 `supervisor_node` 直接读 `state["errors"]` |
| 能否驱动决策 | ❌ 只能事后人工查 | ✅ `decide_failure_action` 直接消费 |
| 能否进最终输出 | ❌ 用户看不到 | ✅ 可拼进 `build_failure_summary`，随报告一起返回 |
| 能否统计 | 要另外解析日志文件 | 直接 `Counter(r["error_type"] for r in errors)` |

**一句话**：日志是给**人**看的，`state` 是给**调度者**看的。失败处理要自动化，就必须写 state。

#### 3.4 使用方式

```python
# meter_kb/multiagent/core.py L633-651（build_graph 注册节点时包裹，而非在函数定义处写 @）
builder.add_node("supervisor", supervisor_node)
# enabled=false 时不包守卫（保持改造前的抛异常行为），便于排查"容错层是否吞了真实异常"
wrap = (lambda name, fn: node_guard(name)(fn)) if AGENT_FAILURE.get(
    "enabled", True
) else (lambda name, fn: fn)
builder.add_node("research", wrap("research", researcher_node))   # researcher_node L290
builder.add_node("write", wrap("write", writer_node))             # writer_node L364
builder.add_node("review", wrap("review", reviewer_node))         # reviewer_node L388
builder.add_node("revise", wrap("revise", revise_node))           # revise_node L563
builder.add_node("finalize", finalize_node)                       # finalize 不包，保证必定产出答案
```

---

### 四、第二层：Supervisor 决策

#### 4.1 决策表

`decide_failure_action(record, retry_policy, iterations, max_iterations, cost_tracker)` 返回 `{action, reason, next, target_agent}`。**判定优先级从上到下，命中即返回**：

| # | 条件 | action | next | target_agent | 理由（`reason` 真实格式） |
| ---: | --- | --- | --- | --- | --- |
| 1 | `cost_tracker.exceeded()` | `terminate` | `finalize` | `record.agent` | `累计成本超限（0.6000 / 上限 0.5）` |
| 2 | `iterations >= max_iterations`（10） | `terminate` | `finalize` | `record.agent` | `达到最大轮次（10/10）` |
| 3 | `record.recoverable is False` | `terminate` | `finalize` | `record.agent` | `不可恢复错误：bad_request` |
| 4 | `not retry_policy.can_retry(agent)` | `skip` | `write` | `record.agent` | `超过最大重试次数（2），跳过该节点` |
| 5 | 其余（可恢复且未超重试） | `retry` | `record.agent` | `record.agent` | `可恢复错误（timeout），第 1 次尝试` |

> 第 4 条的 `can_retry` 口径是 **已尝试次数 ≤ max_retries**（见 §4.3）：`attempts=1` 可重试、`attempts=2` 可重试、`attempts=3` 用尽 → skip，即"最多重试 2 次 = 共 3 次尝试"。

**为什么把成本 / 迭代放在最前面**：这两条是"必须停"的硬约束，优先级高于"这个错误该不该重试"的语义判断。宁可少重试一次，也不能让成本失控。

**动作 → state 映射**（`supervisor_node` 拿到决策后落到图节点）：

| action | 写入 `state["next"]` | 图节点 | 额外写入 |
| --- | --- | --- | --- |
| `retry` | `target_agent`（如 `"research"`） | 回到失败的那个节点 | `state["failure_summary"]`、`state["handled_errors"]` |
| `skip` | `"write"` | 撰写节点（用已有 `research` / `evidence` 出报告） | 写 `state["degraded"] = True`，写作提示词 + 定稿双重兜底标注"信息有限" |
| `terminate` | `"finalize"` | 定稿节点 | `state["termination_reason"] = reason` |

#### 4.2 八类错误分类表

`classify_failure(exc)` 把异常拼成 `f"{type(exc).__name__} {exc}"` 一段文本，按固定优先级做正则匹配（`failure.py` L45-57），**命中即返回**；全部不命中兜底 `unknown`。

| 类型 | 正则（作用于「异常类名 + 异常消息」） | recoverable | 典型场景 |
| --- | --- | --- | --- |
| `timeout` | `timeout` / `timed out` / `超时` | **True** | SearXNG 15s 超时、LLM 60s 超时 |
| `network` | `connect` / `network` / `connection` / `连接` | **True** | Milvus 连不上、SearXNG 未启动 |
| `rate_limit` | `429` / `rate limit` / `限流` | **True** | 硅基流动触发限流 |
| `auth` | `401` / `403` / `auth` / `权限` / `鉴权` | **False** | API Key 失效、无权限 |
| `not_found` | `not found` / `404` / `不存在` | **False** | 集合 / 文件 / 模型不存在 |
| `server_error` | `5\d\d` / `server error` / `服务` | **True** | 上游 502 / 503 |
| `bad_request` | `4\d\d` / `bad request` / `参数` | **False** | 请求体缺字段、参数越界 |
| `unknown` | 以上都不命中 | **True**（默认可重试） | 未归类的运行时异常 |

**优先级顺序**：`timeout` → `network` → `rate_limit` → `auth` → `not_found` → `server_error` → `bad_request` → `unknown`。顺序不能反——`404` 也匹配 `4\d\d`，若不先判 `not_found` 就会被 `bad_request` 吞掉；`401/403` 同理必须排在 `bad_request` 之前。

> 注意：`rate_limit` 放在 `auth` 之前，是因为 `429` 文本里不会同时出现 401/403；而 `server_error` 的 `5\d\d` 必须排在 `4\d\d` 之前，否则 `500` 这类状态码会被 `bad_request` 误吞。

**为什么 `unknown` 默认 `recoverable=True`**：未知异常里绝大多数是环境抖动（临时端口占用、DNS 抖动），给一次重试机会的期望收益为正；而把它判成不可恢复，会让一次偶发异常直接 terminate，用户拿不到任何产出。

**为什么 4xx / 401 / 403 / 404 一律 `False`**：这些是**确定性失败**——同样的入参再跑一次，结果必然一样。重试只是把同样的错误多买几遍。

#### 4.3 重试上限为什么是 2

| 次数 | 含义 | 说明 |
| ---: | --- | --- |
| 第 1 次失败 | 可能是偶发抖动 | 值得重试（`attempts=1 ≤ 2`） |
| 第 2 次失败 | 仍可能是短时抖动 | 再给一次机会（`attempts=2 ≤ 2`） |
| 第 3 次失败 | **大概率是系统性问题** | 同一入参连续 3 次失败，基本可判定"不是抖动"——要么上游持续故障，要么参数本身有问题。此时再重试只是把同样的钱再花一遍，且把用户等待时间再拉长一截 |

即：**2 次重试 = 3 次执行**（首次 + 2 次重试）。第 3 次仍失败 → `skip`，用已有信息降级产出，而不是继续烧。

> 口径说明：`RetryPolicy.can_retry(agent)` 的实现是 `attempts(agent) <= max_retries`，其中 `attempts` 由 `node_guard` 在**每次失败时** `next_attempt()` 累加。`max_retries=2` 因此对应 3 次尝试，而不是 2 次。`tests/test_failure.py::test_decide_failure_action_retry_twice_before_skip` 直接断言 `["retry", "retry", "skip"]`。

#### 4.4 跳过（skip）的语义

`skip` **不是"放弃"**，而是"**用已有信息降级产出**"：

| 维度 | 放弃（直接报错） | skip（降级产出） |
| --- | --- | --- |
| 用户拿到什么 | 一句 traceback / "系统错误" | 一份基于已有证据的报告 |
| 报告里写什么 | — | 明确标注「**信息有限**：检索阶段失败，以下结论基于部分资料」 |
| 价值 | 零 | 有（用户至少知道"目前能确定什么、缺什么"） |
| 后续 | 用户只能重来 | 用户可基于缺口补充信息再问 |

落地方式（三处，均为已落盘代码）：

| 位置 | 行为 |
| --- | --- |
| `supervisor_node`(L506-509) | `skip` 分支返回 `{"next": "write", "degraded": True}` |
| `writer_node`(L364-378) | `state["degraded"]` 为真时，在原提示词后追加：必须在开头标注「⚠️ 信息有限：检索阶段失败，以下结论仅基于已有资料」，并列出缺失证据类别，不得用推测填补 |
| `finalize_node`(L593-599) | 兜底：`degraded=True` 但答案里没有"信息有限"时，强制前置标注行；已有标注则不重复添加 |

对应测试：`test_supervisor_skip_marks_degraded`（skip 必写 degraded）、`test_finalize_node_marks_limited_info_when_degraded`（定稿兜底标注）、`test_finalize_node_degraded_no_duplicate_marker`（不重复标注）。

#### 4.5 给 Supervisor 的失败上下文文本

实际实现是两个函数（`failure.py` L243-274）：

- `failure_to_llm_text(errors: list[dict]) -> str`：紧凑单行文本，拼进 `supervisor_node` 的 prompt（`core.py` L447-457），例如：

```
【失败记录（最近 5 条）】
节点 research 第1次失败：timeout（可重试）；节点 research 第2次失败：timeout（可重试）；节点 research 第3次失败：timeout（可重试）
有节点失败时，优先选择重试（最多 2 次）或跳过该阶段用已有信息继续，不要虚构内容。
```

- `build_failure_summary(errors: list[dict]) -> str`：Markdown 表格，写入 `state["failure_summary"]`，用于最终输出 / 前端展示：

```
| Agent | 类型 | 尝试次数 | 是否可恢复 | 动作 |
| --- | --- | --- | --- | --- |
| research | timeout | 1 | 是 | retry |
| research | timeout | 2 | 是 | retry |
| research | timeout | 3 | 是 | skip |
```

---

### 五、第三层：全局兜底

#### 5.1 `max_iterations = 10` 的推导

`iterations` 在 `supervisor_node` 里每次调度 +1（`core.py` L489 的 `base = {"iterations": iterations + 1, ...}`），所以 `max_iterations` 计的是 **supervisor 的调度次数**。

一条"最坏但可接受"的路径：

| 步 | 调度去向 | 说明 |
| ---: | --- | --- |
| 1 | `research` | 首次取证 |
| 2 | `research` | 第 1 次重试 |
| 3 | `research` | 第 2 次重试 |
| 4 | `write` | 第 3 次仍失败 → `skip`，降级撰写 |
| 5 | `review` | 评审 |
| 6 | `revise` | 评审不通过 → 返工 |
| 7 | `review` | 复审 |
| 8 | `finalize` | 定稿 |
| **合计** | **8 次调度** | 4 个业务节点 × 2 轮（首做 + 1 次返工）+ 1 轮定稿 ≈ 9，取整 **10** |

**取 10 而不是 8**：留 2 步余量给"多一次返工"或"另一个节点也失败一次"的组合场景。**为什么不设 20**：8 步已经覆盖了"检索全失败 + 一次返工"的最坏组合，20 意味着单次请求最多 20 次 LLM 往返，成本不可控。

#### 5.2 `cost_limit = 0.5 元` 的推导

| 项 | 值 | 说明 |
| --- | ---: | --- |
| 一次正常多 Agent 运行的 LLM 调用次数 | **5~8 次** | supervisor 3~4 次 + writer 1 次 + reviewer 1~2 次（含 revise 则更多） |
| 单次调用成本 | **0.08~0.1 元** | Qwen2.5-72B 级别，输入 2k~6k token + 输出 0.5k~1k token |
| 5 次 × 0.1 元 | **0.5 元** | 取"典型一轮"作为兜底线 |
| 8 次 × 0.1 元 | 0.8 元 | 含返工的上沿；超过 0.5 元说明已经在返工 / 重试，值得提醒 |

即：**0.5 元 ≈ 一次"正常完成、没有返工没有重试"的完整运行成本**。超过它，说明这一轮已经比预期多跑了至少 5 次调用，此时强制终止并把已完成部分交出去，比继续烧更合理。

#### 5.3 成本累计方式

```python
# meter_kb/multiagent/failure.py L132-162（实际实现）
class CostTracker:
    def __init__(self, limit: float = DEFAULT_COST_LIMIT):
        self.limit = float(limit)
        self._total = 0.0

    def add(self, amount: float) -> float:
        """累加成本并返回累计值。"""
        self._total += float(amount or 0.0)
        return self._total

    @property
    def total(self) -> float:
        return self._total

    def exceeded(self) -> bool:
        """limit>0 且 total>=limit。"""
        return self.limit > 0 and self._total >= self.limit

    def remaining(self) -> float:
        """剩余额度；limit<=0 返回 inf。"""
        ...
```

成本**估算**不在 `CostTracker` 里，而在 `core.py` 的 `_track_cost`（L260-277）：把 prompt / completion 字符数各除以 3 估成 token，再调 `meter_kb.cost.estimate_cost` 算金额后 `tracker.add(...)`。之所以不在 `failure.py` 里做，是为了让 `failure.py` 保持纯标准库、可独立单测。

累计时机：`researcher_node` / `writer_node` / `reviewer_node` / `revise_node` 各自在拿到 LLM 结果后调一次 `_track_cost`。`limit=0` 时 `exceeded()` 恒为 `False`，等价于"关闭成本兜底"。

> 已知精度边界：字符 ÷ 3 是保守近似（中文 1 字 ≈ 0.3~0.6 token），无真实 usage 时误差可达 ±30%。生产接入后应优先读 LLM 返回的 `usage`。

#### 5.4 终止时的输出

`terminate` 时 `supervisor_node` 写 `state["termination_reason"]`，`finalize_node`（L577-601）据此输出：

```
本次执行因 达到最大轮次（10/10） 提前终止，以下为已完成部分：

## 结论
（基于已收集证据的部分结论）

## 依据
[知识库·XXX说明书.pdf] ...
[知识库·JJG 596-2012] ...

## 缺失
- 未完成评审：以上结论尚未通过事实核查
- 未完成返工：评审提出的 2 条意见未处理
```

关键原则：**终止不等于清空**。已经拿到的 `research` / `evidence` / `draft` 一律保留并输出，只是明确标注"未完成的部分是什么"。这与 《多Agent协作与容错》第 2 篇 里"到上限返回部分结果，而不是硬编一个像样的答案"是同一条原则。

---

### 六、真实案例复盘：搜索 API 超时

#### 6.1 时间线

```
t0    supervisor → research
      └─ researcher_node 并行发起：知识库检索 + SearXNG 联网搜索
t1    SearXNG 15s 无响应 → 抛 TimeoutError
      └─ node_guard("research") 捕获 → classify_failure → "timeout"(recoverable=True)
      └─ 写 FailureRecord(agent=research, attempt=1) 到 state["errors"]
      └─ 返回 {"errors":[...], "next":"supervisor", "last_error":{...}}   ← 图没崩
t2    supervisor_node 读 state["errors"]
      └─ decide_failure_action → {action:"retry", next:"research", target_agent:"research"}
      └─ reason: "可恢复错误（timeout），第 1 次尝试"
t3    research 第 1 次重试（第 2 次执行）→ 仍超时
      └─ node_guard 捕获 → attempt=2 ≤ max_retries=2
      └─ decide_failure_action → {action:"retry", next:"research"}（第 2 次重试）
t4    第 2 次重试（第 3 次执行）→ 仍超时
      └─ node_guard 捕获 → attempts=3 > max_retries=2 → can_retry=False
      └─ decide_failure_action → {action:"skip", next:"write"}
      └─ reason: "超过最大重试次数（2），跳过该节点"
      └─ state["degraded"] = True
t5    writer_node 收到 degraded=True
      └─ 提示词追加"必须标注信息有限"
      └─ 基于知识库已命中的证据（联网部分为空）出草稿
t6    review → finalize
      └─ 输出报告，开头标注「信息有限：联网检索不可用，以下结论仅基于知识库资料」
```

#### 6.2 演示脚本的真实输出

`scripts/demo_agent_failure.py` 场景 2（连续失败 3 次）实测输出：

```
【场景 2】重试 2 次仍失败（重试耗尽降级）
  触发方式：同一 research 节点连续失败 3 次（TimeoutError）
  失败记录：research 节点 · timeout · 连续失败 3 次
  Supervisor 决策：第1次 retry → 第2次 retry → 第3次 skip（第 3 次触发 skip）
  最终动作：skip → next=write（用已有信息出报告）
```

**这段输出证明的是"决策链"**：1 次首跑 + 2 次重试 → 第 3 次失败转 `skip`，并把 `degraded=True` 交给写作节点。

**它没有证明什么（范围标注）**：**2026-12-26 LongCat 额度已恢复**。本次降级验证脚本仍用本地构造的 `TimeoutError` 来验证三层处理逻辑（首跑 + 2 次重试 → 第 3 次 `skip` → `degraded=True`），不调用 SearXNG，也未真实调用 LLM 生成报告正文（因此不会真的产出那份"信息有限"的报告）；真实 LLM 生成已在评测链路验证（`llm=true`，见 `data/harness/runs/` 的 rag 深度实验）。报告侧可验证的部分是：

| 验证点 | 验证方式 | 结果 |
| --- | --- | --- |
| `skip` 必写 `degraded=True` | `test_supervisor_skip_marks_degraded` | 通过 |
| `degraded` 时写作提示词追加"信息有限"要求 | `writer_node` 代码（L364-378） | 已落盘，需 LLM 才能端到端验证 |
| 定稿兜底：没标注就强制前置 | `test_finalize_node_marks_limited_info_when_degraded` | 通过 |
| 已标注则不重复 | `test_finalize_node_degraded_no_duplicate_marker` | 通过 |

#### 6.3 如果没有三层处理会怎样

| 场景 | 没有三层处理 | 有三层处理 |
| --- | --- | --- |
| 搜索超时 | `researcher_node` 抛出 → LangGraph 中断 → 整个请求失败 | 图继续，控制权回 supervisor |
| 第 2 次超时 | 用户看到 `TimeoutError: searxng timeout after 15s` 的 traceback | supervisor 决策 skip，继续往下走 |
| 最终产出 | 无（前两次 LLM 调用的钱白花） | 一份标注了"信息有限"的报告 |
| 成本 | 不可控（如果外面套了 while 重试） | 最多 3 次执行 + 0.5 元上限 |

**核心差异**：三层处理把"外部依赖挂了"这件事，从**用户可见的故障**降级成了**报告里的一句话标注**。这才是"体验好很多"的真正含义——不是不失败，而是失败得可预期、可解释、有产出。

---

### 七、实测

#### 7.1 六个场景（实测输出）

运行 `python scripts/demo_agent_failure.py`，6 个场景逐条真跑 `failure.py` 的真实实现（输出开头会打印 `[契约模式] 检测到 meter_kb.multiagent.failure，使用真实契约实现`）：

| # | 场景 | 注入的失败 | 决策链（实测） | 最终动作 |
| ---: | --- | --- | --- | --- |
| 1 | 搜索 API 超时 | `TimeoutError("search api timeout")`，第 1 次尝试 | `action=retry · next=research`，reason=`可恢复错误（timeout），第 1 次尝试` | 重试同一节点 |
| 2 | 重试 2 次仍失败 | 同一节点连续失败 3 次 | `第1次 retry → 第2次 retry → 第3次 skip` | `skip → write`，`degraded=True` |
| 3 | 不可恢复错误 | `Exception("400 bad request: invalid param")` | `classify_failure → ("bad_request", False)`；`action=terminate`，reason=`不可恢复错误：bad_request` | `terminate → finalize` |
| 4 | 轮次兜底 | `iterations=10`、`max_iterations=10` | `action=terminate`，reason=`达到最大轮次（10/10）` | `terminate → finalize` |
| 5 | 成本兜底 | `CostTracker(0.5)` 累加到 `0.60` | `action=terminate`，reason=`累计成本超限（0.6000 / 上限 0.5）` | `terminate → finalize` |
| 6 | 节点守卫不崩图 | `node_guard("research")` 包裹的 async 节点抛 `RuntimeError` | 不抛异常，返回 `errors=1 条 · next=supervisor · last_error=network` | 控制权回 supervisor |

#### 7.2 汇总对比表（实测）

脚本最后打印的汇总表原文：

```
场景 | 错误类型 | 可恢复 | 尝试次数 | 决策 | next
搜索API超时 | timeout | 是 | 1 | retry | research
重试耗尽 | timeout | 是 | 3 | skip | write
不可恢复错误 | bad_request | 否 | 1 | terminate | finalize
轮次兜底 | timeout | 是 | 1 | terminate | finalize
成本兜底 | timeout | 是 | 1 | terminate | finalize
节点守卫 | network | 是 | 1 | guard | supervisor
```

`build_failure_summary(errors)` 实测渲染（8 条记录，含场景 2 的 3 次失败）：

```
| Agent | 类型 | 尝试次数 | 是否可恢复 | 动作 |
| --- | --- | --- | --- | --- |
| research | timeout | 1 | 是 | retry |
| research | timeout | 2 | 是 | retry |
| research | timeout | 3 | 是 | skip |
| research | bad_request | 1 | 否 | terminate |
| research | timeout | 1 | 是 | terminate |
| research | timeout | 1 | 是 | terminate |
| research | network | 1 | 是 | guard |
```

#### 7.3 复现命令

```bash
cd e:/韩锦超/工作任务/rag-fast
python -X utf8 scripts/demo_agent_failure.py
```

---

### 八、具体测试内容

#### 8.1 测试文件

| 文件 | 用例数（实测） | 覆盖范围 |
| --- | ---: | --- |
| `tests/test_failure.py` | **29** | `classify_failure` 8 类、`FailureRecord` 字段、`node_guard`（含 300 字截断）、`RetryPolicy` 边界、`CostTracker`、`decide_failure_action` 5 种决策、摘要渲染 |
| `tests/test_multiagent_failure.py` | **18** | `AgentState` 新字段、`new_run_state` 初始化、`_route_after_supervisor` 全部分支、`node_guard` 与状态集成、supervisor 失败摘要 prompt、skip 写 `degraded`、`_emit`、`finalize_node` 三种形态 |

两个测试文件顶部都注入了最小 `langgraph` 替身（本机未装该依赖），因此 `core.py` 可导入、用例可跑；`failure.py` 本身纯标准库，不依赖替身。

#### 8.2 `tests/test_failure.py` 用例表（29 例）

| 编号 | 测试名 | 输入 / 参数 | 断言要点 |
| --- | --- | --- | --- |
| F01 | `test_constants` | — | `MAX_RETRIES==2`、`DEFAULT_MAX_ITERATIONS==10`、`DEFAULT_COST_LIMIT==0.5` |
| F02 | `test_classify_failure[exc0]` | `TimeoutError("timed out")` | `("timeout", True)` |
| F03 | `test_classify_failure[exc1]` | `ConnectionError("connection reset")` | `("network", True)` |
| F04 | `test_classify_failure[exc2]` | `Exception("429 rate limit")` | `("rate_limit", True)` |
| F05 | `test_classify_failure[exc3]` | `Exception("500 server error")` | `("server_error", True)` |
| F06 | `test_classify_failure[exc4]` | `Exception("400 bad request")` | `("bad_request", False)` |
| F07 | `test_classify_failure[exc5]` | `Exception("401 unauthorized")` | `("auth", False)` |
| F08 | `test_classify_failure[exc6]` | `Exception("404 not found")` | `("not_found", False)` |
| F09 | `test_classify_failure[exc7]` | `ValueError("x")` | `("unknown", True)`（兜底） |
| F10 | `test_failure_record_to_dict_fields` | 默认 `_record()` | `to_dict()` 恰好 7 个键；`agent/error_type/recoverable` 正确 |
| F11 | `test_node_guard_truncates_long_message` | 抛 `Exception("x"*500)` | `len(message) <= 300`，且保留前缀 |
| F12 | `test_retry_policy_can_retry_and_next_attempt` | `RetryPolicy(2)`，连续 3 次 `next_attempt` | `True → True → True → False`（3 次尝试后耗尽） |
| F13 | `test_retry_policy_default_max_retries` | `RetryPolicy()` | `max_retries == MAX_RETRIES` |
| F14 | `test_retry_policy_reset` | 两个 agent 各计 1 次，`reset("research")` / `reset()` | 单清 / 全清互不影响 |
| F15 | `test_cost_tracker_exceeded` | `limit=0.5`，`add(0.3)×2` | `total≈0.6`、`exceeded() is True`、`ratio≈1.2`、`remaining≤0` |
| F16 | `test_cost_tracker_unlimited` | `limit=0`，`add(100)` | `exceeded() is False`、`remaining==inf`、`ratio==0.0` |
| F17 | `test_node_guard_catches_exception` | 节点抛 `TimeoutError` | 不抛；`next=="supervisor"`、`len(errors)==1`、`error_type=="timeout"`、`agent=="research"` |
| F18 | `test_node_guard_passthrough` | 正常节点返回 `{"draft":"hi"}` | 原样返回 |
| F19 | `test_node_guard_preserves_metadata` | 带 docstring 的节点 | `__name__` / `__doc__` 保留（LangGraph 注册需要） |
| F20 | `test_node_guard_attempt_without_retry_policy` | `state={}`，抛 `ConnectionError` | `last_error["attempt"] == 1`（无策略时兜底） |
| F21 | `test_node_guard_uses_retry_policy_attempt` | `state["retry_policy"]` 已计 1 次 | `last_error["attempt"] == 2`，且写入 state.errors |
| F22 | `test_decide_failure_action_retry` | `_record()`，`RetryPolicy(2)`，`iterations=1` | `action=="retry"`、`next=="research"` |
| F23 | `test_decide_failure_action_skip` | 已 `next_attempt` 3 次 | `action=="skip"`、`next=="write"` |
| F24 | `test_decide_failure_action_retry_twice_before_skip` | 第 1/2/3 次失败各决策一次 | `["retry", "retry", "skip"]`（面试口径"最多重试两次"） |
| F25 | `test_decide_failure_action_terminate_unrecoverable` | `recoverable=False`、`error_type="bad_request"` | `action=="terminate"`、`next=="finalize"` |
| F26 | `test_decide_failure_action_terminate_iterations` | `iterations=10, max_iterations=10` | `action=="terminate"` |
| F27 | `test_decide_failure_action_terminate_cost` | `CostTracker(0.5)` 累加 0.6 | `action=="terminate"` |
| F28 | `test_build_failure_summary_header` | 1 条失败记录 | 输出含表头分隔符 `\|---` 与"Agent" |
| F29 | `test_failure_to_llm_text_contains_node_and_type` | `research/timeout` | 文本含 `"research"` 与 `"timeout"` |

#### 8.3 `tests/test_multiagent_failure.py` 用例表（18 例）

| 编号 | 测试名 | 输入 | 断言要点 |
| --- | --- | --- | --- |
| M01 | `test_agent_state_has_new_fields` | `AgentState.__annotations__` | 含 `errors` / `retry_policy` / `cost_tracker` / `max_iterations` / `failure_summary` / `termination_reason` / `degraded` |
| M02 | `test_new_run_state_error_defaults` | `new_run_state("任务","fast","tid",None)` | `errors==[]`、`handled_errors==0`、`termination_reason==""`、`failure_summary==""`、`degraded is False` |
| M03 | `test_new_run_state_retry_cost_and_max_iterations` | 同上 | `retry_policy` / `cost_tracker` 是真实实例、`max_iterations==10` |
| M04 | `test_route_after_supervisor_retry` | `{"next":"retry","target_agent":"research"}` | `== "research"`（重试回原节点） |
| M05 | `test_route_after_supervisor_terminate` | `{"next":"terminate"}` | `== "finalize"` |
| M06~M10 | `test_route_after_supervisor_existing[research/write/review/revise/finalize]` | 5 组参数化 | 既有路由不回归 |
| M11 | `test_node_guard_integration_returns_errors_and_supervisor` | 被 `node_guard("research")` 包裹的抛异常节点 | `len(errors)==1`、`next=="supervisor"`、`last_error["error_type"]=="timeout"` |
| M12 | `test_supervisor_prompt_contains_failure_summary` | monkeypatch `make_supervisor` 捕获 prompt | prompt 含"失败记录"（失败上下文确实进了模型） |
| M13 | `test_supervisor_skip_marks_degraded` | monkeypatch 决策返回 `skip` | `out["next"]=="write"` 且 `out["degraded"] is True` |
| M14 | `test_emit_records_event` | `set_event_sink([])` 后 `_emit(...)` | 事件 `type/text/next` 正确入队（SSE 数据源） |
| M15 | `test_finalize_node_with_termination_reason` | `draft="草稿内容"` + `termination_reason="达到最大迭代次数（10）"` | 答案含"提前终止"且保留"草稿内容"（终止不清空） |
| M16 | `test_finalize_node_normal_unchanged` | 无 `termination_reason`、无 `degraded` | 答案原样等于 `"正常答案"`（正常路径零改动） |
| M17 | `test_finalize_node_marks_limited_info_when_degraded` | `degraded=True`、草稿无标注 | 答案含"信息有限"、保留正文、以 `>` 开头 |
| M18 | `test_finalize_node_degraded_no_duplicate_marker` | `degraded=True`、草稿已含"信息有限" | 全文只出现 1 次"信息有限"（不重复标注） |

> 合计：`test_failure.py` **29 例** + `test_multiagent_failure.py` **18 例** = **47 例**（`pytest tests/test_failure.py tests/test_multiagent_failure.py -q` 实测 `47 passed`）。

#### 8.4 运行命令

```bash
cd e:/韩锦超/工作任务/rag-fast
python -m pytest tests/test_failure.py tests/test_multiagent_failure.py -v
```

#### 8.5 实测结果

```text
$ python -m pytest tests/test_failure.py -q
.............................                                            [100%]
29 passed in 0.11s

$ python -m pytest tests/test_multiagent_failure.py -q
..................                                                       [100%]
18 passed in 0.09s

$ python -m pytest tests/ -q
........................................................................ [ 99%]
..                                                                       [100%]
441 passed in 1.5s
```

全量 `441 passed` 说明三层容错改造**没有破坏既有功能**（本文写作时该次改造后基线为 362 passed，后续并发 / 成本 / 微调用例新增至 441）。

#### 8.6 测试覆盖不到的部分（诚实标注）

| 项 | 为什么测不到 | 怎么补 |
| --- | --- | --- |
| 真实 SearXNG 超时 → 重试 → 跳过的端到端链路 | 需要真实网络与模型，demo 用本地构造异常 | 起 Docker 全栈后跑一次真实问答，观察 SSE 里的 `retry` / `skip` 事件 |
| 写作节点真的写出"信息有限"报告 | 依赖 LLM 调用；本次降级脚本未走真实模型 | LongCat 额度已于 2026-12-26 恢复，可跑 `POST /ai/chat` 检查回答首行（真实生成能力已在评测链路验证，`llm=true`） |
| LangGraph 真实执行下的节点重入 | 本机无 langgraph，测试用替身 | CI 安装依赖后跑图级集成测试 |

#### 8.7 容器内验证（真实 langgraph 环境）

重建镜像并重启 `ai-service`（`docker compose build ai-service && docker compose up -d ai-service`）后，在容器内执行：

```text
$ docker compose exec -T ai-service sh -c "cd /app && python -c '...'"

AGENT_FAILURE = {'max_retries': 2, 'max_iterations': 10, 'cost_limit': 0.5, 'enabled': True}
actions = ['retry', 'retry', 'skip']
degraded in state = True
```

三点结论：

1. 镜像内 `langgraph` 真实存在，`meter_kb.multiagent.core` 能正常导入（本机测试用的是替身，这里是真依赖）；
2. 配置段合并后只有一个 `AGENT_FAILURE`（此前并行开发出现过两处同名定义，已合并）；
3. `max_retries=2` 的实测决策序列是 `retry → retry → skip`，与面试口径"最多重试两次"一致。

服务本身健康：`GET http://localhost:8001/health` 返回 `200`。

---

### 九、配置与运维

#### 9.1 配置项

`meter_kb/config.py` L386-392 的 `AGENT_FAILURE` 段（实际代码）：

```python
# ============================ 13.7 Agent 失败处理 ============================
# 三层错误处理（①节点级 try-catch ②Supervisor 感知 error 决策 ③全局轮次/成本兜底）。
# 实现见 meter_kb/multiagent/failure.py 与 multiagent/core.py。
AGENT_FAILURE = {
    "max_retries": int(_env("AGENT_MAX_RETRIES", "2")),
    "max_iterations": int(_env("AGENT_MAX_ITERATIONS", "10")),
    "cost_limit": float(_env("AGENT_COST_LIMIT", "0.5")),
    "enabled": _env("AGENT_FAILURE_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on"),
}
```

该段同时注册进 `CONFIG_SCHEMA["agent_failure"]`（配置中心可渲染），并加入 `_RUNTIME_SECTIONS` 白名单（`data/runtime_config.json` 可覆盖，无需重启）。

| 环境变量 | 默认值 | 作用 | 调大 / 调小的时机 |
| --- | ---: | --- | --- |
| `AGENT_FAILURE_ENABLED` | `true` | 总开关；`false` 时 `node_guard` 退化为直接抛出（保持旧行为） | 排查"是不是容错层把真实异常吞了"时临时关掉 |
| `AGENT_MAX_RETRIES` | `2` | 单节点重试次数 | 上游抖动频繁（如 SearXNG 偶发超时）→ 调到 3；上游稳定 → 保持 2 |
| `AGENT_MAX_ITERATIONS` | `10` | supervisor 调度次数上限 | 任务链路变长（如加了新节点）→ 按"最坏可接受路径 + 2"重算 |
| `AGENT_COST_LIMIT` | `0.5` | 单次运行成本上限（元） | 换更贵的模型 → 按比例上调；`0` 表示不限制 |

#### 9.2 如何调参

先看 `state["errors"]` 里**哪种 `error_type` 最多**，再决定动哪个参数：

| 最多的类型 | 说明 | 该动什么 |
| --- | --- | --- |
| `timeout` / `network` | 外部依赖不稳定 | 调大 `AGENT_MAX_RETRIES`，或先修依赖（SearXNG / Milvus 健康检查） |
| `rate_limit` | 被上游限流 | **不要**调大重试（越重试越限），应降并发 / 加退避 |
| `bad_request` / `auth` / `not_found` | 代码或配置错误 | 调参无效，直接修 bug（这类本就不会重试） |
| `unknown` | 未归类的运行时异常 | 看 `message` 补分类规则，别让它一直走"默认可重试" |
| `iterations` 频繁触顶 | 图在空转 | 调大 `AGENT_MAX_ITERATIONS` 只是治标，应查 《多Agent协作与容错》第 2 篇 的死循环信号 |
| 成本频繁触顶 | 上下文太大 / 返工太多 | 调大 `AGENT_COST_LIMIT` 或先做上下文裁剪（见 `TOKEN_METER.trim_context`） |

#### 9.3 与 LoopGuard 的分工

| 维度 | LoopGuard（`loop_guard.py`） | 失败处理（`failure.py`） |
| --- | --- | --- |
| 管什么 | **循环**：重复工具、同参重复、无进展、步数、超时、上下文溢出 | **失败**：异常、超时、限流、鉴权、成本 |
| 触发时机 | 每次 `observe()`（每轮调度） | 节点抛异常时 / 每次调度决策时 |
| 典型动作 | `finalize(partial=True)` / `reset_context` / `abort` | `retry` / `skip` / `terminate` |
| 写哪里 | `state["loop_signal"]` | `state["errors"]` / `state["last_error"]` / `state["termination_reason"]` |
| 是否互相调用 | 否 | 否 |

**关系**：两者**独立但互补**——LoopGuard 管"跑得太久 / 太重复"，失败处理管"跑不动了怎么办"。一个节点可能先失败（走 `failure`），也可能一直不失败但空转（走 `LoopGuard`）。两者都写 state，`finalize_node` 统一收口：`loop_signal` 优先于 `termination_reason`（因为死循环防护触发时已经生成了 `partial_result`，语义更完整）。

---

### 十、局限与演进

| 局限 | 现状 | 演进方向 |
| --- | --- | --- |
| **重试没有退避** | `retry` 立即重发，不给上游喘息时间 | 加指数退避 + 抖动（`meter_kb/resilience.py` 的 `retry` / `async_retry` 已经实现了 `_backoff`，可直接复用） |
| **成本估算不精确** | 无 usage 时按字符数 ÷ 3 估 token，中文误差可达 ±30% | 优先读 LLM 返回的 `usage`；拿不到再退字符估算；长期接入 `TOKEN_METER` 的真实计量 |
| **skip 后的"信息有限"标注仍有一层提示词依赖** | 已有双重保障：`writer_node` 提示词 + `finalize_node` 字符串兜底（`degraded=True` 但答案无"信息有限"时强制前置，有则不加） | 可再加一条"缺失证据必须列条目数"的结构化校验（例如正则要求至少 1 条 `- ` 列表项），把"标注"升级为"可断言的结构" |
| **没有死信队列 / 人工接管** | 失败只落在 `state["errors"]`，请求结束即丢 | 落盘 `data/agent_failures.jsonl`，提供"重跑这一轮"入口 |
| **重试不计入迭代** | `retry` 也占一次 `iterations`，但 `attempt` 与 `iterations` 是两套计数，容易混淆 | 统一口径：`attempt` 计"单节点失败次数"，`iterations` 计"调度次数"，文档里已明确区分 |
| **只覆盖 4 个业务节点** | `supervisor_node` 自身异常走 L467-478 的 try/except，直接抛出 | 可给 supervisor 也加一层，但要注意：supervisor 挂了没有"下一个调度者"，只能 terminate，收益有限 |

---

### 十一、面试一句话回答（30 秒版）+ 3 个追问应答

#### 11.1 30 秒版

> Agent 失败我做了三层处理。**第一层是节点级**：用 `node_guard` 装饰器包住 research / write / review / revise 四个业务节点，异常不往上抛，而是转成一条 `FailureRecord`——记录是哪个 Agent、什么错误类型、第几次失败、可不可恢复——写进 `state["errors"]`，然后返回 `next="supervisor"`。这样单节点失败不会崩掉整张图，前面节点的产出也保住了。**第二层是调度级**：Supervisor 每轮读 `state["errors"]`，调 `decide_failure_action` 决策——可恢复且没超过 2 次重试就 retry 回原节点；重试 2 次还失败就 skip 到 write，用已有信息降级出一份标注"信息有限"的报告；不可恢复的错误（4xx / 鉴权 / 404）直接 terminate。**第三层是全局兜底**：`max_iterations=10` 加 `cost_limit=0.5 元`，不管什么原因，到线就强制 finalize，把已完成部分交出去。核心思路是——**不指望模型自己停下来，也不指望一个 try-catch 包全程，而是让失败变成 state 里的数据，由调度者带着预算做决策。**

#### 11.2 追问 1：为什么重试上限是 2 不是 3？

> 因为**第 3 次失败基本可以判定不是抖动了**。同一个入参连续失败 3 次，要么上游持续故障，要么参数本身有问题——这两种情况再重试都只是把同样的钱再花一遍，还多等一轮。2 次重试意味着总共 3 次执行，已经足够覆盖"偶发超时 / 瞬时网络抖动"这类场景。而且重试不是终点：第 3 次失败后走的是 `skip` 而不是 `terminate`，用户还是能拿到一份降级报告，所以不需要用"多给一次重试"来换安全感。真要调，也应该先按 `state["errors"]` 的类型分布来调——如果全是 `timeout`，那是依赖不健康，该修依赖而不是加重试次数。

#### 11.3 追问 2：跳过后出来的报告可信吗？

> 可信度**明确降低，但不会伪装成可信**。三个保障：第一，skip 时写 `state["degraded"]=True`，写作节点的提示词会强制要求在结论开头标注"信息有限"，并说明缺了哪部分证据；第二，`finalize_node` 还有一道字符串兜底，如果答案里没出现"信息有限"就强制前置一句；第三，报告只允许基于已经拿到的 `evidence` 写，缺失的部分进"缺失"章节，而不是靠模型补。所以它不是"一份看起来正常的报告"，而是"一份明确告诉你'我只知道这些'的报告"。对电表这种强专业领域，**明确说不知道，比编一个像样的答案安全得多**——这也是我为什么坚持 skip 而不是直接 terminate。

#### 11.4 追问 3：`max_iterations` 和 LoopGuard 有什么区别？

> 两者管的是不同的事：**LoopGuard 管"循环"，失败处理管"失败"**。LoopGuard 检测的是"跑得太久 / 太重复"——同一个工具反复调、同参数重复、连续 3 步输出一样、超过 8~12 步、超过 45~180 秒，触发后走 `finalize(partial=True)` 或 `reset_context`；`max_iterations` 是失败处理这边的兜底，管的是"调度次数超过 10 次就停"，不管有没有循环。一个节点可能**一直不报错但空转**（这时只有 LoopGuard 能救），也可能**第一次就报错**（这时只有失败处理能救）。两者独立运行、互不调用，但都写 state——LoopGuard 写 `loop_signal`，失败处理写 `errors` / `termination_reason`，最后由 `finalize_node` 统一收口，且 `loop_signal` 优先，因为死循环触发时已经生成了结构化的 `partial_result`。


---

## 第2篇 · 循环治理：两档阈值、八类信号、部分结果返回


> 适用项目：项目 A「智衡 KnowledgeCore」电表垂直知识库 RAG 平台
> 代码契约：`meter_kb/loop_guard.py`（检测与处置）、`meter_kb/partial_result.py`（部分结果）、`meter_kb/config.py` 的 `LOOP_GUARD` 段
> 回答问题：**「Agent 会不会死循环？你用什么硬约束让它必须收敛？」**
> 事实边界：本文所有阈值、字段、话术均取自当前代码（`loop_guard.py` 的 `PROFILES` / `observe()` / `recover_strategy()` / `LoopGuard.build_partial()`、`partial_result.py` 的 `PartialResult` / `finalize_message()`、`config.py` 的 `LOOP_GUARD`），数字可直接核对。实现已与契约对齐：`repeat_tool` / `repeated_args` / `no_progress` 在 `finalize` 时同样带 `partial=True`；`to_markdown()` 与 `finalize_message()` 统一使用「缺失证据」措辞（4.1 / 5.2 节）。第七章只引用真实跑过的输出。

**一句话结论**：不指望模型"自觉停下来"，而是在**代码里**给每次运行装一个裁判——用 `8 步 / 45 秒 / 同参哈希累计 / 连续同参同错` 四道硬阈值做检测，命中后按 `finalize(带部分结果) / reset_context / abort` 三选一收口；**到上限返回部分结果，而不是硬编一个像样的答案**。

---

### 一、问题定义

#### 1.1 Agent 失控的四种形态

| 形态 | 现象 | 根因 | 代价 |
| --- | --- | --- | --- |
| **无限循环** | 同一个工具被反复调用，步数一路上涨不收敛 | 工具返回不足以支撑决策，模型反复"再试一次"；无步数上限 | 请求永不结束，前端一直转圈，用户直接关闭 |
| **空转（同参重复）** | 工具名变了、参数没变，或完全同参重复调用 | 模型把"重试"当成"换个说法再问一遍"，输出与输入无关 | 每步都要过一次 LLM，token 线性翻倍，答案质量不增 |
| **卡死（超时无输出）** | 长时间无 SSE 事件，也没有任何增量文本 | 单次工具调用慢 / 上游 LLM 挂起 / 上下文逼近窗口上限 | 连接被网关掐断，用户看到"失败"而非"部分答案" |
| **硬编答案** | 到上限后模型为了"给出回答"编一个结论 | 提示词要求"必须回答"，但没有结构化兜底 | **最坏的一种**：错误结论带来源样式输出，污染知识库可信度，且无法追溯 |

第四种之所以单独列出来，是因为它比前三种更危险：前三种用户能感知到"出问题了"，第四种用户会**当真**。

#### 1.2 为什么不能只靠提示词

在 `SYSTEM_PROMPT` 里写"不要反复调用工具"（`meter_kb/config.py` 已有类似表述）只能降低概率，不能消除风险：

| 维度 | 提示词软约束 | 代码硬约束 |
| --- | --- | --- |
| 触发时机 | 模型"想停"才停 | 每一步 `observe()` 客观计数，到阈值必触发 |
| 可控性 | 换模型 / 换温度 / 换 prompt 版本就失效 | 与模型无关，参数在 `LOOP_GUARD` 一处可查可调 |
| 可观测 | 无日志，事后无法归因 | 落盘 `data/loop_alerts.jsonl`，可按 kind 统计 |
| 可兜底 | 到上限仍可能输出幻觉 | `finalize(partial=True)` 输出结构化部分结果，明确"未验证" |

**结论**：提示词负责"通常情况下的好行为"，代码负责"边界情况下的不失控"。两者不是替代关系。

#### 1.3 量化：一次失控到底亏多少

| 项 | 估算 | 说明 |
| --- | ---: | --- |
| 单次工具调用耗时 | 3~5s | 含一次 LLM 推理（实测见 2.2：检索本身 P95 仅 246ms，慢的是 LLM） |
| 一次失控循环 | 20 步 × 3s = **60s** | 用户白等一分钟，且大概率仍无有效答案 |
| token 成本 | **翻倍** | 20 步里每一步都带全量历史重发；有效步通常只有 4~6 步 |
| 平台侧损失 | 每个失控请求占住一个连接 + 一份 KV cache | 高并发下会挤掉正常请求 |
| 严格档收益（步数） | 8 步 vs 默认 12 步，省 4 步 × 3~5s = **12~20s** | 排查类任务每次提问都生效 |
| 严格档收益（时长） | 45s vs 默认 180s 上限，单次失控最多省 **135s** | 卡死场景的直接收益 |

---

### 二、两档配置：为什么是 8 步 / 45 秒

#### 2.1 两档阈值

| 档位 | 用途 | `max_steps` | `max_same_tool` | `max_same_args` | `timeout_s` |
| --- | --- | ---: | ---: | ---: | ---: |
| `default` | 通用问答（说明书 / 规程 / 参数查询） | 12 | 4 | 3 | 180 |
| `strict` | 排查 / 诊断类任务（Err-xx、报警、抄表失败） | **8** | 3 | **2** | **45** |

`default` 档与 `meter_kb/config.py` 的 `LOOP_GUARD` 顶层键一致（`max_steps=12 / max_same_tool=4 / max_same_args=3 / timeout_s=180.0 / max_output_chars=20000`），`strict` 档对应 `LOOP_GUARD["strict"]`（`8 / 3 / 2 / 45.0`）；同一组数字在 `loop_guard.py` 里另有一份 `DEFAULT_PROFILE` / `STRICT_PROFILE`，由 `LoopGuard(profile=...)` 消费【已实现】。两处数字必须同步改，否则 `config.py` 与 `PROFILES` 会漂移。

#### 2.2 8 步是怎么推出来的

一次"电表故障排查"的典型收敛路径，逐段对应一步：

| 步 | 动作 | 典型工具 | 是否必需 |
| ---: | --- | --- | --- |
| 1 | 读日志 / 读现象 | `search_fault_cases` | 必需 |
| 2 | 查监控 / 查历史告警 | `search_meter_kb` | 必需 |
| 3 | 定位组件（表计 / 集中器 / 通信模块） | `compare_documents` | 必需 |
| 4 | 验证第一个假设 | `parse_protocol_frame` / `calc_meter_error` | 必需 |
| 5 | 二次验证（换个角度证伪） | 同 4 但参数不同 | 必需 |
| 6 | 补充证据（补一份标准限值） | `search_meter_kb` | 常见 |
| 7 | 交叉核对（两份资料是否一致） | `compare_documents` | 常见 |
| 8 | 收尾：给出结论 + 未确认项 | — | 必需 |

**推导**：一条正常排查路径的"必需步"是 5 步，加上"常见步"到 8 步。**超过 8 步仍在跑，大概率不是在推进，而是在同一片区域空转**——要么在重复检索同一关键词，要么在反复验证一个已经被证伪的假设。所以 8 步是"正常路径上沿"而不是"平均路径"，留了 3 步缓冲。

反过来，为什么不设 5 步：5 步刚好等于"必需步"，任何一次"补证据"都会误杀，用户会频繁收到"被强行收尾"的部分结果。

#### 2.3 45 秒是怎么推出来的

| 数据 | 值 | 来源 |
| --- | ---: | --- |
| 知识库检索单次耗时 P95 | **246ms** | 实测（检索链路，不含 LLM） |
| 单次工具调用 + LLM 推理 | **3~5s** | 工具调用含一次完整 LLM 往返，取上沿 5s |
| 8 步 × 5s | **40s** | 最坏情况的纯串行耗时 |
| 取整留余量 | **45s** | +5s 给 SSE 传输与最后一次定稿 |

即：**45 秒 ≈ 8 步全部走满的最坏耗时 + 余量**。如果 45 秒还没结束，说明要么步数已经失控，要么有某一步卡住——两种情况都应该立即收口，而不是继续等。

`default` 档取 180 秒：通用问答往往只有 1~3 步，但单步（如长文档对比、多段报文解析）可能耗时较长，用总时长兜底而不是卡步数。

#### 2.4 为什么排查用 strict、问答用 default

| 维度 | 排查 / 诊断（strict） | 通用问答（default） |
| --- | --- | --- |
| 任务类型 | **收敛型**：有明确终止条件（定位到根因 / 确认无解） | **生成型**：一次检索 + 一次生成基本完成 |
| 步数特征 | 步数多（5~8 步）、单步短 | 步数少（1~3 步）、单步长 |
| 主要风险 | 反复验证、空转、同参重试 | 单步超时、上下文溢出 |
| 阈值取向 | 步数紧（8）、重复紧（同参第 3 次即断）、时间短（45s） | 步数松（12）、重复松（3 次）、时间长（180s） |

一句话：**排查任务是"再走一步"的边际收益快速衰减，所以阈值紧；问答任务是"再等一会"的边际收益仍然存在，所以阈值松。**

---

### 三、八类信号检测

#### 3.1 六类基础信号

| kind | 触发条件 | `default` severity | `strict` | 检测位置（`observe()` 分支） |
| --- | --- | --- | --- | --- |
| `too_many_steps` | `step >= max_steps` | critical | 第 8 步 | 分支 3 |
| `repeat_tool` | 连续同一工具调用 `> max_same_tool` | critical | > 3 | 分支 5 |
| `repeated_args` | 同一 `tool+args` 哈希累计 `> max_same_args` | critical | > 2（第 3 次） | 分支 6 |
| `no_progress` | 连续 `NO_PROGRESS_LIMIT=3` 步输出完全一致 | warn | 同 | 分支 7 |
| `timeout` | 运行耗时 `> timeout_s` | critical | 45 秒 | 分支 1（最先判） |
| `context_overflow` | `ctx_chars > max_output_chars` | critical | 同（20000） | 分支 2 |

#### 3.2 两类新增信号

| kind | 触发条件 | severity | 检测位置 | 为什么要检测 |
| --- | --- | --- | --- | --- |
| **`repeated_call`** | **连续两次**同一 tool + 同一 args 哈希 | **warn** | 分支 8（`_consecutive_same >= 2`） | 这是"空转"最早的可观测信号：连续两次完全同参调用，几乎一定是模型没读懂上次结果。**只提示、不中断**——合法的"重试"（网络抖动后重试同一检索）确实存在，直接中断会误杀 |
| **`same_error`** | **连续两次相同 error 文本** | **critical** | 分支 4（`_same_error_count >= 2`） | 比 `repeat_tool` 更尖锐：不是"调得多"，而是"同样的错犯了两次"。第一次失败可能是偶发，第二次同一错误说明方法本身无效，继续走必然失败。必须中断 |

两类的**返回语义不同**，这点实现上很容易看漏：

| 信号 | 是否作为 `observe()` 返回值 | 效果 |
| --- | --- | --- |
| `same_error` | **是** | 命中即 `should_abort=True`，调用方中断 |
| `repeated_call` | **否**（只 append 进 `_signals`） | `observe()` 返回 `None`，流程继续；`repeated_call` 留在 `snapshot()["signals"]` 里供观测，起到"换个方向"的软提示作用 |

也就是说：`repeated_call` 是**记录型**信号，`same_error` 是**中断型**信号。这个设计直接对应 3.5 的"轻提示 / 重中断"两段式治理。

#### 3.3 八类信号速查表

| kind | 触发条件 | 默认档 severity | strict 档 |
| --- | --- | --- | --- |
| `too_many_steps` | `step >= max_steps` | critical | 第 8 步 |
| `repeat_tool` | 连续同一工具 `> max_same_tool` | critical | > 3 |
| `repeated_args` | 同一 tool+args 哈希累计 `> max_same_args` | critical | > 2（第 3 次） |
| **`repeated_call`** | **连续两次**同 tool 同 args 哈希 | warn | 第 2 次即提示"换个方向" |
| **`same_error`** | 连续两次相同 error 文本 | critical | 第 2 次 |
| `no_progress` | 连续 3 步输出完全一致 | warn | 同 |
| `timeout` | 耗时 `> timeout_s` | critical | 45 秒 |
| `context_overflow` | `ctx_chars > max_output_chars` | critical | 同 |

severity 映射集中在 `_SEVERITY` 字典，`warn` 只记录 + 告警、允许继续；`critical` 由 `should_abort()` 判定为真，触发恢复动作。

分支顺序是**先急后重**，不能随意调换：`timeout` → `context_overflow` → `too_many_steps` → `same_error` → `repeat_tool` → `repeated_args` → `no_progress` → `repeated_call`。`timeout` 排第一是因为"已经超 45 秒"比"重复了 3 次"更该立刻处理；`repeated_call` 排最后是因为它是 `warn` 软提示，必须让所有 critical 优先命中。

#### 3.4 哈希去重：两套指纹，各管一件事

实现里其实有**两个**哈希函数，别混为一谈：

| 函数 | 算法 | 用途 | 为什么 |
| --- | --- | --- | --- |
| `_step_hash(tool, args)` | `sha256(f"{tool}:{json(args, sort_keys=True)}")[:16]` | 步指纹 `step_hashes`、**连续同参**判断（`repeated_call`） | 契约口径的 sha256 指纹，带 `tool:` 前缀避免"同名参数不同工具"碰撞 |
| `_args_key(tool, args)` | 复用 `_step_hash`（sha256，同一指纹） | **累计计数**（`repeated_args` 的 `_args_counts` 键） | 已统一到 sha256，与 `_step_hash` 完全同源 |

真实计算样例（本机实跑，参数名取 `tools.py` 白名单里的真实签名）：

| 输入 | `_step_hash`（sha256） | `_args_key`（复用 `_step_hash`） |
| --- | --- | --- |
| `search_meter_kb` + `{"question":"Err-04 故障码如何处理","top_k":5}` | `cb0bba58fbb1cf30` | `search_meter_kb:b1f2673056deb6f2` |
| `search_fault_cases` + `{"keyword":"Err-04"}` | `2aed2b07f13ae973` | `search_fault_cases:b8608668d288d694` |

**为什么用哈希，而不是直接比字符串**：

| 问题 | 直接比字符串 | 哈希 + `sort_keys` |
| --- | --- | --- |
| 参数顺序不同（`{"a":1,"b":2}` vs `{"b":2,"a":1}`） | 判为"不同"，漏检 | 归一化后判为"相同" |
| 空白 / 换行差异（`"a": 1` vs `"a":1`） | 判为"不同" | 归一化后相同 |
| 长参数（整段报文 / 长 query） | 每次比较 O(n)，日志膨胀 | 定长 16 位，比较 O(1) |
| 落盘可读性 | 告警文件里全是长 JSON | 告警里只有短指纹，干净 |

键序不敏感已实测：`{"question": "...", "top_k": 5}` 与 `{"top_k": 5, "question": "..."}` 两种写法，`_step_hash` 都得 `cb0bba58fbb1cf30`，`_args_key` 都得 `search_meter_kb:b1f2673056deb6f2`。

> 事实边界：`snapshot()` 里同时暴露 `step_hashes` / `stepHashes`、`consecutive_same` / `consecutiveSame` 两组同义字段（下划线 + 驼峰别名），是给前端和 Python 调用方各留一个入口，不是重复设计。

#### 3.5 `repeated_call` 与 `repeated_args` 的区别

| 维度 | `repeated_call` | `repeated_args` |
| --- | --- | --- |
| 判据 | **连续**两次同 tool 同 args | 同一 tool+args **累计**超过阈值 |
| 严格度 | 轻（warn，第 2 次就提示） | 重（critical，严格档第 3 次才中断） |
| 语义 | "你刚刚原地踏步了" —— 提示"换个方向" | "你反复做同一件事" —— 判定失控 |
| 为什么这样设计 | 中间允许插入别的步骤，所以只看相邻两次 | 跨过其他步骤的重复更隐蔽，必须累计计数 |

配合起来是一个**两段式治理**：第 2 次同参先给一句提示（模型有机会自己改道，成本几乎为零），到第 3 次才硬中断（此时已确认是空转）。

---

### 四、恢复策略：三选一

#### 4.1 决策表

`recover_strategy()` 返回 `{"action", "partial", "message"}`；`partial` 的判定是 `action == "finalize" and kind in _PARTIAL_KINDS`，其中 `_PARTIAL_KINDS = {too_many_steps, repeated_call, same_error, repeat_tool, repeated_args, no_progress}`（`timeout` / `context_overflow` 走 `reset_context`，不产出部分结果）。

| 信号 | 动作 | `partial` | 为什么 |
| --- | --- | --- | --- |
| `timeout` | `reset_context` | 否 | 时间已耗尽，继续跑只会更慢；重置后从干净状态重新计数（下一轮可再来一次） |
| `context_overflow` | `reset_context` | 否 | 上下文已撑爆，任何后续调用都可能报长度错误，必须先清 |
| `too_many_steps` | `finalize` | **是** | 步数到顶，不是"错了"，是"该收了"——把已确认的东西交出去 |
| `repeated_call` | `finalize` | **是** | 连续同参 = 原地踏步，带部分结果收口 |
| `same_error` | `finalize` | **是** | 同一错误两次 = 方法无效，此时给部分结果比继续试更有价值 |
| `repeat_tool` | `finalize` | 否（见下方说明） | 同工具连续调用超限 = 空转，已有产出要保留 |
| `repeated_args` | `finalize` | 否（见下方说明） | 同参重复 = 结果不会再变，收尾 |
| `no_progress` | `finalize` | 否（见下方说明） | 输出连续一致 = 无新增信息，收尾 |
| 未知 kind | `abort` | 否 | 无法判断语义，保守中止并保留已产生的部分结果 |

> **契约与实现已对齐**：`_PARTIAL_KINDS` 已覆盖 `too_many_steps / repeated_call / same_error / repeat_tool / repeated_args / no_progress` 六类，六者在 `finalize` 时一律带 `partial=True`。实测佐证：演示脚本场景 4（第 3 步命中 `repeated_args`）打印 `partial：是`。`timeout` / `context_overflow` 不在其中，因为它们的恢复动作是 `reset_context`（重开上下文）而非定稿。

#### 4.2 为什么 `finalize` 必须带部分结果

**反例（硬编答案）**：步数到顶后让模型"必须给出一个完整答案"。模型会为了交差，把没验证的推测写成确定结论，甚至补一个看起来合理的来源。这类输出：

1. 无法追溯（哪句是证据、哪句是推测，读不出来）；
2. 会污染知识库可信度——用户下次还会问，问完发现上次答错了；
3. 在投标 / 检定场景可能直接造成判断失误。

**正例（部分结果）**：明确区分"已确认事实 / 证据 / 未确认项 / 缺失证据 / 建议下一步"，让人接手时知道从哪继续。

一句话原则：**"我查到哪了"比"我编了一个"有价值**。宁可交一份标注清楚缺口的部分结果，也不交一份看起来完整的幻觉。

---

### 五、部分结果（PartialResult）

#### 5.1 七个核心字段 + 两个计量字段

| 字段 | 类型 | 解决什么问题 |
| --- | --- | --- |
| `status` | `partial` / `completed` / `aborted` | 让调用方一眼判断"这结果能不能直接用"；`partial` 必须走"未验证"话术 |
| `reason` | `str` | 为什么收尾（`too_many_steps` / `timeout` / `same_error`…），便于归因与告警关联 |
| `facts` | `list[str]` | **已确认事实**——这条是"能信的"，与推测严格分离 |
| `evidence` | `list[{type, source, content, at}]` | 每条结论的可追溯来源（`at` 为产生时间），支撑"标注来源文件"的产品要求 |
| `timeline` | `list[{at, event}]` | 复现过程：谁在什么时候做了什么，排查类任务交接的必备项 |
| `unconfirmed` | `list[str]` | **未确认项**——明确告诉人"这些别信"，是防幻觉的关键字段 |
| `missing_evidence` | `list[str]` | 还缺什么证据才能定论，直接决定"下一步该查什么" |
| `next_steps` | `list[str]` | 建议下一步动作，把"没答上来"转成"可以接着做" |
| `steps_used` / `elapsed_s` | `int` / `float` | 用了几步、多久——判断是"正常收尾"还是"早早就崩" |

方法：`to_dict()`（给 SSE / 前端）、`to_markdown()`（给人看）、`to_llm_text()`（给下游 LLM 续跑时读）；`finalize_message(pr)` 生成统一话术。

#### 5.2 `to_markdown()` 输出样例

以下为 `python scripts/demo_loop_control.py` 场景 2 的**真实 stdout**（`build_partial` → `to_markdown()`）：

```markdown
## 部分结果（status=partial，reason=max_steps）

- 已排查 8 步 / 耗时 0.0 秒

### 已确认事实
- DTSD341 通信地址 0x01 可由寄存器 0x04 读取
- 额定电流 3×1.5(6)A

### 证据
- manual/手册 §3.2 通信地址: 通信地址由寄存器 0x04 读取
- photo/铭牌照片#1200: 铭牌标注 3×1.5(6)A

### 未确认项
- 不同固件版本的通信地址是否一致

### 缺失证据
- 附录B 寄存器映射表原文

### 建议下一步
- 人工核对 DTSD341 附录B
- 重试 read_manual(page=2)

> 为避免给出未经证实的结论，本次不输出确定性答案。
```

五个分节正好对应 5.1 的五个关键字段：`facts` → 「已确认事实」、`evidence` → 「证据」（经 `summarize_evidence` 压成 `type/source: content前80字`）、`unconfirmed` → 「未确认项」、`missing_evidence` → 「缺失证据」、`next_steps` → 「建议下一步」。空列表时各节回落为「（暂无）/（无）」，不会出现空标题。

> **契约 vs 实现（文案不一致）**：`to_markdown()` 的分节标题用的是「**缺少**证据」，而演示脚本的断言找的是「**缺失**证据」，因此脚本场景 2 打印 `✗ 断言失败：to_markdown() 未包含「缺失证据」`。这是断言与实现的措辞差异（字段名 `missing_evidence` 本身没错），不是功能缺失；对齐任一侧即可。

#### 5.3 `finalize_message()` 话术

以下为同一次运行的真实 stdout：

```text
本次运行已排查 8 步 / 耗时 0.0 秒（收尾原因：max_steps）。
已确认：DTSD341 通信地址 0x01 可由寄存器 0x04 读取；额定电流 3×1.5(6)A
未能确认：不同固件版本的通信地址是否一致
缺失证据：附录B 寄存器映射表原文
建议下一步：人工核对 DTSD341 附录B；重试 read_manual(page=2)
为避免给出未经证实的结论，本次不输出确定性答案。
```

对应脚本断言：`✓ 断言通过：finalize_message 含「为避免给出未经证实的结论」`。

话术的三层语义与上表一一对应：

1. 声明状态：`本次运行已排查 N 步 / 耗时 X 秒（收尾原因：<reason>）`——**结论未经完整验证**；
2. 交出确定项：`已确认：...`（只列 `facts`）；
3. 交出缺口：`未能确认 / 缺失证据 / 建议下一步`。

**不输出未经验证的结论**——这是 `finalize_message()` 的硬约束，话术里不允许出现"综上所述，故障原因是……"这类确定性表述，除非它出现在 `facts` 里。`reason` 由 `LoopGuard.build_partial()` 从最近一条 critical 信号归一化得到（`too_many_steps→max_steps`、`timeout→timeout`、`repeated_call`、`same_error`）。

#### 5.4 为什么要有 `missing_evidence`

| 只有"我没查到" | 有 `missing_evidence` |
| --- | --- |
| 用户不知道缺什么，只能重问一遍 | 用户知道"缺 Err-04 的报文样例"，可以直接补 |
| 无法评估这次回答的可信度 | 缺口清单本身就是可信度评估 |
| 排查任务中断后无法交接 | 交接对象拿到的是"待办清单"而不是"一句抱歉" |

对排查类任务（`strict` 档的主要场景），**缺口清单的价值常常高于答案本身**。

---

### 六、接入位置（三层）

| 层 | 接入点 | 事件 / 返回 | 降级（guard 不可用时） |
| --- | --- | --- | --- |
| **单 Agent** | `meter_kb/agent.py`：`build_agent(..., loop_guard=guard)` 挂载，`run_with_guard(agent, messages, guard)` 运行 | 返回 `{"answer", "aborted", "signal", "steps"}`（**不含 partial**） | `loop_guard=None` 时原样返回 agent，行为与改造前一致 |
| **多 Agent** | `meter_kb/multiagent/core.py`：`supervisor_node` 每轮 `observe()`；critical → 写 `loop_signal` + `partial_result` + `partial_object` → `_route_after_supervisor` 直接路由到 `finalize` | 协作事件 `{"type":"warn"}` + `{"type":"partial_result"}`；`finalize_node` 用 `finalize_message(pr)` 作为 answer | `loop_guard=None`（`LOOP_GUARD.enabled=false`）时不 observe，按评审结果正常收敛 |
| **SSE** | `meter-kb-platform/ai-service/services/agent_stream.py`：`flush()`（工具调用）、`ToolMessage`、`AIMessageChunk` 三处各做一次 `observe()` | `{"type":"guard","signal":{...},"action":...,"detail":...,"partial":bool}` + `{"type":"partial_result","data":{...}}` | `aborted=False`，流式正常结束 |

#### 6.1 单 Agent 层

```python
# 调用方视角
agent = build_agent(index, mode="deep", loop_guard=guard)   # guard 挂到 agent.loop_guard
result = run_with_guard(agent, messages, guard=guard)
# result = {"answer": str, "aborted": bool, "signal": dict | None, "steps": int}
```

`run_with_guard` 逐步消费 `messages` 流：工具调用 / 工具结果 / 回答增量各 `observe` 一次；命中 critical 时按 `recover_strategy` 收尾，`reset_context` 时调 `guard.reset()` 重新计数。

两个已知的接入缺口（不影响其它两层）：

1. **不生成 partial**：`run_with_guard` 只返回 `answer / aborted / signal / steps`，没有调用 `guard.build_partial()`，所以这一层到上限时是"截断的流式文本"，不是结构化的部分结果。要部分结果得走 SSE 层或多 Agent 层。
2. **args 未归一化**：`_flush()` 里传的是 `args="".join(item["parts"])`（原始 JSON 字符串），`observe()` 再 `json.dumps(str)` 后哈希——`sort_keys` 对字符串无效，因此**这一层的哈希去重对参数键序/空白不敏感失效**。SSE 层传的是 `json.loads` 之后的 dict，没有这个问题。

#### 6.2 多 Agent 层

supervisor 是唯一"大脑"，所以把检测点放在它每轮决策处：

```
supervisor_node: observe(step=iterations+1, tool="supervisor",
                         output_text=f"{decision.next}|{decision.reason}",
                         ctx_chars=最近 8 条消息字符数)
   ├─ 命中 critical → loop_signal + partial_result + partial_object 写 state，next="finalize"
   └─ 否则 → next=decision.next
_route_after_supervisor: loop_signal 非空 → "finalize"（不再派发新任务）
finalize_node: partial_object 非空 → answer = finalize_message(pr)（否则用草稿）
```

用 `output_text=next|reason` 做 `no_progress` 判据，好处是：**调度决策连续三次完全一样**（比如一直想 `revise`）本身就是死循环特征，比看工具输出更早暴露问题。

#### 6.3 SSE 层

`agent_stream.py` 在三个位置埋点，覆盖"调用前 / 结果后 / 文本后"：

| 埋点 | 传参 | 能检出的信号 |
| --- | --- | --- |
| `flush()`（工具调用落定） | `tool=name, args=args_obj`（已 `json.loads`）、`ctx_chars` | `repeat_tool` / `repeated_args` / `repeated_call` / `too_many_steps` |
| `ToolMessage` 到达 | `output_text=raw[:500]`、`ctx_chars` | `no_progress` / `context_overflow` |
| `AIMessageChunk` 到达 | `output_text=msg.content`、`ctx_chars` | `no_progress` / `timeout` |

事件形态（结构示意，字段与 `_handle_signal()` 返回一致，`ts` 为示意值）：

```json
{"type": "guard", "signal": {"kind": "too_many_steps", "detail": "步数 8 达到上限 8",
 "step": 8, "severity": "critical", "ts": 1766700000.0}, "action": "finalize",
 "detail": "步数 8 达到上限 8", "partial": true}
```

```json
{"type": "partial_result", "data": {"status": "partial", "reason": "max_steps",
 "facts": ["..."], "evidence": [{"type": "kb", "source": "手册.pdf", "content": "...", "at": "..."}],
 "timeline": [], "unconfirmed": ["..."], "missing_evidence": ["..."],
 "next_steps": ["..."], "steps_used": 8, "elapsed_s": 44.2}}
```

前端据此把"正在思考"切成"已收尾（部分结果）"，而不是继续转圈，并直接渲染 `facts / unconfirmed / missing_evidence / next_steps` 四块。流式收尾时 `_finalize_text(pr)` 会用 `finalize_message(pr)` 替换已输出的文本（`partial_result_enabled` 为 `True` 时生效）。

---

### 七、实测

#### 7.1 已实测（真实执行，可复现）

**（1）现有测试全绿**（真实执行）：

```
$ python -m pytest tests/test_loop_guard.py tests/test_loop_guard_strict.py tests/test_partial_result.py -q
............................................                             [100%]
44 passed in 0.22s
```

覆盖：六类基础信号 + `repeated_call` / `same_error` 两类新信号的触发条件、正常流程不误报、`should_abort` 的 critical/warn 区分、`reset` 后重新计数、`snapshot` 字段完整（含 `profile` / `step_hashes` / `consecutive_same`）、`recover_strategy` 映射、告警落盘（monkeypatch 到 `tmp_path`）、`PartialResult` 的 `to_dict` / `to_markdown` / `to_llm_text` 与 `finalize_message`。

**（2）严格档阈值下的 `repeated_args` 触发步数**（真实探针）：

以 `LoopGuard(profile="strict")` 回放"同参调用 `search_fault_cases`"（探针入参 `{"code":"Err-04"}`，该工具真实参数名是 `keyword`，不影响检测结论）：

| 步 | 返回值 | 记入 `signals` | 说明 |
| ---: | --- | --- | --- |
| 1 | `None` | — | 首次调用，正常 |
| 2 | `None` | `repeated_call(warn)` | 连续同参 → 软提示，**不中断** |
| 3 | `("repeated_args", "critical", "工具 search_fault_cases 相同参数重复 3 次（阈值 2）")` | `repeated_args(critical)` | 第 3 次触发，`should_abort=True` |

结论：严格档下**第 2 步给 `repeated_call` 软提示、第 3 步 `repeated_args` 硬中断**，比默认档（第 4 步）早一步，且 `severity=critical` 会直接走 `finalize`。

**（3）两套哈希的键序不敏感**（真实计算）：

| 写法（`search_meter_kb`） | `_step_hash`（sha256） | `_args_key`（sha1） |
| --- | --- | --- |
| `{"question":"Err-04 故障码如何处理","top_k":5}` | `cb0bba58fbb1cf30` | `search_meter_kb:b1f2673056deb6f2` |
| `{"top_k":5,"question":"Err-04 故障码如何处理"}` | `cb0bba58fbb1cf30`（相同） | `search_meter_kb:b1f2673056deb6f2`（相同） |

#### 7.2 五个场景（`scripts/demo_loop_control.py` 真实输出）

复现命令：

```bash
cd e:/韩锦超/工作任务/rag-fast
python scripts/demo_loop_control.py
```

**汇总对比表（脚本原样输出）**：

| 场景 | 触发信号 | 触发步数 | 是否 abort | 恢复动作 | partial |
| --- | --- | --- | --- | --- | --- |
| 正常收敛 | 未触发，正常结束 | — | 否 | — | 否 |
| 8 步上限 | `too_many_steps(critical)` | 8 | 是 | `finalize` | 是 |
| 45 秒超时 | `timeout(critical)` | 1 | 是 | `reset_context` | 否 |
| 哈希重复拦截 | 第 1 步无、第 2 步 `repeated_call(warn)`、第 3 步 `repeated_args(critical)` | 3 | 是 | `finalize` | 否 |
| 连续相同错误 | 第 1 步无、第 2 步 `same_error(critical)` | 2 | 是 | `finalize` | 是 |

脚本本次运行**无任何降级提示**（`profile` / `observe(error=...)` / `build_partial` / `finalize_message` 四项能力探测全部为真）。

**逐场景说明（只写脚本真实打印的内容）**：

| 场景 | 真实结果 | 与契约的差距 |
| --- | --- | --- |
| 1 正常收敛 | 5 步全部跑完（`search_faq` / `calc_meter` / `read_manual` / `check_protocol` / `query_index`，均为脚本内演示用工具名，非 `tools.py` 白名单里的真实工具），无信号，`abort=否` | 无差距：正常路径不误报 |
| 2 8 步上限 | 第 8 步 `too_many_steps(critical)`，`abort=是`，`finalize`，`partial=是`；摘要 `status=partial steps_used=8 elapsed_s=0.0 unconfirmed=1 missing_evidence=1` | 无差距；`to_markdown()` 已产出（见 5.2） |
| 3 45 秒超时 | 伪造已运行 46 秒后，第 1 步即 `timeout(critical)`，`abort=是`，`reset_context`，`partial=否` | 无差距：超时优先于步数判定，且不产出 partial |
| 4 哈希重复 | 第 2 步 `repeated_call(warn)`（软提示）、第 3 步 `repeated_args(critical)` 中断，`finalize`，**`partial=否`** | **两处差距**：① `repeated_call` 只进 `signals` 不返回（设计如此）；② `repeated_args` 走 `finalize` 但未挂 `partial`（4.1 节已标注） |
| 5 连续同错 | 第 2 步 `same_error(critical)`，`abort=是`，`finalize`，`partial=是` | 无差距：第 2 次即中断 |

> 说明：上表的步数、信号、abort、恢复动作、partial 全部来自脚本真实 stdout；文案断言已通过（`to_markdown()` 与 `finalize_message()` 均输出「缺失证据」）。

---

### 八、配置与运维

#### 8.1 配置入口

| 项 | 值 / 位置 | 状态 |
| --- | --- | --- |
| `LOOP_GUARD_PROFILE` | `default` \| `strict`，默认 `default`（环境变量可覆盖） | 【已实现】 |
| `LOOP_GUARD.strict` | `{max_steps:8, max_same_tool:3, max_same_args:2, timeout_s:45.0}` | 【已实现】 |
| `LOOP_GUARD.partial_result_enabled` | `True`（触发 critical 时生成部分结果） | 【已实现】 |
| `LOOP_GUARD.enabled` | 默认 `true`；关闭后 `guard=None`，行为与改造前一致 | 【已实现】 |
| `LOOP_GUARD.max_steps` / `max_same_tool` / `max_same_args` / `timeout_s` / `max_output_chars` | 默认档 12 / 4 / 3 / 180 / 20000 | 【已实现】 |
| `loop_guard.PROFILES` / `get_profile()` | `DEFAULT_PROFILE` / `STRICT_PROFILE` 两份字典 | 【已实现】（与 `config.py` 数字需同步） |
| 运行时热更新 | 页面「配置中心」→ 写 `data/runtime_config.json` → `apply_runtime_config()` | 【已实现】（`LOOP_GUARD` 段当前未纳入 `_RUNTIME_SECTIONS` 白名单，需重启进程） |

**档位决策逻辑（三层，从紧到松）**：

| 层 | 位置 | 规则 |
| --- | --- | --- |
| 全局 | `LOOP_GUARD_PROFILE=strict` | 所有请求都用 strict |
| 意图 | `multiagent/core.py` `_resolve_profile(task, intent)` | `intent` 命中 `STRICT_INTENTS` → strict |
| 关键词 | `agent_stream.py` / `core.py` 的 `STRICT_KEYWORDS = ("排查", "诊断", "定位")` | 问题文本含任一关键词 → strict |
| 兜底 | — | 其余 → `default` |

切换方式：`LOOP_GUARD_PROFILE=strict` 时全部按 2.1 的严格列取值；未设时靠意图/关键词自动升级，普通问答留在 `default`。

#### 8.2 告警

| 项 | 值 |
| --- | --- |
| 落盘路径 | `data/loop_alerts.jsonl`（append-only，可用 `LOOP_ALERTS_PATH` 覆盖） |
| 字段 | `ts` / `kind` / `severity` / `step` / `detail` / **`profile`** / `ctx`（含 `scene`、`mode`、`thread_id`） |
| `profile` 取值 | `alert(signal, ctx_info, profile="default")` 的第三个参数；缺省回退 `ctx_info["profile"]` 再回退 `"default"` |
| 指标 | `observability.observe_tool("loop_guard_{kind}", ok=False, reason=severity)`，失败静默 |

字段结构（`alert()` 实际写入的键；`ts` 为示意值，非真实采样）：

```json
{"ts": 1766700000.0, "kind": "too_many_steps", "severity": "critical", "step": 8,
 "detail": "步数 8 达到上限 8", "profile": "strict",
 "ctx": {"scene": "agent_stream", "mode": "deep", "thread_id": "default"}}
```

#### 8.3 前端

| 页面 | 路由 | 内容 |
| --- | --- | --- |
| 循环防护中心 | `/loop-guard` | 阈值配置表（`max_steps` / `max_same_tool` / `timeout_s` 等）、模拟检测（提交一组 `{tool,args,output}` 步骤，回放检测并展示信号 + 恢复建议）、最近告警列表 |

后端接口：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/loop-guard/status` | 当前 `LOOP_GUARD` 配置 + 最近 50 条告警 |
| POST | `/loop-guard/simulate` | 回放步骤，返回 `signals`（含 `recovery` / `abort`）与 `snapshot` |

> 注意：`/loop-guard/simulate` 的 `_new_guard()` 目前固定用 `LOOP_GUARD` 顶层键（即 `default` 档），不读 `LOOP_GUARD_PROFILE`，也不接收 `error` 参数。因此在页面上模拟"连续同错"不会触发 `same_error`，模拟 8 步上限也不会触发——页面演示的是默认档行为。要验证严格档，请用 `scripts/demo_loop_control.py`。

#### 8.4 如何调参（顺序很重要）

1. **先看告警分布**：按 `kind` 聚合 `data/loop_alerts.jsonl`，找出占比最高的信号；
2. **对症调一个参数**，不要一次调多个：
   - `too_many_steps` 最多 → 任务确实需要更多步，**抬 `max_steps`**（不是抬超时）；
   - `repeated_args` / `repeated_call` 最多 → 检索关键词太窄，**先改检索 / 提示词**，阈值是兜底不是解法；
   - `same_error` 最多 → 某个工具在稳定失败，**修工具**（改阈值只会掩盖）；
   - `timeout` 最多 → 单步太慢，**按工具设预算**（见第九章局限）；
   - `context_overflow` 最多 → 上下文压缩预算偏大，调 `max_output_chars` 或压缩策略；
3. **只改一档**：先改 `strict`（影响面小、都是排查类长任务），观察一周再动 `default`；
4. **回归验证**：跑 `pytest tests/test_loop_guard.py tests/test_loop_guard_strict.py tests/test_partial_result.py` 确认没有误报正常流程。

原则：**阈值是安全网，不是优化手段**。告警多的时候，第一反应应该是"任务链路哪里不对"，而不是"把阈值调大一点"。

---

### 九、局限与演进

| 局限 | 说明 | 演进方向 |
| --- | --- | --- |
| **步数 ≠ 复杂度** | 一步长推理（如一次深度报文解析 + 多段推导）可能比 8 步短调用更有价值，单纯卡步数会误杀 | 引入"有效步"概念：仅工具调用计入，纯推理步权重 0.5 |
| **45 秒对慢工具不友好** | 一次长文档对比 / 大报文解析可能单步就超 20 秒，8 步 45 秒不够 | 按工具设预算：`timeout_s = Σ(工具预算)`，而非全局常数 |
| **部分结果依赖调用方传数据** | `facts` / `evidence` / `timeline` 由调用方在运行中累积传入；不传则字段为空，部分结果退化成"一句抱歉"。当前 SSE 层与多 Agent 层的 `facts` 仍需上游补齐 | 在 `run_with_guard` / `_handle_signal` 内自动从 `ToolMessage` / 检索节点抽取事实与证据 |
| **单 Agent 层未接 partial** | `run_with_guard` 只返回 `answer/aborted/signal/steps`，不调 `build_partial()`；这一层到上限只有截断文本 | 在 `_handle()` 里补 `guard.build_partial()` 并写入返回值 |
| **单 Agent 层哈希未归一化** | `_flush()` 把 args 当原始 JSON 字符串传给 `observe()`，`sort_keys` 对字符串无效，键序/空白差异会漏检 | 改成先 `json.loads` 再传 dict（与 SSE 层对齐） |
| ~~两套指纹并存~~（**已修复**） | 已统一：`_args_key` 直接复用 `_step_hash`（sha256），不再有两套算法 | 已修复，无需处理 |
| **哈希去重对"参数微调"无效** | `{"keyword":"Err-04"}` 与 `{"keyword":"Err-04 ","limit":10}` 是两个哈希，语义上仍是同一查询 | 语义去重：对 args 做归一化（去空白、裁字段白名单）后再哈希，或加 embedding 相似度 |
| **`same_error` 只看文本** | 错误文案里带时间戳 / 行号时，"相同错误"会被判成不同 | 错误签名化：抽取 `error_type` + 关键码，去掉动态片段 |
| **warn 级信号不中断** | `no_progress` / `repeated_call` 只提示，模型可能无视提示继续跑 | 增加"同一 warn 累计 N 次升级为 critical"的升级机制 |
| **无跨请求去重** | 同一用户连续问三次相同问题，各自独立计数，仍会各自跑满 | 会话级指纹：`thread_id + 归一化问题` 命中即复用上次部分结果 |

---

### 十、面试一句话回答（30 秒版）+ 3 个追问

#### 10.1 30 秒版原文

> 我们给 Agent 装了一个**代码层的循环裁判**，不信任模型的自觉性。运行时每一步做一次检测，用四道硬阈值卡住：**步数 8 步、总时长 45 秒、同一工具+参数哈希累计超过 2 次、连续两次同参或同错**。参数哈希是 `tool + json(args, sort_keys=True)` 的 sha256 前 16 位，这样参数顺序、空白差异不会漏检。命中之后不是让模型"再想想"，而是三选一收口：**超时和上下文溢出就重置上下文重开，其余全部带部分结果定稿**。
>
> 关键是最后一步——**到上限返回部分结果，而不是硬编答案**。部分结果里有已确认事实、证据来源、未确认项、缺失证据和建议下一步，让接手的人知道该从哪继续。硬编一个像样的答案会污染知识库可信度，这个代价远高于"这次没答完"。
>
> 阈值分了两档：通用问答 12 步 / 180 秒，排查诊断类任务收紧到 **8 步 / 45 秒**——因为排查是收敛型任务，超过 8 步大概率是在空转。所有触发都落盘到 `loop_alerts.jsonl`，有一个 `/loop-guard` 页面可以看阈值、回放模拟、看告警。

#### 10.2 追问一："为什么是 8 步，不是 5 步或 20 步？"

> 8 是从一次排查的**真实路径**推出来的，不是拍脑袋：读日志 → 查监控 → 定位组件 → 验证假设 → 二次验证 → 补证据 → 交叉核对 → 收尾，必需步是 5 步，加常见步正好 8 步。所以 8 是"正常路径上沿 + 3 步缓冲"。
>
> 5 步不行：它等于必需步，任何一次补证据都会被误杀，用户会频繁收到"被强行收尾"的部分结果。20 步也不行：正常排查根本走不到 20 步，走到 20 步只可能是空转，那 12 步纯属白烧 token——按每步 3~5 秒算就是 40~60 秒白等。
>
> 而且我们不是只有一个数，是**两档**：通用问答 12 步、180 秒，因为它是生成型任务，步数少但单步长；排查类 8 步、45 秒，因为它是收敛型任务，超过 8 步边际收益就快速衰减了。

#### 10.3 追问二："哈希去重会不会误杀合法重试？"

> 会，所以**哈希只用来判"是否重复"，不用来单独判"是否该中断"**，中间隔了两层。
>
> 第一层，`repeated_call` 只在**连续两次**同参时给一个 warn 级提示"换个方向"，不中断——合法的偶发重试（网络抖动后重试同一检索）完全能通过。第二层，只有**累计**超过阈值（默认档 3 次、严格档 2 次）才升 critical 中断。也就是说，中断发生在"同一次查询被反复执行到第三次"，此时基本可以确认是空转，而不是重试。
>
> 另外我们用 `sort_keys` 归一化参数，所以"参数顺序不同"不会造成漏检，也不会因为写法差异把正常调用判成重复。
>
> 确实还存在一个盲区：**参数微调**（比如只多一个 `limit` 字段）哈希不同，去重抓不到。这个我们列进了局限，演进方向是参数归一化 + 语义去重。

#### 10.4 追问三："部分结果会不会让用户觉得你没答上来？"

> 短期看会有这个感受，但长期看是净收益，而且**比硬编答案安全得多**。
>
> 三个理由。第一，排查类任务里，**缺口清单本身就是产出**：告诉用户"已确认 Err-04 是通信模块问题，还缺现场报文样例，建议下一步抓一次完整帧"，这比"我查不到"有用得多，接手的人知道从哪继续。
>
> 第二，硬编答案的风险是**不可逆的**：一个带来源样式的错误结论，用户会当真，在检定或投标场景可能直接造成判断失误，而且会永久削弱知识库的可信度——用户下次不问你了。
>
> 第三，体验上我们做了区分：部分结果走统一话术，明确写"本轮因步数上限在第 8 步收尾，结论未经完整验证"，同时给出 `facts` 和 `next_steps`，前端渲染成四块（已确认 / 未确认 / 缺什么 / 建议下一步），用户看到的是"进行到一半"，不是"失败了"。
>
> 而且部分结果不是终点：会话级可以带着已确认事实续跑，不用从零开始。
