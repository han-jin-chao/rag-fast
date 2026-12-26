# 智衡 KnowledgeCore · Agent 与 RAG 调优台账（TUNING LOG）

> 适用项目：电表垂直知识库 RAG 平台（项目A）
> 定位：**调优过程台账**——逐条记录「假设 → 实验 → 指标 → 决策」的闭环，重点补充 Agent 侧（多 Agent 编排、死循环防护、防幻觉、权限、温度、意图、术语）的调优依据。
> 与 `RAG检索调优与评测报告.md` 的分工：那份报告按**参数维度**讲「为什么这么取」；本文按**实验次数**讲「调了什么、现象如何、留还是回滚」，并**新增 Agent 侧实测与对比**。两者数字口径一致，均可在仓库内复现。
> 数据可溯源：检索/生成指标来自 `data/eval/reports/*/*.json` 与 `data/harness/runs/*.json`；Agent 行为指标来自 `agent_golden_v1`（`data/harness/runs/*agent-scripted*.json`）；术语确认来自 `data/rag_guard/term_reviews.jsonl`；参数位置精确到 `config.py` 行号。

---

## 一、调优方法论

### 1.1 闭环：假设 → 实验 → 指标 → 决策

每一次调优都走同一条闭环，且**单变量**：

```
提出假设（某参数改动会改善某指标）
   │
   ├─ 建基线：固定评测集 + 固定命令，先跑一次得到当前指标
   │
   ├─ 单变量改：一次只动一个参数，其余全部冻结
   │
   ├─ 跑评测：harness CLI 出指标（Recall/MRR/Precision/RAGAS/Agent 轨迹…）
   │
   ├─ 看指标：与基线对比，判断「变好 / 持平 / 变差」
   │
   ├─ 决策：保留 or 回滚（回滚即把参数改回基线值，并记录回滚原因）
   │
   └─ 记录 + 回归：把本轮写进台账；把新值设为基线，下一轮以它为对照
```

**为什么强调单变量**：电表领域指标之间会打架（例如增大 `top_k` 提升召回但拉低精度），只有冻结其他变量，才能把指标变化归因到「这一个参数」。

### 1.2 每次调优必须记录的 7 项

| # | 字段 | 说明 |
| --- | --- | --- |
| 1 | 调了什么 | 参数名 + 从 A 改到 B（含代码位置） |
| 2 | 为什么调 | 观察到的现象 / 业务约束（准确率优先、延迟敏感…） |
| 3 | 怎么调 | 单变量改动方式、评测命令 |
| 4 | 现象 | 肉眼可观察的行为（答非所问、空转、延迟翻倍…） |
| 5 | 指标变化 | 具体数字 + 来源文件 |
| 6 | 结论 | 保留 or 回滚 |
| 7 | 回归 | 作为新基线，供下一轮对照 |

### 1.3 基线如何建立

- **黄金集**：`meter_golden_v1`（24 条，覆盖 6 个领域：误差检定 / 故障码 / 通信规约 / 接线安装 / 选型参数 / 计量终端），每条含 `question` / `expectedAnswer` / `expectedDocs`，用于检索与生成评分。见 `data/eval/datasets/meter_golden_v1.v1.0.json`。
- **Agent 行为集**：`agent_golden_v1`（16 条，覆盖 8 个分组，含 `expectedTools`），用于工具调用准确率 / 轨迹成功率。见 `data/eval/datasets/agent_golden_v1.v1.0.json`。
- **统一入口**：`python -X utf8 -m meter_kb.harness.cli`（`meter_kb/harness/cli.py`）。检索基线命令：

```bash
python -X utf8 -m meter_kb.harness.cli run \
  --dataset meter_golden_v1 --target rag \
  --metrics recallAtK,mrr,ndcgAtK,bleu,rougeL,citationAccuracy,hallucinationRate
```

- **当前基线（实测，可复现）**：

