# TROUBLESHOOTING.md · Agent 体验问题排查流程

> 适用项目：项目 A「智衡 KnowledgeCore」电表垂直知识库 RAG 平台
> 适用角色：研发、运维、实施、客服二线
> 事实边界：本文所有接口、参数、文件路径均来自当前代码；如与实现不一致，**以代码为准**，并标注对应文件。

---

## 〇、排查原则

1. **先复现，再归因**：没有稳定复现，就不要改参数。
2. **一次只改一个变量**：否则无法判断是哪项优化生效。
3. **证据优先**：结论必须落到「哪条 SSE 事件 / 哪个指标 / 哪行日志 / 哪个 trace」。
4. **先路由、后召回、再生成**：大部分「答非所问」不是模型笨，而是问题根本没送到正确的检索/Agent 路径。
5. **改动必须回归**：任何调参都要用黄金集跑一次，防止「修好一个、坏了一片」。

---

## 一、分层排查决策树

```text
用户反馈：「答非所问 / 答错 / 太慢 / 不回答 / 反复循环 / 工具报错」
│
├─ ① 答非所问（问了 A 答 B）
│     ├─ 看 SSE route 事件：mode 是 rag 还是 agent？
│     ├─ 域外问题？→ 看 rerank 分数是否 ≥ 0.3（OUT_OF_DOMAIN_MIN_SCORE）
│     ├─ 命中技能？→ 看 skillId 是否是预期技能（触发词冲突）
│     ├─ 域内却走了联网？→ 看 is_meter_domain 判定
│     └─ 路由正确 → 转 ② 召回错
│
├─ ② 答错（事实错误 / 编造 / 数值错）
│     ├─ 检索片段里有答案吗？→ 有：转 ④ 生成错；没有：转 ② 召回错
│     ├─ 数值类（误差/合格判定）→ 看是否调用 calc_meter_error
│     └─ 引用对不上 → 看 citationAccuracy / hallucinationRate
│
├─ ③ 太慢（首字慢 / 整体慢）
│     ├─ 看 TTFT（kb_ttft_ms）→ 模型/网络
│     ├─ 看 kb_retrieval_latency_ms → 检索/rerank
│     ├─ 看工具步数 → 是否反复调工具
│     ├─ 多 Agent？→ 看节点数与返工轮次
│     └─ MCP？→ 看 MCP_CALL_TIMEOUT 与降级次数
│
├─ ④ 不回答（空回复 / 一直转圈 / 直接 error）
│     ├─ 有 error 事件？→ 看 message（递归超限/配额/LLM 402）
│     ├─ 无 done 事件？→ 看 recursion_limit / 线程锁
│     ├─ 技能？→ 看 confirmation_required
│     └─ 多 Agent？→ 看是否卡在 review/revise
│
├─ ⑤ 反复循环（同一工具调多次 / 评审返工不停）
│     ├─ 单 Agent：看 SSE `guard` 事件（kind/severity/action）
│     ├─ 看 data/loop_alerts.jsonl 与 GET /loop-guard/status
│     ├─ 单 Agent：MAX_TOOL_CALLS=8（告警）、recursion_limit=25
│     ├─ 多 Agent：iterations ≥ 3 强制定稿
│     └─ 工具参数反复非法 → validate_action 拦截但未修正
│
└─ ⑥ 工具报错（[动作被拦截] / MCP 工具错误 / 空结果）
      ├─ 看 tool 事件 valid=false 的 reason
      ├─ 看 data/mcp_audit.jsonl
      ├─ 看 kb_tool_failures_total{reason}
      └─ 看是否 MCP 断连降级
```

---

## 二、Step 1：复现与信息收集

### 2.1 必须记录的信息

