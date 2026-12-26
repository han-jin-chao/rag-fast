# AGENT_FAILURE.md · Agent 失败处理（三层容错）设计

> 适用项目：项目 A「智衡 KnowledgeCore」电表垂直知识库 RAG 平台
> 代码契约：`meter_kb/multiagent/core.py`（状态机与各业务节点）、`meter_kb/multiagent/failure.py`（失败分类 / 重试策略 / 成本核算 / 决策）、`meter_kb/config.py` 的 `AGENT_FAILURE` 段
> 回答问题：**「某个 Agent 失败了怎么办？」**
> 事实边界：本文所有数字均来自仓库内可运行代码与实测输出——`meter_kb/multiagent/failure.py`、`meter_kb/multiagent/core.py`、`scripts/demo_agent_failure.py`、`tests/test_failure.py`（29 例）、`tests/test_multiagent_failure.py`（18 例）均已落盘；`python -m pytest tests/ -q` 实测 **362 passed**，`python scripts/demo_agent_failure.py` 的 6 个场景输出见 §7。行号取自当前代码（`core.py` 2026-12 版），可直接核对。

**一句话结论**：不指望模型自己"停下"，也不指望一个 `try-except` 兜住全程——失败处理分三层：**节点级 `node_guard` 把异常变成 state 里的一条 `FailureRecord`（不抛、不崩图）→ Supervisor 用 `decide_failure_action` 决策重试 / 跳过 / 终止（可恢复且未超 2 次重试 → retry；2 次仍败 → skip，用已有信息降级出报告；不可恢复 / 超迭代 / 超成本 → terminate）→ 全局 `max_iterations=10` + `cost_limit=0.5 元` 兜底，任何原因都能强制停下。**

---

## 一、问题定义

### 1.1 Agent 失败的四种形态

| 形态 | 现象 | 典型来源 | 如果不管会怎样 |
| --- | --- | --- | --- |
| **单节点异常** | 某个 Agent 节点抛异常，整张 LangGraph 图直接中断 | 检索库连不上、LLM 返回非法结构、`KeyError` 取 state 字段 | 用户看到 traceback，前面 3 个节点已经花掉的 token 全部白费 |
| **依赖超时** | 外部依赖（检索 / 联网 / 模型）长时间无响应 | SearXNG 15s 超时、LLM 60s 超时 | 请求挂住，前端一直转圈，网关先掐断连接 |
| **不可恢复错误** | 参数错误、鉴权失败、资源不存在 | 4xx / 401 / 403 / 404 | 重试 100 次也不会成功，纯粹烧钱 |
| **无限重试** | 失败后不断"再试一次"，没有预算概念 | 缺少重试上限、缺少迭代上限、缺少成本上限 | 单次请求成本线性甚至指数上涨，直到被打爆 |

四种形态对应四类"必须由代码决定、不能交给模型决定"的问题：**异常要被捕获、超时要被识别、不可恢复要立即停、重试必须有预算**。

### 1.2 为什么不能"一个 try-catch 包全程"

把整张图包在一个 `try-except` 里，看起来最省事，实际上把失败处理变成了"全有或全无"：

| 维度 | 一个 try-catch 包全程 | 三层分工 |
| --- | --- | --- |
| 失败定位 | 只知道"跑挂了"，不知道是哪个 Agent、第几次、什么类型 | `FailureRecord.agent / error_type / attempt` 精确定位 |
| 恢复动作 | 只能整体失败或整体重来 | 可按 Agent 定向重试（`target_agent`）、可按阶段跳过（`skip → write`） |
| 降级产出 | 无（要么成功要么报错） | 有（跳过研究阶段，用已有证据出报告） |
| 可观测 | 一行 traceback，无法统计 | `state["errors"]` 是结构化列表，可按类型聚合 |
| 成本可控 | 重来一次 = 全部 LLM 调用再花一遍 | 每次调度都过 `cost_tracker.exceeded()` |

