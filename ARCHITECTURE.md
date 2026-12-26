# ARCHITECTURE.md · 电表知识库 RAG 平台多编排架构设计

> 适用项目：项目 A「智衡 KnowledgeCore」电表垂直知识库 RAG 平台
> 代码范围：`meter_kb/`、`meter-kb-platform/ai-service/`
> 事实边界：本文所有模块名、端口、参数、事件类型均来自当前代码；如与实现不一致，**以代码为准**，并标注对应文件。

---

## 一、总体架构

### 1.1 一张图看清分层

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│                              前端 React 5173                                  │
│   智能问答 / 多 Agent / 技能中心 / 评测中心 / 配置中心 / 运维监控              │
└───────────────────────────────┬──────────────────────────────────────────────┘
                                │ HTTPS / SSE
┌───────────────────────────────▼──────────────────────────────────────────────┐
│                       后端网关 Spring Boot 8080                               │
│   JWT 鉴权 · 用户/角色/部门 · Redis 会话 · 业务 CRUD · 转发 AI 服务            │
└───────────────────────────────┬──────────────────────────────────────────────┘
                                │ 内部鉴权（共享密钥）+ 用户身份透传
┌───────────────────────────────▼──────────────────────────────────────────────┐
│                        AI 服务 FastAPI 8001                                   │
│                                                                              │
│  ┌─────────────┐   ┌──────────────┐   ┌───────────────────────────────────┐  │
│  │ 路由层       │   │ RAG 引擎      │   │ Agent 内核（双内核）               │  │
│  │ routing.py  │──▶│ retriever.py │   │ · ReAct 单 Agent（agent.py）       │  │
│  │ 分流/直答/技能│   │ Milvus+BM25  │   │ · LangGraph 多 Agent（multiagent）│  │
│  └─────────────┘   │ rerank/母块   │   └───────────────────────────────────┘  │
│         │          └──────────────┘                     │                     │
│         │                                               │                     │
│         │          ┌──────────────┐   ┌─────────────────▼─────────────────┐  │
│         │          │ 记忆          │   │ 工具层 tools.py（12 个白名单工具） │  │
│         │          │ 三层记忆       │   │ 检索/协议/计算/技能/联网           │  │
│         │          └──────────────┘   └─────────────────┬─────────────────┘  │
│         │                                               │                     │
│         │          ┌──────────────┐   ┌─────────────────▼─────────────────┐  │
│         │          │ 评测          │   │ MCP Client（mcp_client.py）        │  │
│         │          │ RAGAS/harness │   │ 断连降级本地规则实现               │  │
│         │          └──────────────┘   └─────────────────┬─────────────────┘  │
│         │                                               │                     │
│         │          ┌──────────────┐   ┌─────────────────▼─────────────────┐  │
│         └─────────▶│ 可观测        │   │ MCP Server 8765（mcp_server.py）   │  │
│                    │ Prometheus/OTel│   │ 4 个无状态规则工具 + 审计          │  │
│                    └──────────────┘   └───────────────────────────────────┘  │
└─────────┬──────────────────────────────────────────────────┬─────────────────┘
          │                                                  │
          │                                                  │
┌─────────▼──────────┐  ┌──────────────────┐  ┌──────────────▼───────────────┐
│ Milvus 19530        │  │ SQL Server 1433   │  │ SearXNG 8888                 │
│ collection=meter_docs│  │ 业务库 + 记忆后端 │  │ 域外联网检索                  │
└────────────────────┘  └──────────────────┘  └──────────────────────────────┘
          │
┌─────────▼──────────┐
│ Redis（会话/缓存）  │
└────────────────────┘
```

### 1.2 分层职责

| 层 | 组件 | 职责 | 关键文件 |
| --- | --- | --- | --- |
| 接入 | React 5173 | 问答、技能中心、多 Agent 轨迹、评测、配置、运维 | `meter-kb-platform/front/` |
| 网关 | Spring Boot 8080 | JWT、角色/部门、业务接口、转发 | `meter-kb-platform/backend/` |
| 策略 | `services/routing.py` | 请求分流（直答/投标/技能/域外/域内） | `ai-service/services/routing.py` |
| 检索 | `meter_kb/retriever.py` | 向量 + BM25、rerank、子母块 | `meter_kb/retriever.py` |
| 编排 | `meter_kb/agent.py`、`meter_kb/multiagent/core.py` | 单 Agent / 多 Agent 编排 | 同上 |
| 工具 | `meter_kb/tools.py` | 工具实现 + 动作校验 | `meter_kb/tools.py` |
| 协议 | `meter_kb/mcp_server.py` / `mcp_client.py` | 规则工具跨进程复用与降级 | 同上 |
| 记忆 | `meter_kb/memory/` | 工作记忆 / 归档 / 摘要 | `meter_kb/memory/store.py` |
| 评测 | `meter_kb/ragas_eval/`、`meter_kb/harness/` | 离线指标、RAGAS、门禁、报告 | 同上 |
| 可观测 | `meter_kb/observability.py` | Prometheus 指标（检索/LLM/工具/Token/请求/文档）+ OTel | `meter_kb/observability.py` |

---

## 二、双内核设计

### 2.1 两个内核分别是什么

| 内核 | 实现 | 形态 | 入口 |
| --- | --- | --- | --- |
| **ReAct 单 Agent** | `langchain.agents.create_agent` 或 `deepagents.create_deep_agent` | 一个模型 + 一组工具 + checkpointer，循环「思考 → 调工具 → 观察」 | `meter_kb/agent.py` 的 `build_agent()` |
| **LangGraph 多 Agent** | `langgraph.graph.StateGraph` | 多个角色节点 + 显式状态 + 条件边 + 返工循环 | `meter_kb/multiagent/core.py` 的 `build_graph()` |

单内核的「智能」来自模型对工具的自主选择；多内核的「智能」来自**角色分工 + 结构化状态 + 评审返工**。两者不是替代关系，而是不同任务形态下的两种编排策略。

### 2.2 单 Agent 内核细节

`build_agent()` 做四件事：

1. **选模型**：`make_chat_llm()`；
2. **选工具集**：`build_toolset(index, mode, skill, mcp_tools)`；
3. **选内核**：`AGENT_BACKEND` 为 `deep` 时用 `create_deep_agent`（规划待办、文件读写、Shell、子代理），为 `react` 时用 `create_agent`；
4. **挂记忆**：默认 `InMemorySaver`，生产由 `memory/runtime.py` 注入 `SqliteSaver` / `SQLServerSaver`。

关键设计：**技能强制加载 + 工具硬隔离**。

```python
# meter_kb/agent.py  build_toolset()
if skill is not None:
    allowed = set(skill.allowed_tools or [])
    tools = [t for t in tools if getattr(t, "name", "") in allowed]