| 字段 | 为什么重要 | 从哪拿 |
| --- | --- | --- |
| 问题原文 | 触发词、域内/域外判定都依赖原文 | 用户/前端 |
| `mode` | `fast/deep/auto` 决定检索与是否走 Agent | 请求体 |
| `thread_id` | 记忆隔离、并发锁、历史上下文 | 请求体 |
| 发生时间 | 对齐日志、审计、trace | 前端时间戳 |
| 是否域外 | 决定走知识库还是联网 | `is_meter_domain()` / route 事件 |
| 是否命中技能 | 决定工具白名单与输出模板 | route 事件的 `skillId` |
| 是否多 Agent | 决定排查节点还是排查工具 | `/agents/run` 或 `/chat` |
| 附件 | 附件会拼进问题，可能稀释检索 | 请求体 `attachments` |
| 用户角色/部门 | 技能权限、审计归属 | 请求体 `role/department` |
| 用户反馈类型 | 决定走哪条决策树分支 | 人工标注 |

### 2.2 复现命令

**普通问答（SSE）**

```bash
curl -N -X POST http://localhost:8001/chat \
  -H "Content-Type: application/json" \
  -d '{
    "thread_id": "debug-20261226-01",
    "question": "Err-52 报警怎么排查",
    "mode": "auto",
    "user_id": "u001",
    "username": "zhangsan",
    "role": "USER",
    "department": "运维部"
  }'
```

**多 Agent（SSE）**

```bash
curl -N -X POST http://localhost:8001/agents/run \
  -H "Content-Type: application/json" \
  -d '{"task":"对比 DL/T 645 与 DL/T 698 的帧结构差异","mode":"deep"}'
```

**技能运行（SSE）**

```bash
curl -N -X POST http://localhost:8001/skills/fault_diagnosis/run \
  -H "Content-Type: application/json" \
  -d '{"inputs":{"symptom":"Err-52 报警","meter_model":"DTZY341"},"confirmed":false}'
```

### 2.3 复现三原则

1. **固定 `thread_id`**：新开线程会丢掉历史上下文，可能掩盖「上下文污染」类问题；排查上下文问题时必须复现原线程。
2. **保留原始 SSE**：把 `route` / `tool` / `error` / `done` 事件原样存下来，不要用前端渲染后的文本代替。
3. **单变量**：先只改 `mode`（fast ↔ deep ↔ auto），再改检索参数，最后才改提示词。

---

## 三、Step 2：六类根因定位

### ① 路由错

**典型现象**

- 电表问题被当成域外，走了联网；
- 域外问题被知识库「强行回答」，答非所问；
- 命中错误技能（触发词冲突）；
- 投标审核被普通对话自动执行（或反之被拦截）。

**定位方法**

看 SSE 的第一条 `route` 事件：

```json
{"type":"route","mode":"rag","files":["...pdf"],"reason":"域外问题，但知识库内容相关（rerank 0.42），优先用知识库回答"}
```

判据：

| 现象 | 判据 |
| --- | --- |
| 域外却走了知识库 | `reason` 含「rerank ≥ 0.3」；分数来自 `rerank_relevance()` |
| 域内却走了联网 | `is_meter_domain()` 返回 False；检查 `meter_kb/domain.py` 关键词 |
| 技能命中错误 | route 事件 `skillId` 不是预期；看 `registry.match()` 的触发词命中数 |
| 投标审核未自动执行 | `bid_review.human_review.required=true`，路由层主动拦截 |

**关键参数**

- `OUT_OF_DOMAIN_MIN_SCORE = 0.3`（`meter_kb/config.py`）
- `registry.match(question, principal, for_route=True)` 会跳过需确认技能

### ② 召回错

**典型现象**

- 回答「知识库暂无相关依据」，但文档里明明有；
- 引用的片段是无关段落；
- 同一问题有时能召回、有时不能。

**定位方法**

1. **直接打结构化检索接口**（不经过 Agent，排除生成干扰）：

```bash
curl -X POST http://localhost:8001/search/structured \
  -H "Content-Type: application/json" \
  -d '{"question":"DL/T 645 读数据帧格式","mode":"deep","k":5}'
```

看返回的 `sources[].file / chunk_id / score / snippet`。

2. **跑检索评测**：

```bash
python -m meter_kb.harness.cli run \
  --target retrieval --dataset meter_golden_v1 \
  --metrics recallAtK,mrr,precisionAtK,ndcgAtK \
  --concurrency 4 --mode fast --k 5
```

3. **看指标**：