一句话：**包全程的 try-catch 只回答了"有没有出错"，没回答"哪出错、能不能救、救几次"**——而后三个才是 Agent 编排真正要决策的事。

### 1.3 为什么不能只靠模型自觉

在提示词里写"检索失败就换个方式再试、不要一直重试"只能降低概率，不能消除风险：

| 维度 | 提示词软约束 | 代码硬约束 |
| --- | --- | --- |
| 能不能感知异常 | **感知不到**——节点抛异常时模型根本不会被调用，异常在代码层就断了 | `node_guard` 在代码层捕获，转成 state 里的结构化记录 |
| 计数器 | 模型没有"我已重试 2 次"的可靠记忆（上下文可能被压缩 / 截断） | `RetryPolicy` 用整数计数，`attempt > max_retries` 即拒 |
| 成本 | 模型不知道一次运行已经花了多少钱 | `CostTracker` 累计，超 0.5 元强制 terminate |
| 换模型 / 换温度 | 立刻失效 | 与模型无关，阈值在 `AGENT_FAILURE` 一处可查可调 |

**结论**：提示词负责"正常情况下的好行为"，代码负责"异常情况下的不失控、不白烧钱"。

---

## 二、三层错误处理（核心）

### 2.1 三层架构图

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

### 2.2 三层职责与实现位置

| 层 | 职责 | 实现位置 | 输入 | 输出 | 失败时行为 |
| --- | --- | --- | --- | --- | --- |
| **L1 节点级** | 把异常变成数据，保证单节点失败不崩整图 | `meter_kb/multiagent/failure.py` 的 `node_guard`；接入点 `core.py` 的 `build_graph`（L633）在注册 `research`(L290) / `write`(L364) / `review`(L388) / `revise`(L563) 四个节点时包裹 | 原节点函数 `fn(state)` | `{"errors": [...], "next": "supervisor", "last_error": {...}}` | 不抛出；图继续，路由回 supervisor |
| **L2 调度级** | 决定"这个失败该怎么办" | `failure.py` 的 `classify_failure` / `RetryPolicy` / `CostTracker` / `decide_failure_action`；接入点 `core.py` 的 `supervisor_node`(L423) | `FailureRecord` + 重试策略 + 迭代数 + 成本表 | `{"action", "reason", "next", "target_agent"}` | 重试 / 跳过 / 终止，三选一 |
| **L3 全局级** | 兜底，任何原因都必须能停 | `config.py` 的 `AGENT_FAILURE`(L386) + `core.py` 的 `supervisor_node`(L423) 开头两道兜底、`_route_after_supervisor`(L603) | `iterations`、`cost_tracker.total` | `action="terminate"` + `termination_reason` | 强制 `finalize`，输出已完成部分 |

### 2.3 三层覆盖范围对照

| 层 | 机制 | 代码位置 | 覆盖范围 | 不覆盖什么 |
| --- | --- | --- | --- | --- |
| L1 | `node_guard(agent_name)` 装饰器 | `failure.py`(L184)，`core.py` `build_graph`(L633) 注册时包裹 | 4 个业务节点的**所有未捕获异常**（含 LLM 调用、检索、状态字段访问） | 不覆盖 supervisor 自身异常（由 `supervisor_node` 的 try/except 单独处理：记一次 `observe(error=)` 后重新抛出） |
| L2 | `decide_failure_action(...)` 决策 | `failure.py`(L280)，`supervisor_node`(L423) 消费 | 所有写入 `state["errors"]` 的失败 | 不覆盖"模型返回了但质量差"（那是 `reviewer` + `revise` 的职责，见 `LOOP_CONTROL.md`） |
| L3 | `max_iterations` / `cost_limit` | `config.py` `AGENT_FAILURE`(L386)、`supervisor_node`(L423) 两道前置判断、`_route_after_supervisor`(L603) | 迭代失控、成本失控、以及 L2 决策本身失效 | 不覆盖"单节点卡死"（那是 `LoopGuard` 的 `timeout_s`，见 `LOOP_CONTROL.md`） |