```

传入 `skill` 时，系统提示词会追加「已强制加载企业技能」与「仅允许使用以下工具」，工具集本身也只保留白名单内的工具。因此越权调用在**结构上**就不可能发生，而不是靠模型自觉。

### 2.3 多 Agent 内核细节

`build_graph(index)` 每次请求重建图（保证使用最新运行时配置），节点与边如下：

```text
                    ┌──────────────────────────────┐
                    │          START               │
                    └──────────────┬───────────────┘
                                   ▼
                    ┌──────────────────────────────┐
                    │      supervisor 调度          │
                    │  结构化决策 next + reason     │
                    └───┬───────┬───────┬───────┬──┘
        缺证据 ───────▶│       │       │       │◀── 定稿
                        ▼       ▼       ▼       ▼
                 ┌────────┐ ┌──────┐ ┌────────┐ ┌──────────┐
                 │research│ │write │ │ review │ │ finalize │
                 │检索取证 │ │撰写  │ │评审核查 │ │ 定稿输出 │
                 └───┬────┘ └──┬───┘ └───┬────┘ └──────────┘
                     │         │         │
                     └─────────┘         │ 未通过
                                 ┌───────▼───────┐
                                 │    revise     │
                                 │ 携带意见返工   │
                                 └───────┬───────┘
                                         │
                                         └──────▶ review（再评审）