| 指标 | 含义 | 低说明 |
| --- | --- | --- |
| `recallAtK` | 期望文档在 top-k 的命中比例 | 根本召不回来 |
| `mrr` | 首个命中的名次倒数 | 召回了但排太靠后 |
| `precisionAtK` | top-k 中命中期望文档的比例 | 噪声太多 |
| `ndcgAtK` | 排序质量 | 相关文档排序差 |

**常见原因**

- 切块过大/过小，答案被切碎；
- Embedding 模型与文档语言/领域不匹配；
- 索引版本未切换（`data/version_state.json`）；
- 子母块展开配置不当（`PARENT_CHILD.chunk_size`）；
- 文件未入库或格式不支持（`.doc` 不在 `SUPPORTED_EXTS`）。

### ③ 上下文错

**典型现象**

- 答案用了错误的旧信息（上下文污染）；
- 长文档后半段内容「看不见」；
- 技能输入被截断，用户不知道；
- 多轮对话里前面说的条件后面忘了。

**定位方法**

| 检查点 | 位置 |
| --- | --- |
| 技能检索上下文上限 | `retrieval.max_context_chars`（默认 6000） |
| 技能输入上限 | `limits.max_input_chars`（如 24000/12000/4000） |
| 附件总长度 | `MAX_ATTACHMENT_CHARS=20000` |
| Token 上下文预算 | `TOKEN_METER.context_token_budget=6000` |
| 子母块展开 | `PARENT_CHILD.chunk_size=2048` |
| 记忆压缩 | `COMPACT_EVERY=3`、`KEEP_RECENT=2` |

**判据**

- 输入被截断时，`validate_inputs()` 会追加「…（内容超长已截断，原长 N 字）」；
- 检索片段过长时，`build_retrieval_context()` 会追加「…（知识库片段过长已截断）」；
- 记忆压缩后，第一条消息是 `【历史摘要】...`，再往前的事实可能已丢失。

### ④ 生成错

**典型现象**

- 编造标准条款号、故障码、型号；
- 数值算错（误差、合格判定）；
- 结论与引用片段矛盾；
- 同一问题多次回答不一致。

**定位方法**

1. **看引用指标**：

| 指标 | 含义 | 阈值参考 |
| --- | --- | --- |
| `citationAccuracy` | 回答句子被检索上下文支撑的比例 | 越高越好 |
| `hallucinationRate` | 1 − 引用准确率 | 越低越好 |
| RAGAS `faithfulness` | 答案与证据的一致性 | 门禁 ≥ 0.70 |
| RAGAS `answer_relevancy` | 答案对问题的相关性 | 门禁 ≥ 0.70 |
| RAGAS `answer_correctness` | 与标准答案的一致性 | 门禁 ≥ 0.60 |

2. **数值类问题**：确认是否调用了 `calc_meter_error`；若模型自己算，属于工具未触发/白名单未配置。
3. **温度**：技能 `llm.temperature=0.1`；主 Agent 若被调高，会放大漂移。

### ⑤ 工具错

**典型现象**

- 返回「[动作被拦截] 问题过长（>200 字）」；
- 「工具 xxx 不在白名单」；
- 「【MCP 工具错误】...」；
- 工具返回空结果，模型编了一个。

**定位方法**

1. **看 SSE `tool` 事件**：

```json
{"type":"tool","name":"search_meter_kb","args":"...","step":1,"valid":false,"reason":"问题过长（>200 字）"}
```

2. **看指标**：

```text
kb_tool_calls_total{tool="..."}
kb_tool_failures_total{tool="...",reason="..."}
```

3. **看 MCP 审计**：

```bash
tail -n 50 data/mcp_audit.jsonl
```

4. **看白名单**：`TOOL_WHITELIST`（12 个）；技能场景还要看 `skill.allowed_tools`。

**常见原因**

- 参数超长/格式不对（非十六进制、等级不存在）；
- 工具不在技能白名单（结构性隔离）；
- MCP 断连，已降级本地实现；
- 域内调用 `web_search` 被拦截（`domain != "out"`）。

### ⑥ 循环 / 超时

**典型现象**

- 同一工具反复调用，输出一直没结束；
- 多 Agent 一直 `review → revise`；
- 前端一直转圈，没有 `done`；
- 直接报「Agent 执行中断：...」。