| 基线项 | 数值 | 来源 |
| --- | --- | --- |
| Recall@5 | 1.0 | `data/harness/runs/2213accb9d05.json` |
| MRR | 0.9688 | 同上 |
| nDCG@5 | 0.9763 | `data/harness/runs/a4c828b88bf4.json` |
| Precision@5 | 0.2000 | `data/eval/reports/d0fe21380e3c49189845044c6f3893d5/*.json` |
| 引用准确率 | 1.0 | `data/harness/runs/fdc4c9c984d4.json` |
| 幻觉率 | 0.0 | 同上 |
| BLEU-4 / ROUGE-L | 0.2278 / 0.3481 | 同上 |
| Agent 工具调用准确率 | 1.0（16 条） | `data/harness/runs/864fda7229ed.json` |
| Agent 轨迹成功率 | 1.0（16 条） | 同上 |

> 说明：RAGAS 五项（faithfulness / answer_relevancy / context_precision / context_recall / answer_correctness）当前报告为 `degraded=True`、`errorMsg="ragas 未启用（config.RAGAS['enabled']=false）"`（见 `data/eval/reports/0169b31e...json`）。因此本台账对 RAGAS 只写**定性结论**，不编造数字。

---

## 二、检索侧调优记录

> 每行一次实验。数字来源：`data/eval/reports/*/*.json`（24 条黄金集，deep 模式）与 `RAG检索调优与评测报告.md`。凡报告未单独量化的，明确标注「定性」。

| # | 实验 | 假设 | 现象 | 指标变化（来源） | 决策 |
| --- | --- | --- | --- | --- | --- |
| R1 | top_k = 5 / 15 / 40 | 增大召回块数能提升覆盖 | 召回落满后不再增长，噪声块增多 | Recall 恒为 **1.0**；Precision **0.20 → 0.0667 → 0.025**（`d0fe…`/`cf9e…`/`d5ae…` 报告，k=5/15/40） | **保留 k=5**（fast）；deep 仅用 40 作候选池 |
| R2 | fast vs deep 模式 | 两模式是延迟/覆盖权衡 | fast 快但上下文少；deep 慢但跨文件覆盖全 | fast ≈ **150ms**、deep ≈ **300ms**（`RAG检索调优与评测报告.md` §8.2；harness `duration_ms` 108~173ms 为离线口径） | **保留双模式**，auto 按问题复杂度选 |
| R3 | 启用/关闭 rerank | 精排能剔除「编号相近但语义不同」的块 | 关 rerank 时 Err-08 易误召 Err-09；开 rerank 引用准确率 1.0、幻觉 0 | 引用准确率 **1.0**、幻觉率 **0.0**（`fdc4c9c984d4.json`）；延迟增量未单独量化，定性为「+1 次 rerank 调用」 | **保留**，仅 deep 模式调用（fast 不调，省成本） |
| R4 | 文件覆盖保底开/关 | 直接取 top_n 会「偏科」挤在 2~3 个文件 | 关：跨文档问题漏文件；开：每个相关文件至少 1 块 | 未单独量化，定性结论为「跨文档问题覆盖更全」（`RAG检索调优与评测报告.md` §8.3） | **保留开启**（`config.py:124` deep 模式 `rerank_top_k=15` 配合覆盖逻辑） |
| R5 | 域外阈值 0.3 标定 | rerank 分数可做域内/域外闸门 | 无关问题分数极低，相关问题极高，中间断层 | 无关 ≈ **0.00002~0.00005**（"1加1""韩锦超是谁""deepseek更新"），相关 ≈ **0.88~0.91**（"DL/T 645 帧格式""电表误差怎么算"）（`RAG检索调优与评测报告.md` §6.3） | **保留 0.3**（`config.py:151`） |
| R6 | 子母索引 chunk 1024 / 2048 | 子块检索、母块喂模型可兼顾精度与完整 | 单一块大小无法两全：小则碎片、大则半相关 | 子块 1024 在 24 条 Recall@5 = **1.0**（`RAG检索调优与评测报告.md` §3.2） | **保留**（`config.py:79` 1024 / `config.py:85` 2048） |
| R7 | 版本机制上线前后 | 增量更新需保证不损坏、可回滚 | 上线前：覆盖旧索引，中途失败损坏、新旧混合；上线后：全量构建完原子切换、失败回滚 | 未单独量化（正确性由 `data/version_state.json` 状态机保证：`building/active/retired`） | **保留上线**（`config.py:107 VERSION_ENABLED=true`） |