> 注：`researcher_node`（L290）内部已经用 `asyncio.gather(..., return_exceptions=True)`（L304-307）把知识库 / 联网两个子调用的异常降级为 `_emit("error"/"warn")` + 空列表，属于**节点内的局部降级**；`node_guard` 兜的是这一层没兜住的（例如 LLM 调用、`state` 字段缺失、`rerank_documents` 抛错）。

---

## 三、第一层：节点级 try-catch

### 3.1 `node_guard` 装饰器原理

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

### 3.2 `FailureRecord` 字段表

| 字段 | 类型 | 含义 | 示例 |
| --- | --- | --- | --- |
| `agent` | `str` | 失败节点名（`research` / `write` / `review` / `revise`） | `"research"` |
| `error_type` | `str` | 8 类错误之一（见 §4.2） | `"timeout"` |
| `message` | `str` | 原始异常消息，截断到 300 字 | `"search api timeout"` |
| `attempt` | `int` | 该 Agent 本轮第几次尝试（1 起，由 `RetryPolicy.next_attempt` 递增） | `1` |
| `at` | `str` | 失败时间（ISO 秒级字符串，便于 JSON 序列化与前端展示） | `"2026-12-26T15:04:05"` |
| `recoverable` | `bool` | 是否可恢复（由 `error_type` 推导，见 §4.2） | `True` |
| `action` | `str` | 默认 `"retry"`；Supervisor 决策后由展示层回填 `retry` / `skip` / `terminate` | `"retry"` |

### 3.3 为什么写 state 而不是 log

| 对比项 | 写 `logging` | 写 `state["errors"]` |
| --- | --- | --- |
| supervisor 能否看见 | ❌ 日志在进程外，图内不可读 | ✅ 下一轮 `supervisor_node` 直接读 `state["errors"]` |
| 能否驱动决策 | ❌ 只能事后人工查 | ✅ `decide_failure_action` 直接消费 |
| 能否进最终输出 | ❌ 用户看不到 | ✅ 可拼进 `build_failure_summary`，随报告一起返回 |
| 能否统计 | 要另外解析日志文件 | 直接 `Counter(r["error_type"] for r in errors)` |

**一句话**：日志是给**人**看的，`state` 是给**调度者**看的。失败处理要自动化，就必须写 state。

### 3.4 使用方式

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

## 四、第二层：Supervisor 决策

### 4.1 决策表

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

### 4.2 八类错误分类表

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

### 4.3 重试上限为什么是 2

| 次数 | 含义 | 说明 |
| ---: | --- | --- |
| 第 1 次失败 | 可能是偶发抖动 | 值得重试（`attempts=1 ≤ 2`） |
| 第 2 次失败 | 仍可能是短时抖动 | 再给一次机会（`attempts=2 ≤ 2`） |
| 第 3 次失败 | **大概率是系统性问题** | 同一入参连续 3 次失败，基本可判定"不是抖动"——要么上游持续故障，要么参数本身有问题。此时再重试只是把同样的钱再花一遍，且把用户等待时间再拉长一截 |

即：**2 次重试 = 3 次执行**（首次 + 2 次重试）。第 3 次仍失败 → `skip`，用已有信息降级产出，而不是继续烧。

> 口径说明：`RetryPolicy.can_retry(agent)` 的实现是 `attempts(agent) <= max_retries`，其中 `attempts` 由 `node_guard` 在**每次失败时** `next_attempt()` 累加。`max_retries=2` 因此对应 3 次尝试，而不是 2 次。`tests/test_failure.py::test_decide_failure_action_retry_twice_before_skip` 直接断言 `["retry", "retry", "skip"]`。

### 4.4 跳过（skip）的语义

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

### 4.5 给 Supervisor 的失败上下文文本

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

## 五、第三层：全局兜底

### 5.1 `max_iterations = 10` 的推导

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