**定位方法**

| 保护 | 值 | 触发表现 |
| --- | --- | --- |
| `AGENT_RECURSION_LIMIT` | 25 步 | `Agent 执行中断：...` |
| `LoopGuard.max_steps` | 12 步 | `guard` 事件 `kind=too_many_steps`，`action=finalize` |
| `LoopGuard.max_same_tool` | 4 次 | `guard` 事件 `kind=repeat_tool`，`action=finalize` |
| `LoopGuard.max_same_args` | 3 次 | `guard` 事件 `kind=repeated_args`，`action=finalize` |
| `LoopGuard.timeout_s` | 180s | `guard` 事件 `kind=timeout`，`action=reset_context` |
| `LoopGuard.max_output_chars` | 20000 字符 | `guard` 事件 `kind=context_overflow`，`action=reset_context` |
| `MAX_TOOL_CALLS` | 8 次 | 发 `warn`「工具调用已达 8 次上限」（提示性质，非强制终止） |
| 多 Agent 返工 | 3 轮 | 第 3 轮后强制 `finalize` |
| 无草稿保护 | — | 无 `draft` 时 `review/finalize` 转 `write` |
| 会话锁 | 非阻塞 | 「当前会话正在回答中，请稍候」 |

**判据**

- 出现 `guard` 事件 → 先看 `signal.kind` 与 `action`，再对照 `data/loop_alerts.jsonl`；
- 多 Agent 的 `dispatch` 事件里 `next=revise` 连续出现 3 次 → 触发强制定稿；
- 单 Agent 的 `tool` 事件 `step` 持续增加且 `name` 重复 → 工具循环；
- 没有 `done` 且有 `error` → 看 `error.message`。

---

## 四、Step 3：验证命令

### 4.1 评测接口（RAGAS）

```bash
# 数据集列表
curl http://localhost:8001/eval/ragas/datasets

# 跑一次评测（用已有数据集）
curl -X POST http://localhost:8001/eval/ragas/run \
  -H "Content-Type: application/json" \
  -d '{"datasetId":"<dataset_id>","mode":"deep","k":5,"ragas":true}'

# 历史与报告
curl "http://localhost:8001/eval/ragas/runs?limit=10"
curl "http://localhost:8001/eval/ragas/runs/<run_id>/report"
curl "http://localhost:8001/eval/ragas/runs/<run_id>/metrics"

# 质量门禁规则（查看当前配置；单次评测的通过情况在 run 报告里）
curl "http://localhost:8001/eval/ragas/gate"

# 多版本对比
curl "http://localhost:8001/eval/ragas/compare?run_ids=<run_a>,<run_b>"
```

> `ragas=true` 会调用 LLM-as-judge，额度不足时可传 `false` 跑纯离线指标。

### 4.2 Harness CLI（离线指标 / 门禁）

```bash
# 看已注册指标 / 目标 / 数据集
python -m meter_kb.harness.cli metrics
python -m meter_kb.harness.cli targets
python -m meter_kb.harness.cli datasets

# 跑检索评测
python -m meter_kb.harness.cli run \
  --target retrieval --dataset meter_golden_v1 \
  --metrics recallAtK,mrr,precisionAtK,ndcgAtK,hitAtK \
  --concurrency 4 --mode fast --k 5

# 跑端到端 RAG 评测
python -m meter_kb.harness.cli run \
  --target rag --dataset meter_golden_v1 \
  --metrics recallAtK,mrr,bleu,rougeL,citationAccuracy,hallucinationRate \
  --concurrency 4 --mode deep --k 5

# 历史对比与门禁
python -m meter_kb.harness.cli list
python -m meter_kb.harness.cli compare --ids exp_a,exp_b
python -m meter_kb.harness.cli gate --run exp_b --baseline exp_a
```

默认门禁规则（`harness/cli.py`）：

```json
{"min":{"recallAtK":0.5},"max_drop":{"recallAtK":0.05,"mrr":0.05}}
```

### 4.3 检索调试