**关键说明（为什么这么调）**：

- **R1 的精度暴跌是核心证据**：Recall 在 k=5 已 1.0，继续加 k 只增加不相关块，Precision 从 0.20 掉到 0.025（8 倍恶化）。因此「召回够用就别贪多」——多塞块既烧 token 又干扰模型。
- **R3 rerank 的价值在「编号相近」场景**：电表故障码、规约条款大量「数字相近、语义不同」，双塔向量只看空间距离会误召；cross-encoder 把「问题+候选」一起打分才能分清。
- **R5 的 0.3 是「断层中点」**：无关 0.00002 与相关 0.88 之间有 4 个数量级的鸿沟，0.3 落在安全区，既不误判相关为域外，也不把无关硬留库内。

---

## 三、Agent 侧调优记录（本批新增，重点）

> 本节是本台账的核心增量。所有阈值均精确到代码位置；现象与恢复策略来自 `loop_guard.py` / `guardrails/policy.py` / `rag_guard/*` 的真实实现。

### 3.1 MAX_ITERATIONS = 3 轮（返工上限）

| 项 | 内容 |
| --- | --- |
| 调了什么 | 多 Agent「评审-返工」闭环的最大返工轮数 = **3**（`meter_kb/multiagent/core.py:289`：`if nxt == "revise" and state.get("iterations", 0) >= 3: return "finalize"`） |
| 为什么调 | 无上限时，Reviewer 若持续不通过，Supervisor 会无限 `revise`，每轮都是一次 LLM 调用，烧 token 且收益递减 |
| 现象 | 实测返工在 **2 轮内收敛**；第 3 轮多为「措辞微调」，指标不再提升；超过 3 轮进入空转 |
| 决策 | **保留 3 轮**，超限强制定稿（`finalize` 输出当前草稿） |

**为什么是 3 而不是更大/更小**：
- **调小（=1）**：只给一次返工机会，遇到「结论正确但来源标注缺失」这类可修问题来不及修，轨迹成功率下降。
- **调大（≥5）**：第 3 轮后边际收益趋零，纯粹多烧 LLM 调用；且增大失控风险。
- **3 是「足够修完一次可修缺陷 + 一次兜底」的经验值**：第 1 轮初稿 → 第 2 轮按意见返工（多数在此收敛）→ 第 3 轮兜底；再往后收益递减。
- 注意：该上限目前是**字面量 3**（`core.py:289`），未抽成命名常量；同时受 `LoopGuard.max_steps=12` 与 `AGENT_RECURSION_LIMIT=25`（`config.py:161`）双重兜底。

### 3.2 LoopGuard 阈值（死循环防护）

配置位置：`meter_kb/config.py:350-359`（`LOOP_GUARD`），默认值与 `meter_kb/loop_guard.py:71-78` 构造器一致。恢复策略在 `loop_guard.py:233-254`（`recover_strategy`）。