### 5.2 `cost_limit = 0.5 元` 的推导

| 项 | 值 | 说明 |
| --- | ---: | --- |
| 一次正常多 Agent 运行的 LLM 调用次数 | **5~8 次** | supervisor 3~4 次 + writer 1 次 + reviewer 1~2 次（含 revise 则更多） |
| 单次调用成本 | **0.08~0.1 元** | Qwen2.5-72B 级别，输入 2k~6k token + 输出 0.5k~1k token |
| 5 次 × 0.1 元 | **0.5 元** | 取"典型一轮"作为兜底线 |
| 8 次 × 0.1 元 | 0.8 元 | 含返工的上沿；超过 0.5 元说明已经在返工 / 重试，值得提醒 |

即：**0.5 元 ≈ 一次"正常完成、没有返工没有重试"的完整运行成本**。超过它，说明这一轮已经比预期多跑了至少 5 次调用，此时强制终止并把已完成部分交出去，比继续烧更合理。

### 5.3 成本累计方式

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

### 5.4 终止时的输出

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

关键原则：**终止不等于清空**。已经拿到的 `research` / `evidence` / `draft` 一律保留并输出，只是明确标注"未完成的部分是什么"。这与 `LOOP_CONTROL.md` 里"到上限返回部分结果，而不是硬编一个像样的答案"是同一条原则。

---

## 六、真实案例复盘：搜索 API 超时

### 6.1 时间线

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

### 6.2 演示脚本的真实输出

`scripts/demo_agent_failure.py` 场景 2（连续失败 3 次）实测输出：

```
【场景 2】重试 2 次仍失败（重试耗尽降级）
  触发方式：同一 research 节点连续失败 3 次（TimeoutError）
  失败记录：research 节点 · timeout · 连续失败 3 次
  Supervisor 决策：第1次 retry → 第2次 retry → 第3次 skip（第 3 次触发 skip）
  最终动作：skip → next=write（用已有信息出报告）
```

**这段输出证明的是"决策链"**：1 次首跑 + 2 次重试 → 第 3 次失败转 `skip`，并把 `degraded=True` 交给写作节点。

**它没有证明什么（诚实标注）**：脚本用本地构造的 `TimeoutError`，不调用真实 LLM / SearXNG，所以不会真的生成那份"信息有限"的报告正文——报告正文依赖模型调用，而当前环境的外部 LLM 额度不可用。报告侧的可验证部分是：

| 验证点 | 验证方式 | 结果 |
| --- | --- | --- |
| `skip` 必写 `degraded=True` | `test_supervisor_skip_marks_degraded` | 通过 |
| `degraded` 时写作提示词追加"信息有限"要求 | `writer_node` 代码（L364-378） | 已落盘，需 LLM 才能端到端验证 |
| 定稿兜底：没标注就强制前置 | `test_finalize_node_marks_limited_info_when_degraded` | 通过 |
| 已标注则不重复 | `test_finalize_node_degraded_no_duplicate_marker` | 通过 |

### 6.3 如果没有三层处理会怎样

| 场景 | 没有三层处理 | 有三层处理 |
| --- | --- | --- |
| 搜索超时 | `researcher_node` 抛出 → LangGraph 中断 → 整个请求失败 | 图继续，控制权回 supervisor |
| 第 2 次超时 | 用户看到 `TimeoutError: searxng timeout after 15s` 的 traceback | supervisor 决策 skip，继续往下走 |
| 最终产出 | 无（前两次 LLM 调用的钱白花） | 一份标注了"信息有限"的报告 |
| 成本 | 不可控（如果外面套了 while 重试） | 最多 3 次执行 + 0.5 元上限 |

**核心差异**：三层处理把"外部依赖挂了"这件事，从**用户可见的故障**降级成了**报告里的一句话标注**。这才是"体验好很多"的真正含义——不是不失败，而是失败得可预期、可解释、有产出。

---

## 七、实测

### 7.1 六个场景（实测输出）