```bash
# 结构化来源（推荐，返回 file/chunk_id/score/snippet）
curl -X POST http://localhost:8001/search/structured \
  -H "Content-Type: application/json" \
  -d '{"question":"三相表不计量怎么排查","mode":"deep","k":10}'

# 文件级检索（按文件聚合，每个文件取最高分块）
curl -X POST http://localhost:8001/search \
  -H "Content-Type: application/json" \
  -H "X-Internal-Key: <internal_key>" \
  -d '{"query":"三相表不计量怎么排查","mode":"deep","scope":"content"}'
```

> `/search` 挂在 `knowledge.router` 上，包含时需要 `require_internal` 依赖；内网直连时按实际鉴权配置传头。

### 4.4 Trace 查询

```bash
# 最近调用轨迹
curl "http://localhost:8001/trace/recent?limit=20"

# 轨迹统计
curl "http://localhost:8001/trace/stats"
```

- 落库路径：`data/trace.db`（可用 `TRACE_DB_PATH` 覆盖）；
- 字段：`run_id / question / started_at / duration_ms / spans_json`；
- `spans_json` 含节点、模型 token、工具调用与成败，可定位「慢在哪一步」。

### 4.5 日志与审计

```bash
# 技能审计
tail -n 50 data/skills/skill_audit.jsonl

# MCP 审计
tail -n 50 data/mcp_audit.jsonl

# 服务日志（容器）
docker compose logs --tail=200 ai-service

# 关键词过滤（示例）
docker compose logs --tail=500 ai-service | grep -E "精排|记忆整理|动作被拦截|MCP|Traceback"
```

### 4.6 可观测指标

```bash
curl http://localhost:8001/metrics          # Prometheus 文本
curl http://localhost:8001/metrics/summary  # JSON 汇总（TTFT/请求错误率等）
```

关键指标：

| 指标 | 用途 |
| --- | --- |
| `kb_ttft_ms` | 首 token 延迟 |
| `kb_llm_latency_ms` | LLM 总延迟 |
| `kb_retrieval_latency_ms` | 检索延迟（按 mode） |
| `kb_retrieval_chunks` | 单次检索块数 |
| `kb_tool_calls_total` / `kb_tool_failures_total` | 工具调用量与失败 |
| `kb_tokens_total` | token 消耗 |
| `kb_requests_total` | 请求数与错误率 |

### 4.7 死循环防护（LoopGuard）

```bash
# 当前阈值 + 最近告警
curl http://localhost:8001/loop-guard/status

# 回放一组步骤，验证会不会触发、触发后建议什么动作
curl -X POST http://localhost:8001/loop-guard/simulate \
  -H "Content-Type: application/json" \
  -d '{
    "steps": [
      {"tool":"search_meter_kb","args":{"question":"Err-52"},"output":"..."},
      {"tool":"search_meter_kb","args":{"question":"Err-52"},"output":"..."},
      {"tool":"search_meter_kb","args":{"question":"Err-52"},"output":"..."},
      {"tool":"search_meter_kb","args":{"question":"Err-52"},"output":"..."}
    ]
  }'

# 告警落盘
tail -n 50 data/loop_alerts.jsonl
```

`GET /loop-guard/status` 返回 `enabled / config / alertsPath / recentAlerts`；`POST /loop-guard/simulate` 返回 `signals`、每条的 `recovery` 与 `abort`、以及 `snapshot`。

---

## 五、Step 4：优化手段（按根因）

### 5.1 调优对照表