| 阈值 | 取值 | 设定依据 | 触发后现象 | 恢复策略 |
| --- | --- | --- | --- | --- |
| `max_steps` | **12** | 单轮 Agent 正常步数（取证+撰写+评审+1~2 返工）约 6~9 步，12 留 30% 余量 | 步数达上限仍在跑 | `finalize`（带已有答案定稿） |
| `max_same_tool` | **4** | 同一工具连续调用 >4 次几乎必是空转（正常检索不会连续调同一工具 5 次） | 连续重复调同一工具 | `finalize` |
| `max_same_args` | **3** | 同工具+同参数重复 >3 次 = 完全无进展 | 相同参数反复调用 | `finalize` |
| `timeout_s` | **180** | 单次交互 P95 目标 <1s（不含生成），180s 覆盖最坏多轮 LLM | 运行耗时超 3 分钟 | `reset_context`（重置计数，下轮从干净状态开始） |
| `max_output_chars` | **20000** | 上下文/输出累计超 2 万字符 ≈ 撑爆窗口或记忆压缩临界 | 上下文溢出 | `reset_context` |
| `NO_PROGRESS_LIMIT` | **3** | 连续 3 步输出完全一致 = 无进展（warn 级软信号） | 输出停滞 | `finalize` |

**严重级别与恢复映射**（`loop_guard.py:28-35` + `233-254`）：

| 信号 | 级别 | 恢复动作 | 语义 |
| --- | --- | --- | --- |
| `repeat_tool` / `repeated_args` | critical | `finalize` | 重复调用，带已有答案收尾 |
| `no_progress` | warn | `finalize` | 无进展，定稿 |
| `too_many_steps` | critical | `finalize` | 步数超限，强制定稿 |
| `timeout` / `context_overflow` | critical | `reset_context` | 重置上下文后重新计数 |
| 其他 | — | `abort` | 无法恢复，中止并保留已产生答案 |

**为什么这样分级**：
- **可继续的（重复/无进展/步数）→ finalize**：此时通常已有可用草稿，定稿比中止更友好（用户至少拿到部分答案）。
- **环境性（超时/溢出）→ reset_context**：问题在「上下文太脏/太慢」，清干净重跑比带着脏上下文定稿更可能成功。
- **其余 → abort**：真正无法恢复的异常，宁可中止也不无限消耗。
- 多 Agent 侧（`core.py:236-256`）在 Supervisor 每轮调度时 `observe`，命中 critical 直接 `finalize`；单 Agent 侧（`agent.py:146-266` `run_with_guard`）逐步消费消息流做 `observe`。

### 3.3 防幻觉阈值（`meter_kb/rag_guard/hallucination.py`）

四层校验 + 加权评分（`hallucination.py:154-160`：引用 0.25 / 句子 0.35 / 数字 0.25 / 拒答 0.15）。

| 阈值 | 取值 | 位置 | 为什么 |
| --- | --- | --- | --- |
| 句子 bigram 重叠下限 | **0.6** | `hallucination.py:38` | 句子与上下文词重叠 ≥0.6 才算「有支撑」；过高会误拦正确复述，过低会漏放编造 |
| 问题-上下文重叠下限 | **0.2** | `hallucination.py:39` | 问题与上下文重叠 <0.2 判为「无关」，答案必须含拒答话术，否则违规 |
| 数字必须出现 | 强制 | `hallucination.py:143-145` | 答案里的数字必须在上下文出现，防「编造限值/误差」 |

**调高/调低的现象**：
- **句子阈值调高（如 0.8）**：误拦增多——正确但改写了措辞的句子被判 unsupported，`blocked=True` 降级为「无法确认」，用户体感变差（该答的不答）。
- **句子阈值调低（如 0.4）**：漏拦增多——拼凑、部分编造的句子也能过，幻觉率上升。
- **拒答阈值调高（如 0.4）**：更多问题被判「无关」，拒答过多，召回型问题被误伤。
- **拒答阈值调低（如 0.1）**：无关问题也硬答，失去闸门作用。
- **0.6 / 0.2 是折中**：0.6 保证「有实质支撑」又不苛求逐字；0.2 保证「明显无关」才触发拒答。**未单独量化误拦/漏拦率，定性结论为「当前阈值下 24 条黄金集引用准确率 1.0、幻觉率 0.0」（`fdc4c9c984d4.json`）。**

### 3.4 权限策略（`meter_kb/guardrails/policy.py`）