```

节点职责：

| 节点 | 角色 | 职责 | 输出 |
| --- | --- | --- | --- |
| `supervisor` | 调度 | 解析任务、决定下一步、判断是否返工/定稿 | `SupervisorDecision(next, reason)` |
| `research` | 检索 | 并行跑知识库检索 + 联网搜索，聚合去重为证据包 | `research` 文本 + `evidence` 列表 |
| `write` | 撰写 | 只依据证据包生成结构化草稿 | `draft` |
| `review` | 评审 | 事实核查、评分、给返工意见 | `Critique(passed, score, issues, suggestions)` |
| `revise` | 返工 | 携带评审意见重写草稿 | 新 `draft` |
| `finalize` | 定稿 | 把通过评审的草稿作为最终答案 | `answer` |

> **关于业务节点命名**：项目 A 的 `meter_kb/multiagent/core.py` 当前落地为「调度 / 检索 / 撰写 / 评审」四个角色；同一骨架在项目 B `ecommerce-ai/ecom_kb/multiagent/core.py` 中把业务节点替换为 `service / material / assess / product`（客服 / 素材 / 销售考核 / 商品维护）。两者共享 `supervisor → 业务节点 → review → revise → finalize` 的骨架与 `MAX_ITERATIONS` 机制。本文以项目 A 代码为准，业务节点命名用于跨项目对照。

**业务节点槽位对照（同一骨架，不同业务）**：

| 槽位 | 项目 A 对应节点 | 项目 B 节点 | 业务职责 |
| --- | --- | --- | --- |
| 调度 | `supervisor` | `supervisor` | 解析任务、派发、返工/定稿决策 |
| 业务节点 1 | `research`（检索取证） | `service` | 查知识库 + 商品，回答产品/报价/交付问题 |
| 业务节点 2 | `write`（撰写草稿） | `material` | 基于商品资料生成宣传文案/规格表 |
| 业务节点 3 | `review`（评审核查） | `assess` | 销售对话质检、意向打分、业绩统计 |
| 业务节点 4 | `revise`（返工重写） | `product` | 技术文档参数同步进商品资料 |
| 评审 | `review` | `review` | 事实/质量核查，决定是否返工 |
| 定稿 | `finalize` | `finalize` | 输出最终答案 |

### 2.4 选择依据：什么场景用哪个内核

| 判定维度 | 用单 Agent（ReAct / Deep Agent） | 用多 Agent（LangGraph） |
| --- | --- | --- |
| 任务步数 | 1~5 步，工具调用即可闭环 | 5 步以上，需要「取证 → 撰写 → 评审 → 返工」 |
| 是否需要角色分工 | 不需要，一个模型足够 | 需要「写」和「审」分离，降低自证清白 |
| 是否需要显式状态 | 不需要，消息流即可 | 需要 `draft/evidence/critique/iterations` 可观测、可恢复 |
| 是否需要强制返工 | 不需要 | 需要「评审不通过必须改」的硬约束 |
| 延迟敏感度 | 高（普通问答要求首 token 快） | 中低（复杂任务可接受数秒到十几秒） |
| 成本敏感度 | 高（每次工具调用都烧 token） | 中（多一次评审调用，但减少错误答案的返工成本） |
| 失败面 | 小（一个模型 + 工具） | 大（多节点、多 LLM 调用，需循环保护） |
| 典型入口 | `/chat`（生产问答）、`/skills/{id}/run` | `/agents/run`（多 Agent 轨迹页）、`harness` 的 `backend=multiagent` |

**一句话判据**：**「一句话能答」用单 Agent；「一份报告要写、要审、要改」用多 Agent。**

### 2.5 为什么保留单 Agent

1. **延迟**：普通问答走单 Agent，省掉 supervisor 决策、reviewer 评审的多次 LLM 往返；首 token 延迟是用户体验的硬指标。
2. **成本**：多 Agent 一次任务至少 3~5 次 LLM 调用（supervisor + research + write + review + revise），单 Agent 通常 1~3 次。
3. **可控性**：单 Agent 的失败面小，工具白名单 + 递归上限即可兜底；多 Agent 需要额外的循环保护与状态一致性设计。
4. **覆盖度**：80% 的电表问题是「查参数 / 查故障码 / 算误差」，单 Agent + 工具足够；多 Agent 留给「写方案 / 做对比 / 出报告」这类长链路任务。

### 2.6 双内核在代码中的真实接线

| 入口 | 内核 | 证据 |
| --- | --- | --- |
| `POST /chat` → `answer_events()` | 单 Agent | `services/routing.py` 调 `agent_events()`，后者取 `state.agents[mode]` |
| `POST /skills/{id}/run` | 单 Agent（技能隔离） | `run_skill_stream()` → `make_chat_llm().stream()` |
| `POST /agents/run` | 多 Agent | `routers/agents.py` → `build_graph()` + `new_run_state()` |
| `harness` 评测 `backend=auto` | 优先单 Agent，导入失败回退多 Agent | `meter_kb/harness/agent_target.py` 的 `_execute()` |
| `harness` 评测 `backend=multiagent` | 多 Agent | 同上 `_run_multiagent()` |

> 结论：**生产问答主链路是单 Agent；多 Agent 是「专用协作页 + 评测对照」的独立入口**。两者共享检索、工具、记忆、可观测，不是两套系统。

---

## 三、多 Agent 编排详解

### 3.1 状态定义（`AgentState`）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `task` | str | 用户任务原文 |
| `mode` | str | `fast` / `deep`，决定检索配置 |
| `thread_id` | str | 会话隔离 id |
| `messages` | `Annotated[list, add_messages]` | 消息流，LangGraph 自动归并 |
| `research` | str | 检索证据包（文本） |
| `evidence` | list | 结构化证据（来源、分数、正文） |
| `draft` | str | 撰写草稿 |
| `critique` | str | 评审结论（人读） |
| `answer` | str | 最终答案 |
| `next` | str | supervisor 决策 |
| `iterations` | int | 已调度轮次 |
| `_index` | Any | 检索索引实例（不进消息流，避免序列化大对象） |

设计要点：`_index` 放状态里但**不写入消息**，检索节点直接从 `state["_index"]` 取，避免 Milvus 客户端被序列化进 checkpoint。

### 3.2 边与条件路由

| 边 | 条件 | 说明 |
| --- | --- | --- |
| `START → supervisor` | 无条件 | 每轮从调度开始 |
| `supervisor → research` | `next=research` | 还没有证据 |
| `supervisor → write` | `next=write` | 证据充分 |
| `supervisor → review` | `next=review` 且有草稿 | 没有草稿时强制转 `write`，避免定稿空答案 |
| `supervisor → revise` | `next=revise` 且 `iterations < 3` | 评审未通过，返工 |
| `supervisor → finalize` | `next=finalize` 或 `iterations >= 3` | 定稿 |
| `research → write` | 无条件 | 取证完成立即撰写 |
| `write → review` | 无条件 | 写完即评审 |
| `review → supervisor` | 无条件 | 评审结果回传调度，由调度决定返工/定稿 |
| `revise → review` | 无条件 | 返工后必须再评审，不能直接定稿 |

`_route_after_supervisor()` 的核心逻辑（`meter_kb/multiagent/core.py`）：

```python
if nxt in ("review", "finalize") and not (state.get("draft") or "").strip():
    return "write"                       # 没有草稿，不能评审/定稿
if nxt == "revise" and state.get("iterations", 0) >= 3:
    return "finalize"                    # 返工达上限，强制定稿