| 根因 | 手段 | 参数/位置 | 回归指标 |
| --- | --- | --- | --- |
| 路由错（域外误判） | 调域外阈值 | `OUT_OF_DOMAIN_MIN_SCORE`（0.3） | 域内/域外分类准确率、用户反馈 |
| 路由错（技能误命中） | 收紧/扩充触发词 | `SKILL.md` 的 `triggers` | `registry.match` 命中准确率 |
| 路由错（投标误触发） | 保持 `human_review.required=true` | `bid_review/SKILL.md` | 拦截率、合规检查 |
| 召回错（召不回） | 调大 `retrieve_top_k` / 切 block | `RETRIEVE_MODES` | `recallAtK` |
| 召回错（噪声多） | 开 rerank / 调 `rerank_top_k` | `RETRIEVE_MODES.deep` | `precisionAtK`、`ndcgAtK` |
| 召回错（术语不匹配） | 知识库补术语表/同义词段落并入库 | `data/docs/` | `recallAtK`、人工抽检 |
| 召回错（文件缺失） | 重新入库 / 检查格式 | `SUPPORTED_EXTS`、`versioning.py` | 入库成功率、`kb_documents_total` |
| 上下文错（截断） | 调 `max_context_chars` / `max_input_chars` | `SKILL.md` 的 `retrieval/limits` | 截断提示率、答案完整度 |
| 上下文错（污染） | 新开会话 / 调 `COMPACT_EVERY` / `KEEP_RECENT` | `config.py` | 多轮一致性抽检 |
| 上下文错（母块过大） | 调 `PARENT_CHILD.chunk_size` | `config.py` | `recallAtK`、上下文 token |
| 生成错（编造） | 强化「只依据片段」提示词 | `SYSTEM_PROMPT` / `SKILL.md` 正文 | `citationAccuracy`、`hallucinationRate` |
| 生成错（数值） | 强制走 `calc_meter_error` | `tools.py`、技能 `allowed_tools` | 数值准确率抽检 |
| 生成错（漂移） | 降温度到 0.1 | `SKILL.md` 的 `llm.temperature` | 多次回答一致性 |
| 工具错（参数非法） | 改工具说明/参数约束 | `tools.py` 的 docstring、`validate_action` | `kb_tool_failures_total` |
| 工具错（不在白名单） | 补 `allowed_tools` / `TOOL_WHITELIST` | `SKILL.md`、`tools.py` | 技能运行成功率 |
| 工具错（MCP 断连） | 看 `MCP_ENABLED/URL`，确认降级 | `mcp_client.py` | `fallbacks` 指标 |
| 循环/超时 | 调 `recursion_limit` / `MAX_TOOL_CALLS` | `config.py` | 中断率、平均步数 |
| 循环/超时（LoopGuard） | 调 `max_steps` / `max_same_tool` / `max_same_args` / `timeout_s` | `config.LOOP_GUARD`、`/loop-guard/status` | `guard` 事件数、`data/loop_alerts.jsonl` |
| 循环/超时（多 Agent） | 调返工上限（3） | `multiagent/core.py` | 返工轮次、任务成功率 |
| 太慢（首字） | 换模型/降 `num_output`/关 thinking | `config.CHAT` | `kb_ttft_ms` |
| 太慢（检索） | 调 top_k / 关 rerank / 换 mode | `RETRIEVE_MODES` | `kb_retrieval_latency_ms` |
| 太慢（多步） | 减少工具数 / 合并步骤 | 提示词、工具集 | 平均步数、P95 |

### 5.2 调参的安全边界

- **`retrieve_top_k` 不是越大越好**：噪声块会稀释注意力，还会推高 token；
- **rerank 不是必开**：`fast` 模式不精排是为了延迟；只有在 `recallAtK` 够、`precisionAtK` 低时才开；
- **`recursion_limit` 不是越高越好**：调高只是让失控更晚被截断，成本更高；
- **温度不是越低越好**：0.1 适合结构化输出；创意类任务可适当调高，但电表领域不建议。

### 5.3 回归验证的标准动作

```text
1. 记录基线：跑一次 harness retrieval + rag，保存 experiment_id
2. 只改一个参数
3. 再跑一次，得到新 experiment_id
4. compare 两次结果
5. gate：当前 vs 基线
6. 若 gate 不通过，回滚参数，换下一种手段
```

```bash
python -m meter_kb.harness.cli compare --ids <baseline_id>,<new_id>
python -m meter_kb.harness.cli gate --run <new_id> --baseline <baseline_id>
```

---

## 六、Step 5：复盘与黄金集沉淀

### 6.1 闭环

```text
线上问题
  → 复现（固定 thread_id / mode / 输入）
  → 定位（六类根因）
  → 修复（调参 / 改提示词 / 加工具 / 补知识库）
  → 回归（harness + RAGAS 门禁）
  → 沉淀（新增黄金集用例）
  → 下次改动前自动回归
```