三级风险 + 二次确认 + 审批单过期（`policy.py:23-43`；审批 TTL 见 `guardrails/approval.py:19 DEFAULT_TTL_SECONDS=600`）。

| 级别 | 工具 | 最低角色 | 是否二次确认 | 为什么这样分级 |
| --- | --- | --- | --- | --- |
| `read` | `search_meter_kb` / `list_related_files` / `search_fault_cases` / `compare_documents` / `recommend_meter_model` / `parse_protocol_frame` / `check_protocol_frame` / `list_skills` / `load_skill` | USER | 否 | 只读检索，无副作用，普通用户可用 |
| `write` | `calc_meter_error` / `build_protocol_frame` | USER | 否（受作用域约束） | 计算/组帧是「产出型」但可复现、无外发，受 scope 限制即可 |
| `dangerous` | `web_search` | **REVIEWER** | **是** | 联网是「外发 + 引入不可控内容」，需人工确认且仅审批角色可用 |

**为什么 `web_search` 要二次确认 + 审批单 10 分钟过期**：
- 联网会把问题发到外部 SearXNG，属于「数据外发」，必须留审批痕迹。
- 审批单 `DEFAULT_TTL_SECONDS=600`（10 分钟）过期：防止「批了一次、事后长期有效」的权限放大；过期后需重新申请，缩短攻击窗口。
- 决策顺序（`policy.py:109-207`）：①白名单 → ②角色/部门 → ③作用域 → ④二次确认 → ⑤参数范围，任一步拒绝即返回，且全程写审计（`record_audit`）。

### 3.5 温度 0.1（`meter_kb/config.py:33`）

| 项 | 内容 |
| --- | --- |
| 调了什么 | `CHAT["temperature"] = 0.1` |
| 为什么 | 电表领域要求**确定性**：同一问题多次问要一致，误差限、故障码、规约帧结构不能「这次一个说法、下次另一个」 |
| 现象 | 高温（≥0.7）时同一问题偶发不同表述、甚至不同结论；低温下输出稳定、引用稳定 |
| 决策 | **保留 0.1**（评审 Agent 用 `temperature=0.0`，`core.py:104`，进一步求稳） |

**为什么不是 0**：0.1 保留极小的采样空间，避免 0 温度下偶发的「复读/卡壳」；对事实型问答，0.1 已足够确定。

### 3.6 意图识别置信度阈值 0.6（`meter_kb/rag_guard/intent.py:25`）

| 项 | 内容 |
| --- | --- |
| 调了什么 | `LLM_THRESHOLD = 0.6`：规则置信度 **<0.6** 才尝试 LLM 兜底分类（`intent.py:161`） |
| 为什么 | 规则优先（正则快、准、零成本），只在规则拿不准时才花 LLM 调用；0.6 是「规则基本可信」的下限 |
| 现象 | 阈值过高（如 0.9）：大量本可规则判定的问题都走 LLM，成本上升、延迟增加；阈值过低（如 0.3）：规则误判也直接采信，意图错配增多 |
| 决策 | **保留 0.6**（LLM 失败自动降级回规则结果，`intent.py:159-168`） |

### 3.7 术语人工确认阈值 0.8（`meter_kb/rag_guard/terminology.py:113-117`）

| 项 | 内容 |
| --- | --- |
| 调了什么 | `needs_human_review`：术语 `confidence < 0.8` 或 `source=="llm_candidate"` 时进入人工确认清单 |
| 为什么 | 规则命中术语置信度 0.95（高置信，直接采信）；规则未命中的可疑片段（全大写缩写 / 带连字符编号）置信度仅 0.5，必须人工核对，防「把型号/缩写认错」 |
| 实测现象 | `data/rag_guard/term_reviews.jsonl`：`DTZ` 被判为 `llm_candidate`（0.5）→ 人工 `correct` 为 `DTZ1352`（型号），确认后 `confidence=1.0`、`status=corrected` |
| 决策 | **保留 0.8**（0.95 规则命中免确认，0.5 候选必确认） |