return nxt if nxt in (...) else "research"
```

### 3.3 返工循环与强制定稿

```text
write → review ──通过──▶ supervisor → finalize
           │
           └──未通过──▶ supervisor → revise → review → ...（最多 3 轮）
```

- **返工上限 3 轮**：项目 A 在 `_route_after_supervisor()` 中以字面量 `3` 实现；项目 B 定义为 `MAX_ITERATIONS = 3`。两者语义一致。
- **强制定稿的意义**：评审-返工是典型死循环温床（评审永远不满意、模型永远改不好）。没有上限时，一次任务可能烧掉几十次 LLM 调用。3 轮是「给足修改机会」与「控制成本」的折中。
- **无草稿保护**：`review` / `finalize` 前检查 `draft` 是否为空，避免「第一轮就定稿」输出空答案。

### 3.4 结构化输出决策

`SupervisorDecision`（项目 A）：

```python
class SupervisorDecision(BaseModel):
    next: Literal["research", "write", "review", "revise", "finalize"]
    reason: str = ""
```

项目 B 的业务版本把 `next` 扩展为 `service/material/assess/product/revise/finalize`，结构相同。

`Critique`：

```python
class Critique(BaseModel):
    passed: bool
    score: float = Field(default=0.0, ge=0, le=1)
    issues: list[str] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)
```

**为什么用结构化输出而不是让模型自由文本决策**：

1. 条件路由需要**枚举值**，自由文本还要正则解析，脆弱；
2. `reason` / `issues` 可以进事件流与审计，便于解释「为什么返工」；
3. Pydantic 校验失败会直接暴露提示词问题，而不是静默走错分支。

### 3.5 协作事件总线

多 Agent 的每一步都要推给前端（`/agents` 页的协作轨迹）：

```python
_EVENT_SINK: contextvars.ContextVar[list | None]

def _emit(state, kind, agent, text, **extra):
    row = {"type": kind, "agent": AGENT_NAMES.get(agent, agent), "text": text, "ts": ...}
    row.update(extra)
    sink = _EVENT_SINK.get()
    if sink is not None:
        sink.append(row)
```

事件类型：`agent_start` / `agent_end` / `dispatch` / `tool` / `warn` / `error`。

设计要点：

- 事件**不放进图状态**，避免 LangGraph channel 归并与大文本传输开销；
- 用 `contextvars` 绑定到当次运行，天然隔离并发请求；
- 路由层 `set_event_sink()` 绑定队列，SSE 逐条消费。

---

## 四、调度机制

### 4.1 请求如何进入

```text
前端 POST /chat
  → routers/chat.py
  → services/routing.py::answer_events(req, answer_parts)
  → 分流
  → StreamingResponse(text/event-stream)
```

`answer_events()` 是**唯一的业务分流入口**，改分流规则只动这个文件，不碰 SSE 传输代码。

### 4.2 分流优先级（以代码为准）

```text
用户问题
  │
  ├─ 1) 日期/时间类？ ──────────────▶ 本地直答（不调模型、不联网）
  │
  ├─ 2) 投标/技术规范书审核？ ───────▶ 有文档：bid_review 流程
  │                                     无文档：提示先上传
  │                                     需人工确认：引导到独立菜单
  │
  ├─ 3) 域内 + 命中企业技能？ ───────▶ 强制加载技能 + 工具白名单隔离
  │                                     需确认：转技能中心
  │
  ├─ 4) 域外？ ──────────────────────▶ 先知识库检索 + rerank
  │                                     rerank ≥ 0.3：知识库直答
  │                                     否则：Agent + SearXNG 联网
  │
  └─ 5) 域内，mode=auto？ ───────────▶ 有检索节点：RAG 直答
  │                                     无节点：Agent（deep）多步排查
       mode=fast/deep：直接 Agent