### 6.2 如何把一次故障变成评测用例

黄金集用例结构（对应 `RagasCaseIn`）：

```json
{
  "id": "fault-err52-001",
  "group": "故障诊断",
  "question": "Err-52 报警怎么排查？",
  "expectedAnswer": "先确认电表型号与报警灯状态；Err-52 通常与……；按……步骤排查；涉及带电操作需……",
  "expectedDocs": ["电表故障码手册.pdf", "运维FAQ.docx"],
  "tags": ["故障", "Err-52", "运维"],
  "difficulty": "normal",
  "notes": "2026-12-26 用户反馈：回答未给出安全提醒，已修复提示词"
}
```

新增方式：

```bash
curl -X POST http://localhost:8001/eval/ragas/datasets \
  -H "Content-Type: application/json" \
  -d '{
    "name": "电表故障黄金集",
    "version": "1.1",
    "description": "补充 Err-52 安全提醒用例",
    "cases": [
      {
        "id": "fault-err52-001",
        "group": "故障诊断",
        "question": "Err-52 报警怎么排查？",
        "expectedAnswer": "……",
        "expectedDocs": ["电表故障码手册.pdf"],
        "tags": ["故障"],
        "difficulty": "normal",
        "notes": "……"
      }
    ]
  }'
```

### 6.3 复盘模板

| 项 | 内容 |
| --- | --- |
| 问题现象 | 用户原话 + 截图/SSE |
| 影响范围 | 哪些用户/哪些问法/持续多久 |
| 复现条件 | `thread_id` / `mode` / 输入 |
| 根因分类 | 路由/召回/上下文/生成/工具/循环 |
| 证据 | route 事件、检索 sources、指标、日志行 |
| 修复动作 | 改了什么参数/提示词/知识库 |
| 回归结果 | 新 experiment_id + gate 结论 |
| 沉淀用例 | 新增 case id |
| 待办 | 是否要加工具/改架构 |

---

## 七、速查表：现象 → 最可能根因 → 一句话修复

| # | 现象 | 最可能根因 | 一句话修复 |
| --- | --- | --- | --- |
| 1 | 电表问题被联网回答 | 域外误判 / 阈值过低 | 调高 `OUT_OF_DOMAIN_MIN_SCORE`，或补 `is_meter_domain` 关键词 |
| 2 | 域外问题被知识库硬答 | 域外阈值过低 | 调高 `OUT_OF_DOMAIN_MIN_SCORE`，让 rerank 分数卡住 |
| 3 | 命中了错误技能 | 触发词冲突 | 收紧 `SKILL.md` 的 `triggers`，加更具体的短语 |
| 4 | 投标审核在聊天里被拦截 | 设计如此（需人工确认） | 引导到「投标合规审核」菜单，不是 bug |
| 5 | 回答「知识库暂无相关依据」但文档有 | 召回失败 | 先 `/search/structured` 验证，再调 `retrieve_top_k`/补术语 |
| 6 | 引用了无关段落 | top-k 噪声 | 开 rerank / 调 `rerank_top_k` / 提高阈值 |
| 7 | 长文档后半段「看不见」 | 切块/母块配置 | 调 `PARENT_CHILD.chunk_size`，或重新切块入库 |
| 8 | 输入被截断，用户不知道 | 超过 `max_input_chars` | 调大上限，或提示用户分段提交 |
| 9 | 多轮对话忘了前面条件 | 记忆压缩/线程不对 | 固定 `thread_id`；调 `KEEP_RECENT`；必要时重开线程 |
| 10 | 编造标准条款号 | 生成无约束 | 强化提示词「无法确认标注需核对」，补知识库依据 |
| 11 | 误差算错 / 合格判定错 | 没走规则工具 | 把 `calc_meter_error` 加入技能 `allowed_tools`，提示词强制调用 |
| 12 | 同一问题多次回答不一致 | 温度过高/检索不稳定 | 温度降到 0.1；固定 `mode`；看 `recallAtK` 稳定性 |
| 13 | 工具返回「[动作被拦截] 问题过长」 | 参数超长 | 缩短 `question`（≤200 字），或改工具说明让模型摘要 |
| 14 | 「工具 xxx 不在白名单」 | 技能 `allowed_tools` 未配 | 在 `SKILL.md` 补工具名，重新 `reload` |
| 15 | 「【MCP 工具错误】...」 | MCP 断连/超时 | 看 `data/mcp_audit.jsonl`；确认降级本地实现是否生效 |
| 16 | 域内调用 `web_search` 被拦截 | `domain != "out"` | 设计如此；改用知识库工具 |
| 17 | 一直转圈没有 `done` | 递归超限/会话锁 | 看 `error.message`；查 `/loop-guard/status` 与 `data/loop_alerts.jsonl`；必要时调 `recursion_limit` 或等上一轮结束 |
| 18 | 同一工具反复调用 | 工具循环 | 看 `guard` 事件 `kind=repeat_tool`；调 `max_same_tool` 或改工具说明让模型先判断是否已够 |
| 19 | 多 Agent 一直返工 | 评审标准过严 | 调返工上限（3）或改 `Critique` 提示词，明确「通过」条件 |
| 20 | 首字很慢 | 模型/网络/检索慢 | 看 `kb_ttft_ms`；换模型或降 `num_output`；必要时切 `fast` |
| 21 | 整体慢但首字正常 | 工具步数多/rerank 慢 | 看平均步数与 `kb_retrieval_latency_ms`；减工具/关 rerank |
| 22 | 技能一直提示「需人工确认」 | `human_review.required=true` | 前端勾选确认并传 `confirmed=true`，且确认人角色在 `approver_roles` |
| 23 | 技能返回「技能未启用」 | 状态不是 active | `POST /skills/{id}/status` 设 `active`，或看 `skill_state.json` 覆盖 |
| 24 | 技能输出突然消失 | 降级触发 | 看 `skill_audit.jsonl` 的 `action=fallback`，按 `strategy` 处理 |