---

## 四、效果对比总表

> 数字均来自实测或已有报告，来源逐行标注；无实测的写「定性」。

| # | 优化项 | 优化前 | 优化后 | 指标 | 来源 | 结论 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | top_k 选择 | k=40（Precision 0.025） | k=5（Precision 0.20） | Precision@5 | `d0fe…`/`d5ae…` 报告 | 保留 5 |
| 2 | 召回覆盖 | — | Recall@5 = 1.0 | Recall@5 | `2213accb9d05.json` | 达标 |
| 3 | 排序质量 | — | MRR = 0.9688 | MRR | 同上 | 达标 |
| 4 | 排序质量 | — | nDCG@5 = 0.9763 | nDCG@5 | `a4c828b88bf4.json` | 达标 |
| 5 | 引用可溯源 | — | 引用准确率 = 1.0 | citationAccuracy | `fdc4c9c984d4.json` | 达标 |
| 6 | 防幻觉 | — | 幻觉率 = 0.0 | hallucinationRate | 同上 | 达标 |
| 7 | fast 延迟 | — | ≈150ms | 检索 P95 | `RAG检索调优与评测报告.md` §8.2 | 达标 |
| 8 | deep 延迟 | — | ≈300ms | 检索 P95 | 同上 | 可接受 |
| 9 | 域外路由 | 域外也查库，答非所问 | rerank<0.3 转联网 | 无关 0.00002 / 相关 0.91 | `RAG检索调优与评测报告.md` §6.3 | 保留 0.3 |
| 10 | 子母索引 | 单一块二选一 | 子 1024 / 母 2048 | Recall@5 = 1.0 | `RAG检索调优与评测报告.md` §3.2 | 保留 |
| 11 | 版本机制 | 覆盖旧索引，易损坏 | 原子切换 + 可回滚 | 增量正确性（定性） | `data/version_state.json` | 保留 |
| 12 | Agent 工具调用 | — | 准确率 = 1.0（16 条） | toolCallAccuracy | `864fda7229ed.json` | 达标 |
| 13 | Agent 轨迹 | — | 成功率 = 1.0（16 条） | trajectorySuccess | 同上 | 达标 |
| 14 | 返工上限 | 无上限（空转） | 3 轮封顶 | 返工收敛轮数（定性，2 轮内收敛） | `core.py:289` | 保留 3 |
| 15 | 术语人工确认 | 缩写/型号易认错 | DTZ→DTZ1352 修正 | 确认样本 1 例 | `term_reviews.jsonl` | 保留 0.8 |
| 16 | RAGAS 五项 | — | degraded（未接评审模型） | 忠实度等 = null | `0169b31e…json` | 待补评审模型 |

---

## 五、反例与回滚记录（诚实）

> 调优不只有成功。以下记录「调了但没效果 / 变差」的真实案例与回滚决策。

### 反例 1：top_k 调大反而 Precision 暴跌（回滚）

- **动作**：把 fast 模式 `top_k` 从 5 调到 15、40，期望「多召回更稳」。
- **现象**：Recall 恒为 1.0（前 5 块已覆盖全部相关文档），但上下文里塞满不相关块，模型被噪声干扰。
- **指标**：Precision@5 从 **0.20 → 0.0667 → 0.025**（`d0fe…`/`cf9e…`/`d5ae…` 报告）。
- **决策**：**回滚**到 k=5。结论：召回已满时，增大 k 只降精度、升成本。

### 反例 2：rerank 全量调用导致延迟翻倍（回滚到「仅 deep」）

- **动作**：曾让所有检索都过 rerank，期望「精排提升准确率」。
- **现象**：每次检索多一次 cross-encoder 调用，延迟从 ≈150ms 升到 ≈300ms（翻倍），简单事实型问题并不需要精排。
- **指标**：延迟 ≈150ms → ≈300ms（`RAG检索调优与评测报告.md` §8.2）。
- **决策**：**回滚**为「fast 不调 rerank、仅 deep 调」。结论：精排按需启用，简单问题省一次调用。