```

关键点：

- **域外阈值**：`OUT_OF_DOMAIN_MIN_SCORE = 0.3`（`config.py`）。混合检索对任何问题都会返回 top_k 个块，只判断「有没有节点」会被无关内容劫持，所以必须用 rerank 分数卡阈值。
- **技能前置**：`registry.match(original, principal)` 在域内优先于普通 Agent；命中后 `agent_events(..., skill=skill)` 强制加载技能并隔离工具。
- **投标审核特殊**：`bid_review` 需人工确认，普通对话命中会直接返回引导文案，转独立菜单；这是合规设计。
- **文档字符串与实际顺序**：`answer_events()` 的 docstring 写的是「域外 → 域内」，实际代码顺序是「技能前置 → 域外 → 域内 auto」；以代码为准。

### 4.3 并发与流式（SSE）

**事件类型**（`/chat`）：

| 事件 | 含义 | 负载 |
| --- | --- | --- |
| `route` | 分流结果 | `mode` / `reason` / `files` / `skillId` / `allowedTools` |
| `delta` | 正文增量 | `content` |
| `tool` | 工具调用 | `name` / `args` / `step` / `valid` / `reason` |
| `tool_result` | 工具结果预览 | `preview`（截断 200 字） |
| `warn` | 降级提示 | `message` |
| `guard` | 死循环防护信号 | `signal`（kind/severity/step/detail）/ `action` / `detail` |
| `error` | 错误 | `message` |
| `done` | 结束 | — |

技能运行（`POST /skills/{id}/run`）额外有 `confirmation_required`。

**并发设计**：

- 单 Agent：`agent.stream(..., stream_mode="messages")` 边跑边推，模型分片到达即转发；
- 多 Agent：`research` 节点用 `asyncio.gather` 并行「知识库检索」与「联网搜索」，两者互不阻塞；
- 工具调用分片：`agent_stream.py` 按 `index` 累积 `tool_call_chunks`，收到 `ToolMessage` 或纯文本时统一 `flush()`，避免前端只看到半截 JSON。

### 4.4 超时与取消

| 环节 | 超时/上限 | 位置 |
| --- | --- | --- |
| LLM 调用 | 60s | `config.CHAT["timeout"]` |
| 检索 rerank | 30s | `config.RERANK_TIMEOUT` |
| SearXNG（单 Agent 工具） | 20s | `tools.py::web_search` |
| SearXNG（多 Agent） | 15s | `multiagent/core.py::_web_search` |
| MCP 建连 | 15s | `MCP_CONNECT_TIMEOUT` |
| MCP 单次调用 | 30s | `MCP_CALL_TIMEOUT` |
| RAGAS judge | 120s | `RAGAS["judge_timeout"]` |
| Agent 递归上限 | 25 步 | `AGENT_RECURSION_LIMIT` |
| LoopGuard 步数上限 | 12 步 | `LOOP_GUARD.max_steps` |
| LoopGuard 同工具连续调用 | 4 次 | `LOOP_GUARD.max_same_tool` |
| LoopGuard 同工具同参数重复 | 3 次 | `LOOP_GUARD.max_same_args` |
| LoopGuard 单轮超时 | 180s | `LOOP_GUARD.timeout_s` |
| LoopGuard 上下文溢出 | 20000 字符 | `LOOP_GUARD.max_output_chars` |
| 单轮工具调用提示阈值 | 8 次 | `MAX_TOOL_CALLS`（达到后发 `warn`，实际终止靠 LoopGuard/递归上限） |
| 多 Agent 返工上限 | 3 轮 | `_route_after_supervisor()` |

**取消**：当前 `agent_events()` 没有显式的客户端断开取消逻辑，SSE 生成器在客户端断开后由 Starlette/ASGI 回收；需要严格取消时以代码为准并在 `routers/chat.py` 层补充。这是已知的可改进点。

---

## 五、工具与 MCP

### 5.1 TOOL_WHITELIST（12 个）

`meter_kb/tools.py`：

| 分组 | 工具 | 作用 | 关键参数 |
| --- | --- | --- | --- |
| 检索 | `search_meter_kb` | 知识库内容检索 | `question`（≤200 字） |
| 检索 | `list_related_files` | 相关文件名列表 | `question`（≤200 字） |
| 检索 | `search_fault_cases` | 故障码/现象/案例 | `keyword`（≤50 字） |
| 检索 | `compare_documents` | 多文档同主题对比 | `topic`（≤200 字） |
| 检索 | `recommend_meter_model` | 选型候选型号 | `requirements`（≤300 字） |
| 协议 | `check_protocol_frame` | 报文合法性校验 | `frame` / `protocol` |
| 协议 | `parse_protocol_frame` | 报文解析 | `frame` / `protocol` |
| 协议 | `build_protocol_frame` | 组帧（算长度/校验） | `address` / `control` / `data_hex` |
| 计算 | `calc_meter_error` | 相对误差 + 合格判定 | `standard_value` / `tested_value` / `accuracy_class` |
| 技能 | `list_skills` | 可用技能目录 | 无 |
| 技能 | `load_skill` | 读取技能规范 | `skill_id` |
| 联网 | `web_search` | 域外联网 | `query`（≤200 字） |

### 5.2 `validate_action()` 校验

两层校验：

1. **白名单**：不在 `TOOL_WHITELIST` 的工具直接拒绝；
2. **参数规则**：按工具校验必填、长度、枚举、十六进制格式。

| 工具 | 校验规则 |
| --- | --- |
| `search_meter_kb` / `list_related_files` | `question` 非空且 ≤200 字 |
| `compare_documents` | `topic` 非空且 ≤200 字 |
| `search_fault_cases` | `keyword` 非空且 ≤50 字 |
| `recommend_meter_model` | `requirements` 非空且 ≤300 字 |
| `check_protocol_frame` / `parse_protocol_frame` | `frame` 非空、仅十六进制字符；`protocol ∈ {DL/T 645, DL/T 698}` |
| `build_protocol_frame` | `address` 12~20 位 BCD/十六进制；`control` 1 字节；`data_hex` 十六进制 |
| `calc_meter_error` | 两个值必须是数字；等级 ∈ `0.2S/0.5S/0.2/0.5/1.0/2.0` |
| `web_search` | `query` 非空且 ≤200 字 |
| `load_skill` | `skill_id` 匹配 `^[a-z][a-z0-9_]{1,49}$` |

**为什么工具内部也要校验**：模型可能给出非法参数（超长、非十六进制、等级不存在）。工具内部拦截后返回「[动作被拦截] 原因」，让模型自我修正；流式层再用同一函数统计 `valid/reason`，保证「工具内拦截」与「轨迹展示」口径一致。

### 5.3 MCP Server / Client

**Server（`meter_kb/mcp_server.py`）**：

- 只暴露 4 个**无状态、纯规则**工具：`check_protocol_frame` / `parse_protocol_frame` / `build_protocol_frame` / `calc_meter_error`；
- 不暴露检索类工具（检索器是闭包，依赖向量索引，不适合塞进独立进程）；
- 双传输：`stdio`（随 ai-service 部署）与 `streamable_http`（独立部署，默认端口 8765，路径 `/mcp`）；
- 每次调用写 `data/mcp_audit.jsonl`（时间、工具、入参、耗时、成败）；
- HTTP 模式启用 DNS rebinding 防护，Host 白名单 `MCP_ALLOWED_HOSTS`。

**Client（`meter_kb/mcp_client.py`）**：

| 能力 | 实现 |
| --- | --- |
| 建连 | `MultiServerMCPClient`，按 `MCP_TRANSPORT` 选 stdio / streamable_http |
| 工具缓存 | 启动时 `get_tools()` 拉取并包装为 LangChain Tool |
| 健康检查 | `health()` 重新握手，返回工具清单与 Server 能力声明 |
| 超时 | `asyncio.wait_for(..., MCP_CALL_TIMEOUT)` |
| 降级 | 传输/超时异常 → `_LOCAL_FALLBACK` 本地同规则实现，语义不变 |
| 指标 | `calls / errors / fallbacks / last_latency_ms` |
| 审计 | 客户端降级/连接事件写同一 `mcp_audit.jsonl`（`side=client`） |

**降级链路**：

```text
MCP Server 正常 → 远程调用（跨进程复用）
      │ 超时/断连/协议异常
      ▼