---

## 八、常见「伪故障」清单

| 现象 | 实际原因 | 处理 |
| --- | --- | --- |
| 技能中心看不到某技能 | `status` 非 active 或 `can_use` 拒绝 | 看 `/skills` 的 `usable` / `access_reason` |
| 多 Agent 页没有轨迹 | 只调了 `/chat`，没调 `/agents/run` | 多 Agent 是独立入口 |
| 评测指标为空 | 索引未就绪 / `ragas=false` / judge 额度不足 | 看 `/eval/ragas/status` |
| `/metrics` 只有注释 | 未安装 `prometheus_client` | 服务降级运行，不影响功能 |
| MCP 工具名能调用但返回本地结果 | MCP 断连已降级 | 看 `mcp_client.status()` 的 `connected` |
| 检索能召回但答案没引用 | 生成未遵循提示词 | 看 `citationAccuracy`，强化引用要求 |

---

## 九、关键文件与接口索引

| 关注点 | 位置 |
| --- | --- |
| 分流逻辑 | `meter-kb-platform/ai-service/services/routing.py` |
| 域内判定 | `meter_kb/domain.py` |
| 检索与 rerank | `meter_kb/retriever.py` |
| 检索配置 | `meter_kb/config.py` 的 `RETRIEVE_MODES` |
| 工具与校验 | `meter_kb/tools.py` |
| 技能运行时 | `meter_kb/skills/runtime.py`、`registry.py`、`governance.py` |
| 多 Agent 图 | `meter_kb/multiagent/core.py` |
| 记忆压缩 | `meter_kb/memory/store.py` |
| 死循环防护 | `meter_kb/loop_guard.py`、`/loop-guard/status`、`data/loop_alerts.jsonl` |
| MCP 审计 | `data/mcp_audit.jsonl` |
| 技能审计 | `data/skills/skill_audit.jsonl` |
| Trace | `data/trace.db`、`GET /trace/recent` |
| RAGAS | `meter_kb/ragas_eval/`、`/eval/ragas/*` |
| Harness | `meter_kb/harness/`、`python -m meter_kb.harness.cli` |
| 可观测 | `meter_kb/observability.py`、`/metrics`、`/metrics/summary` |
| 压测 | `benchmark/`（20 并发 112 QPS、P95 246ms） |