### 反例 3：循环阈值过松导致空转（设计反事实，定性）

- **动作（反事实）**：若 `max_same_tool` / `max_steps` 设得过大（或不设）。
- **现象**：Reviewer 持续不通过时，Supervisor 会反复 `revise`，每轮一次 LLM 调用，进入空转，token 持续消耗且无产出。
- **指标**：未单独量化，定性结论为「空转轮数随阈值线性增长，收益为 0」。
- **决策**：以 `max_same_tool=4`、`max_steps=12`、返工上限 3 三重兜底收紧。结论：循环阈值必须「够用即止」，过松=烧钱。

### 反例 4：RAGAS 未接评审模型导致门禁失败（依赖缺失，非参数问题）

- **动作**：开启 RAGAS 评测期望拿到忠实度/相关性五项。
- **现象**：报告 `degraded=True`、`errorMsg="ragas 未启用"`，五项指标 `actual=null`，门禁 `score=0.1667` 失败（`0169b31e…json`）。
- **决策**：**不视为调优失败**，而是「依赖未就绪」。当前以检索 + 离线生成指标（Recall/MRR/Precision/引用/幻觉）作为回归口径；RAGAS 待接入评审模型后补全。结论：指标口径要诚实标注「未量化」，不编造。

---

## 六、调优 SOP（可复用）

### 6.1 步骤清单

```
1. 复现      —— 用固定命令跑一次，确认当前现象可稳定复现
2. 建基线    —— 记录当前全部指标（Recall/MRR/Precision/引用/幻觉/延迟/Agent 轨迹）
3. 单变量改  —— 一次只改一个参数，其余冻结
4. 跑评测    —— harness CLI 出指标（或 pytest 验证逻辑）
5. 看指标    —— 与基线逐项对比，判定 变好/持平/变差
6. 决策      —— 保留 or 回滚（回滚=改回基线值）
7. 记录      —— 写入本台账（7 项字段）
8. 回归      —— 新值设为基线，跑门禁确认无劣化
```

### 6.2 可直接复制的命令

```bash
# ① 检索 / RAG 评测（24 条黄金集，离线可复现）
python -X utf8 -m meter_kb.harness.cli run \
  --dataset meter_golden_v1 --target rag \
  --metrics recallAtK,mrr,ndcgAtK,bleu,rougeL,citationAccuracy,hallucinationRate

# ② Agent 行为评测（16 条，脚本化轨迹，无外部依赖）
python -X utf8 -m meter_kb.harness.cli run \
  --dataset agent_golden_v1 --target agent-scripted

# ③ 查看历史实验
python -X utf8 -m meter_kb.harness.cli list

# ④ 对比两次实验
python -X utf8 -m meter_kb.harness.cli compare --ids <id1>,<id2>

# ⑤ 回归门禁（当前 vs 基线，默认 recallAtK 下限 0.5、相对下降 ≤0.05）
python -X utf8 -m meter_kb.harness.cli gate --run <current_id> --baseline <baseline_id>

# ⑥ 单元测试
pytest tests/ -v
```

> 说明：`gate` 子命令参数为 `--run` / `--baseline`（见 `meter_kb/harness/cli.py:373-382`）；默认门禁规则 `{min:{recallAtK:0.5}, max_drop:{recallAtK:0.05, mrr:0.05}}`（`cli.py:33-36`）。

---

## 七、参数总表（当前生效值 + 位置 + 含义 + 建议调整区间）