本地同规则实现（_LOCAL_FALLBACK）→ 返回同样格式 (content, artifact)
      │ 仍失败
      ▼
工具返回错误文本，模型可解释缺口
```

### 5.4 工具隔离（技能场景）

```text
skill.allowed_tools
   │
   ├─ build_toolset(): 过滤工具集（结构性隔离）
   ├─ system_prompt: 声明「仅允许使用以下工具」
   └─ agent_stream: validate_action + 白名单二次校验（轨迹 valid=false）
```

三层配合，保证「技能只能用它被授权的工具」。

---

## 六、记忆机制

### 6.1 三层记忆

```text
┌─────────────────────────────────────────────────────────────┐
│ ① 归档层（archive）                                         │
│    data/memory/archive_{thread_id}.jsonl                    │
│    每轮原文 append-only，永不删除；不参与上下文构造          │
└─────────────────────────────────────────────────────────────┘
                              │ 读（整理时）
                              ▼
┌─────────────────────────────────────────────────────────────┐
│ ② 工作记忆（working）                                       │
│    LangGraph checkpointer：SqliteSaver / SQLServerSaver     │
│    持久化、重启不丢、thread_id 隔离；日常响应只读这一层      │
└─────────────────────────────────────────────────────────────┘
                              │ 满 N 轮触发
                              ▼