运行 `python scripts/demo_agent_failure.py`，6 个场景逐条真跑 `failure.py` 的真实实现（输出开头会打印 `[契约模式] 检测到 meter_kb.multiagent.failure，使用真实契约实现`）：

| # | 场景 | 注入的失败 | 决策链（实测） | 最终动作 |
| ---: | --- | --- | --- | --- |
| 1 | 搜索 API 超时 | `TimeoutError("search api timeout")`，第 1 次尝试 | `action=retry · next=research`，reason=`可恢复错误（timeout），第 1 次尝试` | 重试同一节点 |
| 2 | 重试 2 次仍失败 | 同一节点连续失败 3 次 | `第1次 retry → 第2次 retry → 第3次 skip` | `skip → write`，`degraded=True` |
| 3 | 不可恢复错误 | `Exception("400 bad request: invalid param")` | `classify_failure → ("bad_request", False)`；`action=terminate`，reason=`不可恢复错误：bad_request` | `terminate → finalize` |
| 4 | 轮次兜底 | `iterations=10`、`max_iterations=10` | `action=terminate`，reason=`达到最大轮次（10/10）` | `terminate → finalize` |
| 5 | 成本兜底 | `CostTracker(0.5)` 累加到 `0.60` | `action=terminate`，reason=`累计成本超限（0.6000 / 上限 0.5）` | `terminate → finalize` |
| 6 | 节点守卫不崩图 | `node_guard("research")` 包裹的 async 节点抛 `RuntimeError` | 不抛异常，返回 `errors=1 条 · next=supervisor · last_error=network` | 控制权回 supervisor |

### 7.2 汇总对比表（实测）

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

### 7.3 复现命令

```bash
cd e:/韩锦超/工作任务/rag-fast
python -X utf8 scripts/demo_agent_failure.py
```

---

## 八、具体测试内容

### 8.1 测试文件

| 文件 | 用例数（实测） | 覆盖范围 |
| --- | ---: | --- |
| `tests/test_failure.py` | **29** | `classify_failure` 8 类、`FailureRecord` 字段、`node_guard`（含 300 字截断）、`RetryPolicy` 边界、`CostTracker`、`decide_failure_action` 5 种决策、摘要渲染 |
| `tests/test_multiagent_failure.py` | **18** | `AgentState` 新字段、`new_run_state` 初始化、`_route_after_supervisor` 全部分支、`node_guard` 与状态集成、supervisor 失败摘要 prompt、skip 写 `degraded`、`_emit`、`finalize_node` 三种形态 |

两个测试文件顶部都注入了最小 `langgraph` 替身（本机未装该依赖），因此 `core.py` 可导入、用例可跑；`failure.py` 本身纯标准库，不依赖替身。

### 8.2 `tests/test_failure.py` 用例表（29 例）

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

### 8.3 `tests/test_multiagent_failure.py` 用例表（18 例）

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

### 8.4 运行命令

```bash
cd e:/韩锦超/工作任务/rag-fast
python -m pytest tests/test_failure.py tests/test_multiagent_failure.py -v
```