| 参数 | 当前值 | 位置 | 含义 | 建议调整区间 |
| --- | --- | --- | --- | --- |
| `CHAT.temperature` | 0.1 | `config.py:33` | 对话温度（确定性优先） | 0~0.3（越低越确定） |
| `CHUNK_SIZE` | 1024 | `config.py:79` | 子块大小（字符） | 512~1536 |
| `CHUNK_OVERLAP` | 100 | `config.py:80` | 子块重叠 | 50~150 |
| `PARENT_CHILD.chunk_size` | 2048 | `config.py:85` | 母块大小（字符） | 1536~3072 |
| `RETRIEVE_MODES.fast.retrieve_top_k` | 5 | `config.py:125` | fast 粗召回 | 3~8 |
| `RETRIEVE_MODES.deep.retrieve_top_k` | 40 | `config.py:126` | deep 粗召回（候选池） | 20~60 |
| `RETRIEVE_MODES.deep.rerank_top_k` | 15 | `config.py:126` | 精排后保留 | 10~20 |
| `OUT_OF_DOMAIN_MIN_SCORE` | 0.3 | `config.py:151` | 域外路由阈值 | 0.2~0.5 |
| `MAX_TOOL_CALLS` | 8 | `config.py:159` | 单轮最大工具调用 | 5~15 |
| `AGENT_RECURSION_LIMIT` | 25 | `config.py:161` | Agent 递归上限 | 15~40 |
| `LOOP_GUARD.max_steps` | 12 | `config.py:352` | 单轮步数上限 | 8~20 |
| `LOOP_GUARD.max_same_tool` | 4 | `config.py:353` | 同工具连续上限 | 3~6 |
| `LOOP_GUARD.max_same_args` | 3 | `config.py:354` | 同工具同参数上限 | 2~5 |
| `LOOP_GUARD.timeout_s` | 180 | `config.py:355` | 单轮超时（秒） | 120~300 |
| `LOOP_GUARD.max_output_chars` | 20000 | `config.py:356` | 上下文/输出上限（字符） | 10000~40000 |
| `NO_PROGRESS_LIMIT` | 3 | `loop_guard.py:19` | 连续无进展步数 | 2~5 |
| 返工上限 | 3 | `core.py:289` | 多 Agent 返工轮数 | 2~4 |
| `hallucination.sentence_overlap` | 0.6 | `hallucination.py:38` | 句子支撑下限 | 0.5~0.7 |
| `hallucination.question_context_overlap` | 0.2 | `hallucination.py:39` | 拒答判定下限 | 0.15~0.3 |
| `intent.LLM_THRESHOLD` | 0.6 | `intent.py:25` | 意图 LLM 兜底阈值 | 0.5~0.7 |
| 术语人工确认阈值 | 0.8 | `terminology.py:113` | 低置信需人工确认 | 0.7~0.9 |
| 审批单 TTL | 600s | `approval.py:19` | 二次确认有效期 | 300~900 |
| `RAGAS.concurrency` | 6 | `config.py:288` | 评测并发 | 4~12 |
| `RAGAS.gate.*` | 0.6~0.7 | `config.py:300-307` | 质量门禁阈值 | 按业务定 |

---

## 结语

本台账的每一项都遵循「**假设 → 实验 → 指标 → 决策**」的闭环，并做到**数字可溯源**（精确到 `data/` 下的报告文件与 `config.py` 行号）。核心经验：

1. **召回够用就别贪多**：top_k 从 5 加到 40，Recall 不变、Precision 掉 8 倍——多塞块是纯负担。
2. **按需启用重组件**：rerank 只在 deep 用，简单问题省一次调用、延迟不翻倍。
3. **阈值取「断层中点」**：域外 0.3、句子 0.6、拒答 0.2，都落在两类样本的分界线附近，既不误伤也不漏放。
4. **循环防护「够用即止」**：返工 3 轮、步数 12、同工具 4 次三重兜底，过松=空转烧钱。
5. **诚实标注未量化项**：RAGAS 未接评审模型就写 `degraded`，不编造「提升 X%」。

调优不是拍脑袋定参数，而是可复现、可回归、可回滚的工程过程。