┌─────────────────────────────────────────────────────────────┐
│ ③ 整理层（compact）                                         │
│    LLM 摘要合并旧摘要 + 最近对话 → update_state 替换历史     │
│    COMPACT_EVERY=3，KEEP_RECENT=2                           │
└─────────────────────────────────────────────────────────────┘
```

### 6.2 写入与读取策略

| 动作 | 策略 |
| --- | --- |
| 每轮写入 | 工作记忆由 checkpointer 自动写；归档层 `archive_append()` 追加原文 |
| 日常读取 | 只读工作记忆（checkpointer 恢复 `messages`），归档层不参与上下文 |
| 摘要触发 | `turns >= COMPACT_EVERY + KEEP_RECENT` 才压缩，避免「每来一轮就压一次」 |
| 摘要内容 | 旧摘要 + 待压缩对话 → 新摘要；保留最近 `KEEP_RECENT` 轮原文 |
| 摘要写入 | `RemoveMessage` 删除旧消息 + 插入 `【历史摘要】...` + 保留最近轮次 |
| 会话结束 | `finalize()` 把剩余 recent 全部压进摘要（`keep_recent=0`） |
| 会话删除 | `delete_thread()` 清 `writes` / `checkpoints`；归档文件 `clear_archive()` 删除 |

### 6.3 后端选择

| 后端 | 实现 | 适用 |
| --- | --- | --- |
| `sqlite`（默认） | `SqliteSaver.from_conn_string("data/memory/checkpoints.db")` | 本地/单机/开发 |
| `sqlserver` | `SQLServerSaver`（`checkpoints` + `writes` 表）+ `ConnPool` | 多实例/生产/已有 SQL Server |

`SQLServerSaver` 对照官方 `SqliteSaver` 实现，仅替换存储层为 pyodbc + T-SQL；`get_delta_channel_history` 走基类默认实现（沿 parent 链回溯），功能正确、性能对本项目规模足够。

### 6.4 为什么归档层不参与上下文

如果每轮都把全量原文塞进 prompt：

1. token 成本线性增长；
2. 模型注意力被早期无关内容稀释；
3. 压缩后「摘要 + 原文」重复注入。

因此设计成「归档只做历史查询/审计，上下文只走工作记忆 + 摘要」，从机制上控制 token。

---

## 七、可靠性设计

### 7.1 重试 / 熔断 / 限流（`meter_kb/resilience.py`）

| 机制 | 实现 | 关键点 |
| --- | --- | --- |
| 重试 | `retry()` / `async_retry()` | 指数退避 + 全抖动；只重试网络/超时/5xx/429，参数错误不重试 |
| 熔断 | `CircuitBreaker` | 连续失败达阈值打开；恢复期后半开试探；成功关闭 |
| 限流 | `RateLimiter` + `RateLimitMiddleware` | 令牌桶；按客户端 IP；超限返回 429；对 SSE 无副作用 |

`is_retryable()` 通过异常类名（`Timeout` / `Connect` / `Gateway` 等）与 HTTP 状态码判断，避免依赖具体第三方库。

### 7.2 幂等

- 知识入库接口支持 `Idempotency-Key` 请求头，进程内记录首次结果（`routers/knowledge.py`），重复提交直接返回；
- 技能运行本身不幂等（每次生成可能不同），但审计可追溯；
- 记忆建表幂等（`CREATE TABLE IF NOT EXISTS`）。

### 7.3 降级矩阵

| 故障 | 降级行为 | 位置 |
| --- | --- | --- |
| MCP 断连/超时 | 本地同规则实现 | `mcp_client.py::_wrap` |
| 技能执行异常 | `message` / `rag` / `agent` | `routers/skills.py::_fallback_events` |
| 检索索引不可用 | 评测目标降级本地 BM25 | `harness/targets.py` |
| LLM 不可用 | 评测目标抽取式回答 | `harness/targets.py::RAGTarget` |
| Prometheus/OTel 未安装 | 所有 `observe_*` 退化为 no-op | `observability.py` |
| 域外联网失败 | 返回「联网搜索失败」，不阻塞主流程 | `tools.py::web_search` |

### 7.4 循环保护

| 层级 | 保护 | 值 |
| --- | --- | --- |
| 单 Agent | `recursion_limit` | 25 步 |
| 单 Agent | LoopGuard 步数 / 同工具 / 同参数 / 超时 / 上下文 | 12 步 / 4 次 / 3 次 / 180s / 20000 字符 |
| 单 Agent | `MAX_TOOL_CALLS` | 8 次（达到后发 `warn` 提示，非强制终止） |
| 多 Agent | 返工轮次 | 3 轮 |
| 多 Agent | 无草稿保护 | 无 `draft` 不得 `review/finalize` |
| 技能 | 输入长度截断 | `max_input_chars` / `max_context_chars` |
| 记忆 | 摘要触发阈值 | `COMPACT_EVERY + KEEP_RECENT` |

LoopGuard 的检测项与严重级别（`meter_kb/loop_guard.py`）：

| 信号 | 含义 | 默认级别 | 恢复动作 |
| --- | --- | --- | --- |
| `timeout` | 运行耗时超阈值 | critical | `reset_context` |
| `context_overflow` | 上下文超阈值 | critical | `reset_context` |
| `too_many_steps` | 步数达上限 | critical | `finalize` |
| `repeat_tool` | 同一工具连续调用超限 | critical | `finalize` |
| `repeated_args` | 同工具同参数重复超限 | critical | `finalize` |
| `no_progress` | 连续 3 步输出完全一致 | warn | `finalize` |

触发时：写 `data/loop_alerts.jsonl`、打印 `[LOOP-GUARD]` 日志、上报 `loop_guard_{kind}` 指标，并向 SSE 推 `guard` 事件；critical 会中止本轮流。

---

## 八、关键设计权衡

### 8.1 为什么用 LangGraph 做状态机，而不是自己写 if/else

| 维度 | 自己写 if/else | LangGraph |
| --- | --- | --- |
| 状态管理 | 手写 dict，易漏字段 | `AgentState` + channel 自动归并 |
| 条件路由 | 多层嵌套，难测试 | `_route_after_supervisor()` 纯函数，可单测 |
| 持久化 | 自己序列化 | checkpointer 内建，重启可恢复 |
| 流式 | 自己拼事件 | 节点级事件 + 自定义 `_emit` |
| 可视化 | 无 | `GRAPH_SCHEMA` 可直接给前端渲染 |

代价：引入框架依赖、调试链路变长、需要理解 `StateGraph` 的 channel 语义。收益：**返工循环、终止条件、状态恢复**这些最容易写错的部分由框架保证。

### 8.2 为什么保留 ReAct 单 Agent

见 2.5。核心是**延迟、成本、失败面**三个词。多 Agent 不是「更高级」，而是「更贵但更稳」；把贵的留给复杂任务，把便宜的留给高频问答。

### 8.3 为什么用 MCP，而不是把工具硬编码在 Agent 里

| 维度 | 硬编码 | MCP |
| --- | --- | --- |
| 复用 | 只能本项目用 | 任意 MCP Client 可接，跨团队/跨语言 |
| 部署 | 与 AI 服务同进程 | 独立进程/独立服务，可单独扩缩容 |
| 升级 | 改代码 + 重启 AI 服务 | 升级 MCP Server 即可 |
| 故障隔离 | 工具崩溃拖垮 AI 服务 | 断连降级本地实现 |
| 成本 | 低 | 多一层进程/网络 |

本项目只把**无状态、纯规则**的 4 个工具放进 MCP，检索类工具留在本地。这个边界划得很关键：检索器依赖向量索引与闭包，硬塞进独立进程会带来序列化与状态同步问题。

### 8.4 为什么技能用 Markdown 而不是数据库/代码

- **业务专家可维护**：改判断口径不需要发版；
- **可 diff**：Git 管理，改动了什么一目了然；
- **可校验**：YAML frontmatter 结构固定，`schema.py` 能在加载时拦截非法配置；
- **可审计**：`checksum` 记录文件指纹，能定位「当时跑的是哪版」。

代价：不适合存大量结构化数据（如型号库），所以技能只放 SOP，数据放知识库。

### 8.5 为什么路由放在 Agent 之前

如果所有问题都进 Agent：

1. 时间/日期类问题也要调模型，浪费；
2. 域外问题会先查知识库再联网，延迟高；
3. 投标审核这类高风险流程可能被普通聊天误触发。

前置路由把「确定性判断」放在最前面，Agent 只处理真正需要多步推理的域内问题。

### 8.6 为什么记忆分 SQLite / SQL Server 两种后端

| 场景 | 选择 |
| --- | --- |
| 本地开发、单机演示、CI | SQLite，零外部依赖 |
| 生产多实例、已有 SQL Server 运维体系 | SQL Server，统一运维、连接池、多人并发 |

抽象在 `memory/runtime.py` 的 `open_checkpointer_and_memory()`，上层代码不感知后端差异。

---

## 九、部署拓扑

| 服务 | 端口 | 技术 | 说明 |
| --- | --- | --- | --- |
| 前端 | 5173 | React + Vite | 问答、技能中心、多 Agent、评测、配置、运维 |
| 后端网关 | 8080 | Spring Boot | JWT、角色/部门、业务 CRUD、转发 |
| AI 服务 | 8001 | FastAPI | 路由、RAG、Agent、技能、评测、MCP Client |
| MCP Server | 8765 | FastMCP | 4 个规则工具，stdio / streamable_http |
| Milvus | 19530 | 向量库 | `collection=meter_docs` |
| SQL Server | 1433 | 关系库 | 业务库 + 记忆后端（可选） |
| Redis | 6379 | 缓存 | 会话/缓存 |
| SearXNG | 8888 | 元搜索 | 域外联网 |

---

## 十、扩展指南

### 10.1 新增一个 Agent 工具

1. 在 `meter_kb/tools.py` 对应分组工厂里加 `@tool` 函数；
2. 把工具名加入 `TOOL_WHITELIST`；
3. 在 `validate_action()` 加参数规则；
4. 在 `SYSTEM_PROMPT` 里写清「什么时候用」；
5. 若是纯规则工具，考虑同步暴露到 `mcp_server.py` 并在 `mcp_client.py` 加本地降级。

### 10.2 新增一个多 Agent 节点

1. 在 `AgentState` 加字段（如 `material`）；
2. 写节点函数，返回 `dict` 增量；
3. 在 `build_graph()` 注册节点与边；
4. 在 `SupervisorDecision.next` 的 `Literal` 里加枚举；
5. 更新 `GRAPH_SCHEMA`，前端协作图自动生效。

### 10.3 新增一个记忆后端

1. 实现 `BaseCheckpointSaver`（参考 `memory/sql_checkpoint.py`）；
2. 实现归档层 `MemoryStore` 接口（参考 `memory/sql_store.py`）；
3. 在 `memory/runtime.py` 的工厂里加分支；
4. `config.MEMORY_BACKEND` 加枚举值。

---

## 十一、关键文件索引

| 关注点 | 文件 |
| --- | --- |
| 总体配置 | `meter_kb/config.py` |
| 单 Agent 组装 | `meter_kb/agent.py` |
| 工具实现 + 白名单 | `meter_kb/tools.py` |
| 多 Agent 状态图 | `meter_kb/multiagent/core.py` |
| 请求分流 | `meter-kb-platform/ai-service/services/routing.py` |
| Agent 流式翻译 | `meter-kb-platform/ai-service/services/agent_stream.py` |
| RAG 直答流式 | `meter-kb-platform/ai-service/services/rag_direct.py` |
| MCP Server | `meter_kb/mcp_server.py` |
| MCP Client | `meter_kb/mcp_client.py` |
| 三层记忆 | `meter_kb/memory/store.py`、`sql_checkpoint.py`、`runtime.py` |
| 可靠性 | `meter_kb/resilience.py`、`meter_kb/loop_guard.py` |
| 死循环防护接口 | `meter-kb-platform/ai-service/routers/loop_guard.py` |
| 可观测 | `meter_kb/observability.py` |
| 评测引擎 | `meter_kb/ragas_eval/`、`meter_kb/harness/` |
| 技能体系 | `meter_kb/skills/`（详见 `SKILLS.md`） |
| 压测 | `benchmark/`（20 并发 112 QPS、P95 246ms） |
| 测试 | `tests/`（147 passed，以 `pytest` 实际输出为准） |