### 8.5 实测结果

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
362 passed in 1.01s
```

全量 `362 passed` 说明本次三层容错改造**没有破坏既有功能**（此前基线 358 passed，新增 4 例降级相关用例）。

### 8.6 测试覆盖不到的部分（诚实标注）

| 项 | 为什么测不到 | 怎么补 |
| --- | --- | --- |
| 真实 SearXNG 超时 → 重试 → 跳过的端到端链路 | 需要真实网络与模型，demo 用本地构造异常 | 起 Docker 全栈后跑一次真实问答，观察 SSE 里的 `retry` / `skip` 事件 |
| 写作节点真的写出"信息有限"报告 | 依赖 LLM 调用 | 外部 LLM 可用时跑 `POST /ai/chat`，检查回答首行 |
| LangGraph 真实执行下的节点重入 | 本机无 langgraph，测试用替身 | CI 安装依赖后跑图级集成测试 |

### 8.7 容器内验证（真实 langgraph 环境）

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

## 九、配置与运维

### 9.1 配置项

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

### 9.2 如何调参

先看 `state["errors"]` 里**哪种 `error_type` 最多**，再决定动哪个参数：

| 最多的类型 | 说明 | 该动什么 |
| --- | --- | --- |
| `timeout` / `network` | 外部依赖不稳定 | 调大 `AGENT_MAX_RETRIES`，或先修依赖（SearXNG / Milvus 健康检查） |
| `rate_limit` | 被上游限流 | **不要**调大重试（越重试越限），应降并发 / 加退避 |
| `bad_request` / `auth` / `not_found` | 代码或配置错误 | 调参无效，直接修 bug（这类本就不会重试） |
| `unknown` | 未归类的运行时异常 | 看 `message` 补分类规则，别让它一直走"默认可重试" |
| `iterations` 频繁触顶 | 图在空转 | 调大 `AGENT_MAX_ITERATIONS` 只是治标，应查 `LOOP_CONTROL.md` 的死循环信号 |
| 成本频繁触顶 | 上下文太大 / 返工太多 | 调大 `AGENT_COST_LIMIT` 或先做上下文裁剪（见 `TOKEN_METER.trim_context`） |

### 9.3 与 LoopGuard 的分工

| 维度 | LoopGuard（`loop_guard.py`） | 失败处理（`failure.py`） |
| --- | --- | --- |
| 管什么 | **循环**：重复工具、同参重复、无进展、步数、超时、上下文溢出 | **失败**：异常、超时、限流、鉴权、成本 |
| 触发时机 | 每次 `observe()`（每轮调度） | 节点抛异常时 / 每次调度决策时 |
| 典型动作 | `finalize(partial=True)` / `reset_context` / `abort` | `retry` / `skip` / `terminate` |
| 写哪里 | `state["loop_signal"]` | `state["errors"]` / `state["last_error"]` / `state["termination_reason"]` |
| 是否互相调用 | 否 | 否 |

**关系**：两者**独立但互补**——LoopGuard 管"跑得太久 / 太重复"，失败处理管"跑不动了怎么办"。一个节点可能先失败（走 `failure`），也可能一直不失败但空转（走 `LoopGuard`）。两者都写 state，`finalize_node` 统一收口：`loop_signal` 优先于 `termination_reason`（因为死循环防护触发时已经生成了 `partial_result`，语义更完整）。

---

## 十、局限与演进

| 局限 | 现状 | 演进方向 |
| --- | --- | --- |
| **重试没有退避** | `retry` 立即重发，不给上游喘息时间 | 加指数退避 + 抖动（`meter_kb/resilience.py` 的 `retry` / `async_retry` 已经实现了 `_backoff`，可直接复用） |
| **成本估算不精确** | 无 usage 时按字符数 ÷ 3 估 token，中文误差可达 ±30% | 优先读 LLM 返回的 `usage`；拿不到再退字符估算；长期接入 `TOKEN_METER` 的真实计量 |
| **skip 后的"信息有限"标注仍有一层提示词依赖** | 已有双重保障：`writer_node` 提示词 + `finalize_node` 字符串兜底（`degraded=True` 但答案无"信息有限"时强制前置，有则不加） | 可再加一条"缺失证据必须列条目数"的结构化校验（例如正则要求至少 1 条 `- ` 列表项），把"标注"升级为"可断言的结构" |
| **没有死信队列 / 人工接管** | 失败只落在 `state["errors"]`，请求结束即丢 | 落盘 `data/agent_failures.jsonl`，提供"重跑这一轮"入口 |
| **重试不计入迭代** | `retry` 也占一次 `iterations`，但 `attempt` 与 `iterations` 是两套计数，容易混淆 | 统一口径：`attempt` 计"单节点失败次数"，`iterations` 计"调度次数"，文档里已明确区分 |
| **只覆盖 4 个业务节点** | `supervisor_node` 自身异常走 L467-478 的 try/except，直接抛出 | 可给 supervisor 也加一层，但要注意：supervisor 挂了没有"下一个调度者"，只能 terminate，收益有限 |

---

## 十一、面试一句话回答（30 秒版）+ 3 个追问应答

### 11.1 30 秒版

> Agent 失败我做了三层处理。**第一层是节点级**：用 `node_guard` 装饰器包住 research / write / review / revise 四个业务节点，异常不往上抛，而是转成一条 `FailureRecord`——记录是哪个 Agent、什么错误类型、第几次失败、可不可恢复——写进 `state["errors"]`，然后返回 `next="supervisor"`。这样单节点失败不会崩掉整张图，前面节点的产出也保住了。**第二层是调度级**：Supervisor 每轮读 `state["errors"]`，调 `decide_failure_action` 决策——可恢复且没超过 2 次重试就 retry 回原节点；重试 2 次还失败就 skip 到 write，用已有信息降级出一份标注"信息有限"的报告；不可恢复的错误（4xx / 鉴权 / 404）直接 terminate。**第三层是全局兜底**：`max_iterations=10` 加 `cost_limit=0.5 元`，不管什么原因，到线就强制 finalize，把已完成部分交出去。核心思路是——**不指望模型自己停下来，也不指望一个 try-catch 包全程，而是让失败变成 state 里的数据，由调度者带着预算做决策。**

### 11.2 追问 1：为什么重试上限是 2 不是 3？

> 因为**第 3 次失败基本可以判定不是抖动了**。同一个入参连续失败 3 次，要么上游持续故障，要么参数本身有问题——这两种情况再重试都只是把同样的钱再花一遍，还多等一轮。2 次重试意味着总共 3 次执行，已经足够覆盖"偶发超时 / 瞬时网络抖动"这类场景。而且重试不是终点：第 3 次失败后走的是 `skip` 而不是 `terminate`，用户还是能拿到一份降级报告，所以不需要用"多给一次重试"来换安全感。真要调，也应该先按 `state["errors"]` 的类型分布来调——如果全是 `timeout`，那是依赖不健康，该修依赖而不是加重试次数。

### 11.3 追问 2：跳过后出来的报告可信吗？

> 可信度**明确降低，但不会伪装成可信**。三个保障：第一，skip 时写 `state["degraded"]=True`，写作节点的提示词会强制要求在结论开头标注"信息有限"，并说明缺了哪部分证据；第二，`finalize_node` 还有一道字符串兜底，如果答案里没出现"信息有限"就强制前置一句；第三，报告只允许基于已经拿到的 `evidence` 写，缺失的部分进"缺失"章节，而不是靠模型补。所以它不是"一份看起来正常的报告"，而是"一份明确告诉你'我只知道这些'的报告"。对电表这种强专业领域，**明确说不知道，比编一个像样的答案安全得多**——这也是我为什么坚持 skip 而不是直接 terminate。

### 11.4 追问 3：`max_iterations` 和 LoopGuard 有什么区别？

> 两者管的是不同的事：**LoopGuard 管"循环"，失败处理管"失败"**。LoopGuard 检测的是"跑得太久 / 太重复"——同一个工具反复调、同参数重复、连续 3 步输出一样、超过 8~12 步、超过 45~180 秒，触发后走 `finalize(partial=True)` 或 `reset_context`；`max_iterations` 是失败处理这边的兜底，管的是"调度次数超过 10 次就停"，不管有没有循环。一个节点可能**一直不报错但空转**（这时只有 LoopGuard 能救），也可能**第一次就报错**（这时只有失败处理能救）。两者独立运行、互不调用，但都写 state——LoopGuard 写 `loop_signal`，失败处理写 `errors` / `termination_reason`，最后由 `finalize_node` 统一收口，且 `loop_signal` 优先，因为死循环触发时已经生成了结构化的 `partial_result`。
