# RAG 深度解析与调优（面经十问 + 检索调优 + 调优台账）

> 面试对应：**RAG 全链路追问**——双路召回、术语人工确认、意图纠错、数据规模、
> 评测指标、标准答案构建、格式解析、图片表格、内容审核、防编造；以及**参数为什么这么设**。
>
> 三篇的分工：
> · 第 1 篇「面经十问」= 逐个问题的**回答口径**（为什么这么做、不这么做会怎样）；
> · 第 2 篇「检索调优」= **取值依据与对照实验**（chunk / top_k / RRF / rerank / 阈值）；
> · 第 3 篇「调优台账」= **假设→实验→指标→决策**的台账 + 反例回滚 + 参数总表。
>
> 代码：`meter_kb/index.py`、`retriever.py`、`query_rewrite.py`、`rag_guard/`、`readers/`。
> 复现：`python scripts/eval_*.py`、`python -m meter_kb.harness.cli run ...`。

## 本文结构

1. 第1篇 · 面经十问逐条拆解（回答口径）（源自 《RAG深度解析与调优》第 1 篇）
2. 第2篇 · 检索调优与评测（取值依据 + 对照实验）（源自 《RAG深度解析与调优》第 2 篇）
3. 第3篇 · 调优台账（Agent 侧 / 反例 / SOP / 参数总表）（源自 《RAG深度解析与调优》第 3 篇）

> 合并说明：各篇保留原有章节编号与实测数据，仅统一为「篇 + 原章节」结构；
> 跨篇重复的内容已在对应位置标注「已并入 / 见第 N 篇」，不再重复展开。

---

> **⚠️ 2026-12-26 真实重测口径（当前结论以本节为准）**
>
> 本文各篇正文保留了 **7 篇语料时期**的历史基线（24 条黄金集、离线 BM25 降级后端），用于对照；
> **凡标注「历史基线」的旧数字，一律不得再作为当前结果引用**，当前结果以下表为准。
>
> - **知识库**：`data/docs/` **300 个 Markdown、745,888 字符**，14 个业务目录；Milvus `meter_docs` **946 个子块**（`version` 字段为空，检索不过滤）。
> - **评测集**：`meter_golden_v2.v1.0.json` **1004 条**，10 个归一化分组（knowledge 823 / fault 87 / calc 37 / protocol 30 / selection 26 / out_of_domain 1；easy 440 / medium 513 / hard 51）。24 条 v2 子集用于快速回归。
> - **检索快速回归（24 条 v2 子集，真实 Milvus + 真实 LongCat-2.5，`degraded=false`）**：
>   - fast k=5：**Recall@5=0.3333、MRR=0.2396**（nDCG@5=0.2635、Precision@5=0.0667、45.8 ms）
>   - deep k=15（含本地 rerank）：**Recall@15=0.5833、MRR=0.2259**（nDCG@15=0.3060、Precision@15=0.0389、2035.2 ms）
> - **RAG 生成（deep k=15，真实 LLM）**：**citationAccuracy=0.9053、hallucinationRate=0.0947、ROUGE-L=0.1492**（BLEU=0.0504；`llm=true`、`extractive=false`、6409.3 ms）。
> - **RAGAS 分层抽样 24 条（真实 LongCat judge，runId `1292ca66542f4c8798523b8f4f38c284`）**：通过率 **75%（18/24）**、faithfulness=**0.9025**、answer_relevancy=**0.8282**、context_precision=**0.6097**、answer_correctness=**0.6791**（context_recall=0.9495），**门禁通过**（score=1.0）。
> - **后端评测中心真实批次**：10 个分组各 8 条共 88 条，通过 68 条，整体通过率 **77.27%**。
>
> **读法**：检索指标低于 7 篇时期的 1.0 不是「系统变差」，而是语料从 7 篇扩到 300 篇、评测集从 24 条扩到 1004 条后的真实水平；旧数字只在明确标注「历史基线」处保留对照价值。数据来源：`data/kb_research/real_eval_facts.md`。

---

## 第1篇 · 面经十问逐条拆解（回答口径）


> 面向对象：牛客面经 RAG 部分 10 问 + 追问。
> 代码基线：仓库 `e:\韩锦超\工作任务\rag-fast`，读取日期 2026-12-26。
> 写作原则：**只写代码里真实存在的能力**。每个结论都给文件路径与函数名；数字要么来自实测，要么来自仓库内可复现的评测报告。对“已实现但未接入主链路”“声明支持但实际有坑”的地方，明确标注，不粉饰。
>
> 复现命令统一放在文末「附录 A」。

---

### 0. 先给结论：这条 RAG 链路的骨架

```
用户问题
  │
  ├─ [0] 域判断 / 分流
  │      └─ 域外（rerank 最高分 < 0.3）→ SearXNG 联网 / 通用回答
  │
  ├─ [1] 意图识别（规则优先，confidence < 0.6 才走 LLM）
  │      └─ classify_intent / detect_intent_mismatch / rewrite_query
  │
  ├─ [2] 术语识别 + 人工确认
  │      └─ extract_terms → needs_human_review → build_review_prompt
  │         → 人工 confirm/correct/delete → apply_human_decision
  │
  ├─ [3] Query 改写（按意图追加领域扩展词）
  │
  ├─ [4] 混合检索（Milvus hybrid）
  │      ├─ bge-m3 稠密向量 1024 维
  │      ├─ Milvus 内置 BM25 稀疏向量（中文 analyzer）
  │      └─ RRFRanker 按排名融合，粗召回 top_k
  │
  ├─ [5] Rerank 精排（deep 模式：40 → 15）
  │      └─ bge-reranker-v2-m3 + _ensure_file_coverage 文件覆盖保底
  │
  ├─ [6] 子母索引展开（命中子块 → 取所属母块 2048 字）
  │
  ├─ [7] 上下文组装 + 固定提示词
  │
  ├─ [8] LLM 生成（temperature=0.1，要求 [来源:文件名]）
  │
  └─ [9] 防编造校验（引用 / 句子支撑 / 数字 / 拒答）
         ├─ 通过 → 返回答案 + structured_sources
         └─ 不通过 → 降级拒答（blocked=True）或重试
```

> **接入状态说明（重要）**：`[1][2][9]` 的模块已经实现，并通过 `meter-kb-platform/ai-service/routers/rag_guard.py` 暴露为 `/rag-guard/*` HTTP 能力；当前主对话链路尚未把它们做成“不可绕过的强制环节”。本文在对应章节会区分“已实现能力”和“已接入运行时”。面试时主动讲清这一点，比笼统说“我们做了”更可信。

---

### 1. 为什么用语义检索 + 关键词（BM25）双路召回？只用一路会怎样？

#### 1.1 问题

电表领域的查询同时包含两类信息：

- **语义信息**：用户会用自己的话说，比如“电表走得快”“误差超差”“表不准”。
- **精确 token**：`Err-08`、`DL/T 645`、`0.5S`、`Imax`、`DTZ1352`、`RS485`。

单一检索通道很难同时吃下这两类信息。我们的做法是**稠密向量负责语义泛化，稀疏 BM25 负责精确 token，两路用 RRF 按排名融合**。

#### 1.2 我们的做法

**稠密路**：`BAAI/bge-m3`，固定输出 **1024 维**（`meter_kb/config.py:46-49`）。只用它 API 返回的 dense 向量，不启用 bge-m3 自带的 sparse/multi-vector。

**稀疏路**：Milvus 内置 BM25，中文分词：

```python
# meter_kb/index.py:176-189
return MilvusVectorStore(
    ...
    enable_sparse=True,
    sparse_embedding_function=BM25BuiltInFunction(
        analyzer_params={"type": "chinese"}
    ),
    hybrid_ranker="RRFRanker",
)
```

**查询侧**：`vector_store_query_mode="hybrid"`（`meter_kb/retriever.py:184-186`），让 Milvus 在同一次请求里跑 dense + sparse，再交给 `RRFRanker` 融合。

**融合公式（RRF，Reciprocal Rank Fusion）**：

```
score(d) = Σ_{r ∈ {dense, sparse}} 1 / (k + rank_r(d))
```

- `rank_r(d)`：文档 d 在第 r 路结果里的名次（从 1 开始）。
- `k = 60`：Milvus `RRFRanker` 的默认值。代码只写了 `hybrid_ranker="RRFRanker"`，**没有显式传 k**，所以行为依赖 Milvus 默认值 60（`meter_kb/index.py:188`）。
- 例：某文档 dense 第 1、sparse 第 3，则 `1/(60+1) + 1/(60+3) ≈ 0.01639 + 0.01587 = 0.03226`。

**为什么 k=60**：k 越大，第 1 名与第 10 名的贡献差距越小，融合越“平滑”；k 越小，头部名次越主导。60 是 Milvus 官方推荐值，对 top_k 内的名次差异足够敏感，又不会让某一路的第 1 名一票定音。对“精确术语 + 语义提问”比例不固定的电表查询，这种平滑更稳。

#### 1.3 为什么这么做

| 检索方式 | 擅长 | 短板 |
| --- | --- | --- |
| bge-m3 稠密向量 | 同义改写、口语化、跨表述语义匹配 | 对 `Err-08` / `Err-09`、型号、规约号这类**精确串不敏感**；向量空间里“相近编号”天然接近 |
| Milvus BM25 稀疏 | 精确术语、编号、型号、故障码 | 不懂同义改写；“电表不准”和“误差超差”没有字面重叠就召不回 |
| **RRF 融合** | 只看排名、不需要两路分数归一化、无需调权重 | 丢失两路分数的绝对置信度；对“两路都排第 50”的文档不友好 |

电表查询的典型形态是“**精确术语 + 自然语言**”混合，例如：

- “`Err-08` 怎么处理？”——`Err-08` 必须被 BM25 抓住，否则向量会把 `Err-09` 也排上来。
- “`0.5S` 级在 `Imax`、`cosφ=1` 下的误差限？”——`0.5S`、`Imax`、`cosφ` 都是精确 token。
- “表走得快是什么原因？”——没有精确术语，必须靠稠密向量匹配“误差偏大/超差”。

两路的失效模式是**互补**的，不是简单的“多加一路更准”。

#### 1.4 只用另一种会怎样（缺陷）

**只用稠密向量（dense-only）**：

- `Err-08` 与 `Err-09` 的文本高度相似，向量分数接近，排序可能把 `Err-09` 排到 `Err-08` 前面；用户问 `Err-08`，答案却讲 `Err-09`。
- `DTZ1352`、`DL/T 645-2007`、`0.5S` 这类编号/型号，语义模型容易“平滑”成相近概念，精确召回不稳定。
- 中文同音/近形字、编号中的 `-`、`/` 在 embedding 里权重低，精确匹配不可靠。

**只用 BM25（sparse-only）**：

- “电表不准” vs 文档里的“误差超差”：字面不重叠，BM25 直接召不回。
- “表走快了” vs “基本误差偏大”：同义但不同词，BM25 无能为力。
- 口语化长 query 会稀释关键词权重，短术语被长句淹没。
- 无法跨表述匹配“检定/校准”“故障/报警”等同义/近义表达。

**只用一路的共同问题**：badcase 会集中在“该召回没召回”或“精确串被语义平滑”两类，而且很难通过调 top_k 解决——因为候选池里根本没有正确文档。

#### 1.5 代码位置

| 内容 | 位置 |
| --- | --- |
| bge-m3 1024 维 | `meter_kb/config.py:46-49` |
| Milvus 集合名 / URI / Token | `meter_kb/config.py:71-73` |
| 混合检索构造（enable_sparse + BM25 + RRFRanker） | `meter_kb/index.py:176-189` |
| 查询侧 hybrid 模式 | `meter_kb/retriever.py:168-187` |
| 中文 analyzer | `meter_kb/index.py:185-187` |
| 检索模式 fast/deep | `meter_kb/config.py:124-127` |

#### 1.6 面试一句话回答

> 我们用 Milvus 混合检索：bge-m3 的 1024 维稠密向量负责语义泛化，Milvus 内置 BM25（中文 analyzer）负责 `Err-08`、`DL/T 645`、`0.5S` 这类精确 token，两路用 RRFRanker 按排名融合。只用稠密，精确编号容易被语义平滑；只用 BM25，口语化同义改写召不回。RRF 不需要分数归一化、也不用调权重，工程上最稳。

---

### 2. 关键词/术语是 AI 识别出来的吗？需要人工确认吗？

#### 2.1 问题

术语识别是 RAG 里最容易被“看起来做了、其实做错”的环节。术语抽错会直接污染后续的 query 改写、同义词扩展和精确 boost。我们要回答两个问题：

1. 术语是纯 AI 识别，还是规则/人工参与？
2. 低置信度术语要不要人工确认？

**明确回答：规则优先 + 候选标记（可为 LLM 候选），不是纯 AI 识别；低置信度必须人工确认。**

#### 2.2 我们的做法

实现文件：`meter_kb/rag_guard/terminology.py`（纯标准库，无第三方依赖）。

**（1）术语词典 `TERM_PATTERNS`**（`terminology.py:16-45`）

词典按 `kind` 分类，覆盖电表领域高频术语：

| 类型 | 示例 |
| --- | --- |
| 故障码 | `Err-xx` |
| 通信规约 | `DL/T 645`、`DL/T 698` |
| 通信协议 | `MODBUS`、`DLMS/COSEM` |
| 准确度等级 | `0.2S/0.5S`、`1.0级` |
| 电流规格 | `Imax`、`In` |
| 电气参数/单位 | `cosφ`、`kWh`、`kvarh` |
| 设备 | `CT`、`PT` |
| 通信方式 | `RS485`、`NB-IoT`、`载波` |
| 功能术语 | `需量`、`冻结`、`费控` |

**（2）双来源抽取 `extract_terms`**（`terminology.py:59-109`）

- **规则命中**：正则命中词典 → `confidence=0.95`，`source="rule"`。
- **可疑候选**：规则未命中，但匹配“全大写缩写（2~6 位）”或“带连字符编号” → `confidence=0.5`，`source="llm_candidate"`（`terminology.py:48-51`）。
  - 这里的 `llm_candidate` 是**候选来源标记**，表示“这段文本值得让 LLM/人工进一步判断”，不是本模块已经调用了 LLM。当前实现是“规则词典 + 可疑模式候选”，LLM 抽候选是预留的接入点。
- 去重：按 `(matched.lower(), kind)` 去重；规则已覆盖的区间不再作为候选。

**（3）是否需要人工确认 `needs_human_review`**（`terminology.py:112-117`）

```python
return any(
    (t.get("confidence", 0) or 0) < 0.8 or t.get("source") == "llm_candidate"
    for t in terms
)
```

即：**置信度 < 0.8，或来源是 `llm_candidate`，就必须人工确认**。规则命中的 0.95 术语不强制确认，但仍会出现在清单里供抽检。

**（4）生成确认清单 `build_review_prompt`**（`terminology.py:120-141`）

输出 Markdown 表格，每行包含：术语、类型、原文片段、系统判断（确认/待人工确认 + 置信度 + 来源）、建议。末尾给出操作说明：

```
confirm（确认）/ correct:正确术语（纠正）/ delete（删除）
```

**（5）合并人工决策 `apply_human_decision`**（`terminology.py:160-200`）

`decisions` 结构：`{术语: {"action": "confirm"|"correct"|"delete", "term"/"corrected": str, "kind": str}}`

| 动作 | 结果 |
| --- | --- |
| `confirm` | `status="confirmed"`，`confidence=1.0` |
| `correct` | 用纠正后的术语替换，`status="corrected"`，`source="human"`，`confidence=1.0` |
| `delete` | `status="deleted"`，`confidence=0.0` |
| 未出现 | `status="pending"` |

**（6）审计落盘**（`terminology.py:144-157`）

每次确认追加写入 `data/rag_guard/term_reviews.jsonl`，记录：

```json
{
  "ts": "2026-12-26T...",
  "original": [...],
  "decisions": {...},
  "merged": [...]
}
```

写失败静默降级，不阻断主流程。

**（7）真实函数输出示例**

输入：

```
Err-08 电流采样故障，请核对 DL/T 645 与 0.5S 级 Imax 参数，以及 RS485 与 NB-IoT 通信，ABCD 与 XY-123 待确认
```

`extract_terms` 实际返回（节选）：

```text
{'term': 'Err-xx',   'kind': '故障码',   'matched': 'Err-08',  'confidence': 0.95, 'source': 'rule'}
{'term': 'DL/T 645', 'kind': '通信规约', 'matched': 'DL/T 645','confidence': 0.95, 'source': 'rule'}
{'term': '0.2S/0.5S','kind': '准确度等级','matched': '0.5S',   'confidence': 0.95, 'source': 'rule'}
{'term': 'Imax',     'kind': '电流规格', 'matched': 'Imax',    'confidence': 0.95, 'source': 'rule'}
{'term': 'RS485',    'kind': '通信方式', 'matched': 'RS485',   'confidence': 0.95, 'source': 'rule'}
{'term': 'NB-IoT',   'kind': '通信方式', 'matched': 'NB-IoT',  'confidence': 0.95, 'source': 'rule'}
{'term': 'ABCD',     'kind': '缩写',     'matched': 'ABCD',    'confidence': 0.5,  'source': 'llm_candidate'}
{'term': 'XY-123',   'kind': '编号',     'matched': 'XY-123',  'confidence': 0.5,  'source': 'llm_candidate'}
```

`needs_human_review(terms)` 返回 `True`（因为存在 0.5 的候选）。

#### 2.3 为什么这么做

**为什么规则优先**：

- 电表术语形态固定（`Err-\d+`、`DL/T 645`、`0.xS`、`Imax`），正则命中快、准、零成本、可解释。
- 规则命中的术语可以直接用于精确 boost，不需要等 LLM。
- 规则可审计：每个术语都能指回词典里的 `pattern`。

**为什么低置信度必须人工确认**：

- 术语识别错误会**级联污染**：错误的术语会被写进 query 改写、同义词扩展、精确 boost，导致“越改越偏”。
- 术语白名单是**可信资产**，不能由模型单方面决定。模型可能把 `ABCD` 这种无意义大写串当成术语，也可能漏掉新国标编号。
- 人工确认的成本是可控的：只确认低置信候选，规则高置信术语只做抽检。

**为什么不是纯 AI 识别**：

- LLM 抽术语会引入幻觉、口径漂移、不可复现；同一句话两次可能抽出不同术语。
- 纯 AI 没有“术语词典”的稳定基线，无法做回归测试。
- 我们的选择是“**规则打底 + 候选补充 + 人工确认 + 审计**”，把 AI 放在“提议”位置，把“决策”留给人。

#### 2.4 只用另一种会怎样（缺陷）

**只用纯 AI 识别**：

- 术语边界不稳：`Err-08` 可能被拆成 `Err` 和 `08`，`DL/T 645` 可能被拆成 `DL`、`T`、`645`。
- 同义词扩展错误：把“冻结”扩展成“冰冻”，把“需量”扩展成“需求”。
- 无法审计：出了问题不知道是哪次 LLM 调用、哪个 prompt 导致的。
- 成本：每次查询都调 LLM，延迟和 token 都上升。

**只用规则词典**：

- 新术语/新型号/新国标编号（词典没收录）会漏掉，`llm_candidate` 这类“可疑但未知”的片段无法被发现。
- 词典维护成本高，跨部门/跨文档口径容易不一致。
- 对“全大写缩写”“带连字符编号”这类形态有判定，但不知道它到底是不是术语。

**我们的折中**：规则负责“高置信、可解释、零成本”，候选模式负责“发现未知”，人工负责“最终拍板”，JSONL 负责“可追溯”。

#### 2.5 确认流程（完整闭环）

```
文本/查询
  │
  ├─ extract_terms
  │    ├─ 规则命中 → confidence=0.95, source=rule
  │    └─ 可疑片段 → confidence=0.5, source=llm_candidate
  │
  ├─ needs_human_review？
  │    ├─ 否 → 直接用于检索/改写（高置信术语）
  │    └─ 是 → build_review_prompt 生成 Markdown 清单
  │
  ├─ 人工确认：confirm / correct:正确术语 / delete
  │
  ├─ apply_human_decision
  │    ├─ confirmed / corrected / deleted / pending
  │    └─ 追加写 data/rag_guard/term_reviews.jsonl（审计）
  │
  └─ 合并回写：用于 query 改写、同义词扩展、精确 boost
```

#### 2.6 代码位置

| 内容 | 位置 |
| --- | --- |
| 术语词典 | `meter_kb/rag_guard/terminology.py:16-45` |
| 可疑候选模式 | `meter_kb/rag_guard/terminology.py:48-51` |
| 抽取 `extract_terms` | `meter_kb/rag_guard/terminology.py:59-109` |
| 人工确认判定 `needs_human_review` | `meter_kb/rag_guard/terminology.py:112-117` |
| 清单 `build_review_prompt` | `meter_kb/rag_guard/terminology.py:120-141` |
| 合并决策 `apply_human_decision` | `meter_kb/rag_guard/terminology.py:160-200` |
| 审计日志路径 | `meter_kb/rag_guard/terminology.py:54-56` |
| HTTP 接口 | `meter-kb-platform/ai-service/routers/rag_guard.py:81-97` |

#### 2.7 面试一句话回答

> 术语不是纯 AI 识别的，我们是“规则词典 + 可疑候选 + 人工确认”。规则命中给 0.95 置信度，全大写缩写/带连字符编号标 0.5 的 `llm_candidate`；置信度低于 0.8 或来源是候选，就必须进人工清单，人工可以 confirm/correct/delete，结果落 `term_reviews.jsonl` 审计。原因很简单：术语抽错会污染 query 改写和精确 boost，白名单必须可信，不能由模型单方面决定。

---

### 3. 有没有遇到模型理解错用户意图的情况？怎么解决的？

#### 3.1 问题

意图识别错，轻则答非所问，重则把“故障排查”答成“选型推荐”、把“域外闲聊”硬塞进电表知识库。我们要回答：

1. 现在怎么分类意图？
2. 哪些真实场景会错配？
3. 检测到错配后怎么修？

#### 3.2 我们的做法

实现文件：`meter_kb/rag_guard/intent.py`（纯标准库）。

**七类意图**（`intent.py:12-20`）：

```
知识问答、故障排查、协议解析、误差计算、选型推荐、技能执行、域外闲聊
```

默认意图：`知识问答`（`intent.py:22`）。

**规则优先 + LLM 兜底**（`intent.py:25`、`151-171`）：

```python
LLM_THRESHOLD = 0.6

def classify_intent(question: str) -> dict:
    intent, confidence, signals = _rule_classify(question)
    source = "rule"
    if confidence < LLM_THRESHOLD:          # 注意：严格小于 0.6
        llm_result = _llm_classify(question)
        if llm_result is not None:
            intent, confidence, signals = llm_result
            source = "llm"
    return {...}
```

规则是“意图 → [(正则, 权重)]”，同一意图多命中累加，上限 1.0（`intent.py:28-82`）。例如：

| 意图 | 规则示例 | 权重 |
| --- | --- | --- |
| 故障排查 | `err-?\d+` | 0.9 |
| 故障排查 | `故障码/故障/报警/告警/报错/错误码` | 0.7 |
| 故障排查 | `跳闸/黑屏/花屏/不亮/无法通信/连不上/断连` | 0.6 |
| 协议解析 | `帧格式/控制码/数据标识/DI` | 0.8 |
| 协议解析 | `DL/T 645 / DL/T 698 / 报文 / 规约` | 0.7 |
| 误差计算 | `误差/超差/准确度/精度` | 0.7 |
| 误差计算 | `检定/校准/倍率/变比/互感器` | 0.6 |
| 选型推荐 | `选型/型号/规格` | 0.7 |
| 技能执行 | `帮我/请帮/执行/生成/导出/跑一下/运行/写一个/脚本` | 0.7 |
| 域外闲聊 | `你好/你是谁/天气/几点/1加1/谢谢` | 0.8 |

**错配检测 `detect_intent_mismatch`**（`intent.py:209-233`）：

- 用 `_DOC_CATEGORY_HINTS`（`intent.py:94-100`）从召回文档的文件名/文本推断“文档类别”。
- 如果问题意图是具体意图（非默认“知识问答”），但召回文档**没有一个**属于该意图 → 判定错配。
- 返回 `{mismatch, reason, suggested_intent}`，其中 `suggested_intent` 是召回内容对应的意图（取众数）。

**Query 改写 `rewrite_query`**（`intent.py:236-241`）：

按意图追加领域扩展词（`intent.py:85-91`）：

| 意图 | 追加词 |
| --- | --- |
| 故障排查 | `故障码 报警 处理` |
| 协议解析 | `DL/T 645 帧格式 数据标识` |
| 误差计算 | `误差 准确度等级 检定规程` |
| 选型推荐 | `选型 技术参数 型号` |
| 技能执行 | `操作步骤 执行` |

#### 3.3 真实错配场景（用 `classify_intent` 实测）

下面是**真实函数输出**，不是假设。运行方式见附录 A。

| # | 用户问题 | 真实输出 | 判断 | 问题/修复 |
| --- | --- | --- | --- | --- |
| 1 | `Err-08 怎么处理` | `故障排查`，confidence **0.9**，source `rule`，signals `['Err-08']` | ✅ 正确 | 说明“Err-08 被当普通问答”在当前规则下**不会发生**；真正要防的是规则词典漏掉 `Err` 变体 |
| 2 | `0.5S 级电表误差是多少` | `误差计算`，confidence **0.7**，source `rule`，signals `['误差']` | ✅ 正确 | `0.5S` 本身没有意图规则，靠“误差”命中；若问“0.5S 级是什么意思”会掉到 0.0 |
| 3 | `接线图怎么看` | `知识问答`，confidence **0.0**，source `rule`，signals `[]` | ⚠️ 规则未命中 | confidence 0.0 < 0.6，会尝试 LLM 兜底；LLM 不可用时退回默认“知识问答”。应补“接线/端子/布线/图纸”规则 |
| 4 | `RS485 连不上怎么办` | `故障排查`，confidence **0.6**，source `rule`，signals `['连不上']` | ⚠️ 边界命中 | 恰好等于 0.6，`< 0.6` **不触发** LLM 兜底。这是真实的边界问题，建议改成 `<= 0.6` 或提高“连不上”权重 |
| 5 | `电流互感器二次侧为什么严禁开路` | `误差计算`，confidence **0.6**，source `rule`，signals `['互感器']` | ❌ 错配 | “互感器”被误差计算规则命中，但问题本质是接线/安全。应加负向规则或上下文消歧 |
| 6 | `0.5S级和1.0级有什么区别` | `知识问答`，confidence **0.0**，source `rule`，signals `[]` | ❌ 错配 | 应归“选型/对比”，但“区别/对比”没有规则；`0.5S`/`1.0级` 也不在意图规则里 |
| 7 | `电表屏幕黑了怎么办` | `知识问答`，confidence **0.0**，source `rule` | ❌ 错配 | 规则里有“黑屏”，但“屏幕黑了”不匹配；应补同义故障词 |
| 8 | `这个报文怎么解析` | `协议解析`，confidence **0.7**，source `rule`，signals `['报文']` | ✅ 正确 | — |
| 9 | `帮我导出上月的检定记录` | `技能执行`，confidence **0.7**，source `rule`，signals `['帮我']` | ✅ 正确 | — |

**错配检测的真实输出**（构造：问题意图是故障排查，但召回文档全是接线/选型）：

```python
detect_intent_mismatch(
    "Err-08 怎么处理", "故障排查",
    [接线文档, 选型文档]
)
# => {
#   'mismatch': True,
#   'reason': '问题意图为「故障排查」，但召回文档属于「知识问答/选型推荐」类，检索结果与问题不匹配',
#   'suggested_intent': '知识问答'
# }
```

#### 3.4 为什么这么做

**为什么规则优先**：

- 电表问题形态固定（故障码、规约号、误差、选型），正则命中快、准、零成本。
- 规则可解释：`signals` 能直接告诉用户“为什么判成这个意图”。
- LLM 兜底只在规则不确定时调用，控制成本和延迟。

**为什么需要错配检测**：

- 意图分类是“问题侧”的判断，检索结果是“文档侧”的现实。两者可能不一致：问题像故障排查，但知识库里只有接线文档。
- 只看意图分类会“自信地答错”；加上召回内容校验，才能发现“问题意图 vs 召回内容”的错配。

**为什么低置信度要澄清/改写**：

- 置信度 0.0 或 0.6 边界，说明规则没有把握。此时直接检索，容易把不相关文档塞进上下文。
- 正确动作是：改写 query（追加领域词）、切换意图、或反问澄清（“您是想问故障码，还是接线方式？”）。

#### 3.5 只用另一种会怎样（缺陷）

**只用规则**：

- 覆盖不全：`屏幕黑了`、`接线图怎么看`、`0.5S和1.0级区别` 都会掉到 0.0。
- 边界僵化：`RS485 连不上` 恰好 0.6，不触发 LLM；`电流互感器` 被错误归到误差计算。
- 新表达/口语化表达无法泛化。

**只用 LLM**：

- 每次查询都调 LLM，延迟和成本上升。
- 意图分类结果不稳定，难以回归测试。
- 电表领域术语多，LLM 可能把“协议解析”和“故障排查”混淆（`Err-08 报文` 既是故障码又是报文）。

**只用“意图分类”不做“错配检测”**：

- 分类正确但召回错误时，系统仍然自信回答，用户看到的是“答非所问”。
- 无法区分“问题没理解对”和“知识库没有对应内容”。

#### 3.6 优化前后对比（真实 before + 预期 after）

> 下表 before 是**真实函数输出**；after 是**预期行为**（基于现有 `rewrite_query`/LLM 兜底能力的改造方向，尚未全部落地）。

| 问题 | Before（真实） | After（预期） | 改造点 |
| --- | --- | --- | --- |
| `RS485 连不上怎么办` | 故障排查 0.6，不触发 LLM | 故障排查 0.7+，触发 LLM 或保持规则 | 阈值改 `<= 0.6`；`连不上/通信失败` 权重提到 0.7 |
| `电流互感器二次侧为什么严禁开路` | 误差计算 0.6（错） | 知识问答/接线安全 0.7 | 加“开路/二次侧/安全”规则；对“互感器”加负向条件 |
| `0.5S级和1.0级有什么区别` | 知识问答 0.0（错） | 选型推荐/对比 0.7 | 加“区别/对比/哪个”规则；把 `0.xS` 纳入选型信号 |
| `电表屏幕黑了怎么办` | 知识问答 0.0（错） | 故障排查 0.6+ | 补“屏幕黑/不亮/花屏/死机”同义词 |
| `接线图怎么看` | 知识问答 0.0 | 知识问答 0.7（LLM）或规则 0.6 | 补“接线/端子/布线/图纸”规则；LLM 兜底 |

**优化后的链路**：

```
classify_intent(question)
  ├─ rule confidence >= 0.6 → 直接采用
  ├─ rule confidence < 0.6  → LLM 兜底（失败则保留规则结果）
  └─ 若 top-2 意图分数接近（如差值 < 0.2）→ 澄清反问
        ↓
rewrite_query(question, intent)  # 追加领域扩展词
        ↓
检索
        ↓
detect_intent_mismatch(question, intent, retrieved)
  ├─ mismatch=True → 切换 suggested_intent 或改写 query 重检
  └─ mismatch=False → 继续
```

#### 3.7 代码位置

| 内容 | 位置 |
| --- | --- |
| 七类意图 | `meter_kb/rag_guard/intent.py:12-20` |
| LLM 阈值 0.6 | `meter_kb/rag_guard/intent.py:25` |
| 规则表 | `meter_kb/rag_guard/intent.py:28-82` |
| 意图扩展词 | `meter_kb/rag_guard/intent.py:85-91` |
| 文档类别提示 | `meter_kb/rag_guard/intent.py:94-100` |
| `classify_intent` | `meter_kb/rag_guard/intent.py:151-171` |
| `detect_intent_mismatch` | `meter_kb/rag_guard/intent.py:209-233` |
| `rewrite_query` | `meter_kb/rag_guard/intent.py:236-241` |
| HTTP 接口 | `meter-kb-platform/ai-service/routers/rag_guard.py:67-78` |

#### 3.8 面试一句话回答

> 遇到过。典型错配是“问题像故障排查，但召回全是接线/选型文档”，以及“电流互感器开路”被“互感器”规则误判成误差计算。我们的做法是规则优先、置信度低于 0.6 才走 LLM，再用 `detect_intent_mismatch` 对比问题意图和召回文档类别；不一致就改写 query、切换意图或澄清反问。规则保证快和稳，LLM 兜底覆盖口语化表达，错配检测兜住“分类对了但检索偏了”的情况。

---

### 4. 知识库的数据规模有多大？

#### 4.1 问题

面试官问“数据规模”，真正想确认的是：

1. 你有没有实测过，而不是拍脑袋？
2. 你说的“规模”是文档数、字符数，还是向量条数？
3. 当前规模为什么这么小？生产怎么扩？

#### 4.2 我们的做法

用仓库内工具 `meter_kb/interview_kit/data_scale.py` 统计 `data/docs/`：

| 口径 | 数值（2026-12-26 当前） | 说明 |
| --- | --- | --- |
| 文件数 | **300** | `data/docs/` 下 14 个业务目录，当前全部为 Markdown |
| 总字符数 | **745,888 chars** | UTF-8 解码后字符数，与切块/embedding 口径一致 |
| Milvus 子块数 | **946** | `meter_docs` 的 `count(*)`，即向量条数 |
| 总字节数 | 本次未统计 | 7 篇时期为 15734 bytes，仅作历史对照 |

> **以下为历史基线（7 篇语料时期），勿再作为当前结果引用**，仅保留对照价值：

按扩展名分组（7 篇时期全是 `.md`）：

| 扩展名 | 文件数 | 字符数 | 字节数 |
| --- | --- | --- | --- |
| `.md` | 7 | 7417 | 15734 |

逐文件（7 篇时期）：

| 文件 | 字节 |
| --- | --- |
| `DLT645通信规约.md` | 3033 |
| `智能电表故障码与报警处理.md` | 2845 |
| `电表误差分析与检定规程.md` | 2839 |
| `计量终端与采集系统.md` | 2544 |
| `电表接线与安装规范.md` | 2202 |
| `电表选型与技术参数.md` | 1984 |
| `README.md` | 287 |

#### 4.3 Milvus 向量条数怎么查

`meter_docs` 集合的行数 = **子块（child chunk）数**，不是文档数。查询方式：

**方式一：宿主机直接查（需 pymilvus + Milvus 已启动）**

```bash
python -c "
from pymilvus import MilvusClient
c = MilvusClient(uri='http://localhost:19530', token='root:Milvus')
print(c.query(collection_name='meter_docs', filter='', output_fields=['count(*)'], limit=1))
"
```

**方式二：在 ai-service 容器里查（容器内有 pymilvus）**

```bash
docker compose exec ai-service python -c "
from pymilvus import MilvusClient
c = MilvusClient(uri='http://milvus:19530', token='root:Milvus')
print(c.query(collection_name='meter_docs', filter='', output_fields=['count(*)'], limit=1))
"
```

**方式三：用仓库工具（Milvus 不可用时返回 None 并说明原因）**

```bash
python -c "from meter_kb.interview_kit.data_scale import vector_stats; print(vector_stats())"
```

`vector_stats` 优先 `count(*)`，旧版本不支持时回退分页计数（`data_scale.py:106-127`）。当前环境若未装 pymilvus 或 Milvus 未启动，`rows=None` 并给出原因，不会抛异常。

#### 4.4 统计口径必须说清楚

| 口径 | 含义 | 当前说明 |
| --- | --- | --- |
| 文档数 | `data/docs` 下参与入库的文件数 | 300 |
| 字符数 | UTF-8 解码后的字符数 | 745,888 |
| 字节数 | 磁盘字节数 | 本次未统计（7 篇时期为 15734） |
| **子块数** | `SentenceSplitter(1024/100)` 切出的 child 数 | **= Milvus 向量条数 = 946** |
| **母块数** | `SentenceSplitter(2048/0)` 切出的 parent 数 | **不单独入库**，存在 child 的 `metadata.parent_text` 里 |
| version 维度 | 每个 child 的 `metadata.version` | 按版本过滤、统计、清理 |

**关键事实**：`split_nodes_with_parents` 只返回 children（`index.py:44-92`），parents 被塞进 child 的 metadata（`parent_id` / `parent_text` / `parent_index`），**不会作为独立向量写入 Milvus**。所以：

```
Milvus rows = 子块数 ≠ 文档数
母块数 = 逻辑上的上下文块数，不是向量条数
```

按当前 300 篇 / 745,888 字、子块 1024/overlap 100 实测切出 **946 个子块**（`meter_docs` 的 `count(*)`）；7 篇时期只有 10 条上下。母块 2048 字，逻辑母块数更少。**不要直接说“300 个文档 = 300 条向量”**，这是面试常见扣分点。

#### 4.5 为什么这么做：规模如何从演示级扩到 300 篇、架构如何预留扩容

为什么这么做：演示阶段优先保证“链路可跑通、指标可复现”，扩到 300 篇后仍然靠版本化全量重建 + 增量入库支撑扩容，架构不依赖数据量。

- 这是**已扩容的真实语料**：300 篇 Markdown 覆盖 14 个业务目录，配套 `meter_golden_v2` 1004 条评测集（其中 24 条 v2 子集用于快速回归），仍不是生产全量。
- 生产环境按万级文档、百万级 chunk 设计，架构上已经预留了扩容能力。

#### 4.6 扩展到生产规模的方案

| 手段 | 现状 | 生产做法 |
| --- | --- | --- |
| 批量入库 | `insert_batch_size=64`（`index.py:336`） | 按文件/目录分批，失败重试，进度可观测 |
| 增量入库 | `add_new_documents` 按 `rel_path` 去重（`index.py:382-409`） | 监听文档变更，只追加新文件，不动旧数据 |
| 版本化 | `versioning.py` + `version` 字段 | 新版本全量构建 → 原子切换 → 旧版本保留可回滚 |
| 分区 | 单集合 + version 过滤 | 按租户/业务域分 collection 或 partition，减少过滤开销 |
| 统计 | 分页查全量（`INDEXED_FILES_QUERY_LIMIT=16384`） | 用 `count(*)`、按 version 聚合，避免全量拉回 |
| 清理 | `versioning.cleanup(version)` 按版本删除 | 定期清理 retired 版本，控制存储 |

#### 4.7 只用另一种会怎样（缺陷）

**只讲文档数**：

- “300 个文档”这个数字单独讲，无法反映切块后的真实向量规模；也无法评估检索延迟和存储。
- 面试官会追问“向量多少条”，答不上来就露怯。

**只讲向量条数**：

- 不知道语料覆盖了多少业务领域、多少字符，无法判断评测集的代表性。
- 向量条数受切块参数影响，换个 chunk_size 数字就变，不能单独作为“知识库规模”。

**正确说法**：文档数 + 字符数 + 子块数 + 母块数 + version 维度，五个口径一起给。

#### 4.8 代码位置

| 内容 | 位置 |
| --- | --- |
| 语料统计 `corpus_stats` | `meter_kb/interview_kit/data_scale.py:41-80` |
| 向量统计 `vector_stats` | `meter_kb/interview_kit/data_scale.py:83-148` |
| 规模报告 `scale_report` | `meter_kb/interview_kit/data_scale.py:151-193` |
| 子母切块 | `meter_kb/index.py:44-92` |
| 增量入库 | `meter_kb/index.py:382-409` |
| 版本统计 `_count_version_chunks` | `meter_kb/index.py:257-284` |
| 版本管理 | `meter_kb/versioning.py` |
| 集合名/查询上限 | `meter_kb/config.py:73-75` |

#### 4.9 面试一句话回答

> 当前知识库 300 个 Markdown、745,888 字符；Milvus 946 个子块。向量不是按文档存，是按 chunk 存，Milvus `meter_docs` 的行数等于子块数，不是文档数。母块 2048 字不单独入库，存在子块的 `parent_text` 里。生产按万级文档、百万级 chunk 设计，靠批量入库、`rel_path` 增量去重、版本化全量重建和原子切换支撑。

---

### 5. 用了哪些评测指标？如何指导调优？

#### 5.1 问题

评测指标不是“列得越多越好”，关键是：

1. 每个指标怎么算？
2. 指标低了，应该改什么？
3. 有没有真实基线数字？

#### 5.2 我们的做法：指标全貌

| 层 | 指标 | 实现位置 |
| --- | --- | --- |
| 检索 | Recall@k / Precision@k / Hit@k / MRR / nDCG@k | `meter_kb/evaluation.py:146-199`、`meter_kb/harness/metrics.py:234-244` |
| 生成 | BLEU / ROUGE-L / 引用准确率 / 幻觉率 | `meter_kb/evaluation.py:60-140` |
| 评审 | RAGAS 5 项：忠实度 / 答案相关性 / 上下文精确率 / 上下文召回 / 答案正确性 | `meter_kb/ragas_eval/runner.py:49-55`、`config.py:280-286` |
| 门禁 | 离线门禁 / RAGAS 门禁 | `meter_kb/ragas_eval/gate.py:14-29`、`config.py:300-307` |

#### 5.3 每个指标的计算方式

##### 5.3.1 检索层（文件级排序）

先 `rank_files`（`evaluation.py:146-155`）：同一文件多个 chunk 取**最高分**，再按分数降序，得到文件级排序。这与线上“同文件多块取最高分”的口径一致。

设 `E` 为期望文档集合，`TopK` 为前 k 个文件：

| 指标 | 公式 | 代码 |
| --- | --- | --- |
| **Recall@k** | `|TopK ∩ E| / |E|` | `evaluation.py:173-174` |
| **Precision@k** | `|TopK ∩ E| / k` | `evaluation.py:175` |
| **Hit@k** | `1 if |TopK ∩ E| > 0 else 0` | `evaluation.py:177` |
| **MRR** | `1 / rank_first_hit`，无命中为 0 | `evaluation.py:167-171` |
| **nDCG@k** | `DCG / IDCG`，二元相关性 | `evaluation.py:181-199` |

nDCG 的细节：

```
DCG@k  = Σ_{i=1..k} rel_i / log2(i+1)
IDCG@k = Σ_{i=1..min(|E|,k)} 1 / log2(i+1)
NDCG@k = DCG@k / IDCG@k
```

代码里用 `math.log2(i + 2)`、`i` 从 0 开始，等价于上式。

##### 5.3.2 生成层

**BLEU**（`evaluation.py:60-83`）：

- 字符级 token（中文按字、英文数字按字符），不是词级。
- 对 n=1..4 计算裁剪 n-gram 精度：`clipped = Σ min(count_hyp(g), count_ref(g))`，`precision_n = clipped / total_hyp_ngrams`。
- 几何平均 `exp(mean(log(precision_n)))`，再乘短句惩罚 `BP`：
  - `len(hyp) > len(ref)` → `BP=1`
  - 否则 `BP = exp(1 - len(ref)/len(hyp))`
- 任一层精度为 0 则跳过该层；全部为 0 返回 0。

**ROUGE-L**（`evaluation.py:86-101`）：

- 字符级最长公共子序列（LCS）。
- `P = LCS / len(hyp)`，`R = LCS / len(ref)`，`F1 = 2PR/(P+R)`。

**引用准确率 / 幻觉率**（`evaluation.py:104-140`）：

- 逐句切分（`。！？!?；;\n`）。
- 对每句去掉 `[来源:...]` 标记，计算“字符级最长匹配块总长度 / 句子长度”（`difflib.SequenceMatcher`）。
- `>= 0.6` 视为有上下文支撑（`SUPPORT_THRESHOLD=0.6`，`evaluation.py:27`）。
- 纯来源标注行豁免，计为 supported。
- `citationAccuracy = supported / total_sentences`
- `hallucinationRate = 1 - citationAccuracy`

##### 5.3.3 RAGAS 5 项

RAGAS 0.4 官方实现，输入 `user_input / response / retrieved_contexts / reference`（`runner.py:419-427`）：

| 指标 | 含义 | 计算口径（ragas 官方） |
| --- | --- | --- |
| **faithfulness 忠实度** | 答案有多少 claim 能被上下文支持 | 把答案拆成 claims，逐条让 LLM 判断是否可从上下文推出；`supported_claims / total_claims` |
| **answer_relevancy 答案相关性** | 答案是否直接回答用户问题 | 从答案反推若干问题，计算与 user_input 的 embedding 相似度（或相关 statement 比例） |
| **context_precision 上下文精确率** | 检索上下文里有多少是真正有用的 | LLM 逐条判断 context 对 ground truth 是否有用，计算 precision@k 的均值 |
| **context_recall 上下文召回** | 标准答案所需信息有多少被上下文覆盖 | LLM 判断 ground truth 的每条信息是否能归因到 contexts，计算 recall |
| **answer_correctness 答案正确性** | 答案与标准答案的事实一致性 | 事实正确性（TP/FP/FN）+ 语义相似度的加权组合 |

**门禁阈值**（`config.py:300-307`）：

| 指标 | 阈值 |
| --- | --- |
| faithfulness | `>= 0.70` |
| answer_relevancy | `>= 0.70` |
| context_precision | `>= 0.60` |
| context_recall | `>= 0.60` |
| answer_correctness | `>= 0.60` |
| hallucinationRate | `<= 0.40` |

单条用例还有更严的卡点：`faithfulness >= 0.5`、`answer_relevancy >= 0.5`（`runner.py:57`）。

离线门禁（RAGAS 不可用时，`gate.py:24-29`）：

| 指标 | 阈值 | 权重 |
| --- | --- | --- |
| recallAtK | `>= 0.70` | 1.0 |
| mrr | `>= 0.50` | 0.5 |
| hallucinationRate | `<= 0.40` | 1.0 |
| citationAccuracy | `>= 0.70` | 0.5 |

#### 5.4 真实基线数字

**当前真实重测（2026-12-26，300 篇知识库 + 真实 Milvus + 真实 LongCat-2.5）**：

| 口径 | 指标 | 数值 |
| --- | --- | --- |
| 检索（24 条 v2 子集，fast k=5） | Recall@5 / MRR | **0.3333 / 0.2396** |
| 检索（24 条 v2 子集，deep k=15，含本地 rerank） | Recall@15 / MRR | **0.5833 / 0.2259** |
| 生成（deep k=15，真实 LLM） | 引用准确率 / 幻觉率 | **0.9053 / 0.0947** |
| 生成（deep k=15，真实 LLM） | ROUGE-L / BLEU-4 | **0.1492 / 0.0504** |
| RAGAS（24 条分层抽样） | 通过率 / 门禁 | **75%（18/24）/ 通过** |
| RAGAS | faithfulness / answer_relevancy | **0.9025 / 0.8282** |
| RAGAS | context_precision / answer_correctness | **0.6097 / 0.6791** |
| 后端评测中心（10 组 × 8 条 = 88 条） | 整体通过率 | **77.27%（68/88）** |

> 来源：`data/kb_research/real_eval_facts.md`、`data/harness/runs/`（`5e5f81e13029` / `1e7b78edb636` / `7f1947593d57`）、RAGAS runId `1292ca66542f4c8798523b8f4f38c284`。

**历史基线（7 篇语料时期，24 条黄金集，离线 BM25 后端）——勿再作为当前结果引用，仅保留对照价值**：

| 指标 | 数值（历史） |
| --- | --- |
| 评测通过率 | **100%（24/24）** |
| Recall@5 | **1.0000** |
| MRR | **0.9688** |
| Precision@5 | 0.2000 |
| nDCG@5 | **0.9763** |
| ROUGE-L | **0.3481** |
| BLEU-4 | 0.2278 |
| 引用准确率 | **1.0000** |
| 幻觉率 | **0.0000** |

> **口径说明**：历史表这组数字来自 7 篇语料时期的离线 BM25 后端（外部 embedding/LLM 不可用时降级），只能说明当时「检索 + 离线生成」链路可回归，**不代表 300 篇语料下的线上效果**。当前结论以上面第一张表为准；RAGAS 已接入真实 LongCat judge，不再是 `degraded`。面试时不要把历史 BM25 的数字说成“线上 bge-m3 + rerank 的最终效果”。

#### 5.5 为什么这么做：指标如何指导调优

为什么这么做：指标的价值不在于“好看”，而在于能定位到具体环节。下表是“症状 → 可能原因 → 调优动作”的映射，先看检索层，再看生成层，避免一上来就改模型。

| 症状 | 可能原因 | 调优动作 | 代码/配置 |
| --- | --- | --- | --- |
| Recall@k 低 | top_k 太小、切块太碎、query 缺术语、意图错 | 调大 `retrieve_top_k`；加术语扩展；改 `rewrite_query`；检查切块 | `config.py:124-127`、`intent.py:236-241` |
| MRR 低 | 相关文档排后面、rerank 没发挥作用、文件覆盖差 | 调 rerank 模型/top_n；启用 `_ensure_file_coverage`；检查 hybrid 两路 | `retriever.py:333-352`、`retriever.py:267-298` |
| Precision@k 低 | top_k 太大、上下文噪声多、切块主题混杂 | 减小 `retrieve_top_k` / `rerank_top_k`；细化切块；加负向过滤 | `config.py:125-126` |
| nDCG@k 低 | 排序质量差、位置折损大 | 换更强 rerank；调整 RRF/加权；检查精确术语是否被压后 | `index.py:188`、`retriever.py:333-352` |
| BLEU/ROUGE-L 低 | 生成风格与标准答案差异大、答案过长/过短 | 改 prompt；控制输出长度；不要用词面指标衡量语义 | `evaluation.py:29-33` |
| 引用准确率低 | 上下文不足、模型自由发挥、引用格式错 | 加引用约束；减少噪声；用 `structured_sources` 结构化引用 | `retriever.py:231-264`、`config.py:231-237` |
| 幻觉率高 | 上下文无关、模型硬答、检索没召回 | 加拒答；rerank 提纯；`guard_answer` 降级；域外阈值 0.3 | `hallucination.py:228-261`、`config.py:151` |
| RAGAS faithfulness 低 | 答案有 unsupported claim | 提高上下文纯度；rerank；prompt 约束；拒答 | `config.py:300-307` |
| RAGAS answer_relevancy 低 | 答案啰嗦、偏题 | prompt 要求“结论先行”；减少上下文噪声 | `config.py:231-237` |
| RAGAS context_precision 低 | 上下文里无关块多 | 减 top_k；rerank；文件覆盖策略调整 | `retriever.py:267-298` |
| RAGAS context_recall 低 | 标准答案所需信息没被召回 | 增大 top_k；改进切块；补文档 | `config.py:124-127`、`index.py:44-92` |

#### 5.6 只用另一种会怎样（缺陷）

**只看 BLEU/ROUGE-L**：

- 词面指标，同义改写会被判低分；无法判断“答案是否真的来自上下文”。
- 模型可以堆砌标准答案里的词，BLEU 高但事实错误。

**只看 RAGAS**：

- 依赖评审 LLM，成本高、有主观性；不同 judge 模型结果可能不同。
- 无法替代检索层指标：RAGAS 低分时，你不知道是检索没召回还是生成编造。

**只看 Recall**：

- 召回高不代表答案好；可能召回了一堆相关但互相矛盾的文档，生成仍然幻觉。
- 不看 Precision，上下文噪声会拖垮生成。

**我们的做法**：检索层（Recall/MRR/Precision/nDCG）+ 生成层（BLEU/ROUGE/引用/幻觉）+ 评审层（RAGAS）+ 门禁，四层一起看；先定位“检索问题”还是“生成问题”，再动手。

#### 5.7 代码位置

| 内容 | 位置 |
| --- | --- |
| 判定阈值 | `meter_kb/evaluation.py:23-27` |
| BLEU | `meter_kb/evaluation.py:60-83` |
| ROUGE-L | `meter_kb/evaluation.py:86-101` |
| 引用/幻觉 | `meter_kb/evaluation.py:104-140` |
| 文件级排序 `rank_files` | `meter_kb/evaluation.py:146-155` |
| 检索指标 `retrieval_metrics` | `meter_kb/evaluation.py:158-178` |
| nDCG `ndcg_at_k` | `meter_kb/evaluation.py:181-199` |
| harness 指标注册 | `meter_kb/harness/metrics.py:234-253` |
| RAGAS 指标名 | `meter_kb/ragas_eval/runner.py:49-55` |
| RAGAS 配置/门禁 | `meter_kb/config.py:268-308` |
| 门禁实现 | `meter_kb/ragas_eval/gate.py:57-113` |
| 报告指标标签 | `meter_kb/ragas_eval/report.py:21-31` |

#### 5.8 面试一句话回答

> 我们分四层：检索层 Recall@k / Precision@k / Hit@k / MRR / nDCG@k，按文件级排序算；生成层 BLEU / ROUGE-L / 引用准确率 / 幻觉率；评审层 RAGAS 5 项（忠实度、答案相关性、上下文精确率、上下文召回、答案正确性）；最后用门禁卡阈值。指标不是只看总分，而是先看检索层定位“没召回”还是“排序差”，再看生成层定位“幻觉”还是“引用弱”。比如 Recall 低就调 top_k/补术语/改改写，MRR 低就调 rerank，幻觉高就加引用约束和拒答。

---

### 6. 评测集的标准答案是怎么构建的？如何校验？

#### 6.1 问题

评测集最大的风险不是“题不够多”，而是“标准答案本身错了”。如果标准答案错，所有指标都会误导调优。我们要回答：

1. 24 条怎么来的？
2. 标准答案怎么写、怎么校验？
3. 怎么防止“标准答案本身错”？

#### 6.2 我们的做法：数据集结构

文件：`data/eval/datasets/meter_golden_v1.v1.0.json`（24 条）。

> 说明：v1（24 条）是早期版本；当前线上数据集为 `meter_golden_v2.v1.0.json`（**1004 条**，10 个归一化分组，easy 440 / medium 513 / hard 51），其中 24 条 v2 子集用于快速回归。本节的字段定义与构建方法对 v2 同样适用。

字段（`ragas_eval/dataset.py:35-46`）：

| 字段 | 含义 | 示例 |
| --- | --- | --- |
| `id` | 用例编号 | `c01` |
| `group` | 业务分组 | `误差检定` |
| `question` | 用户问题 | `0.5S 级电表在 Imax、cosφ=1 条件下的基本误差限是多少？` |
| `expectedAnswer` | 标准答案 | `0.5S 级电表在 0.05In≤I≤Imax、cosφ=1 条件下的基本误差限为 ±0.5%。` |
| `expectedDocs` | 期望命中文件（可多个） | `["电表误差分析与检定规程.md"]` |
| `tags` | 标签 | `["准确度等级", "误差限"]` |
| `difficulty` | 难度 | `easy` / `normal` / `hard` |

**分组分布**（6 组）：

| 分组 | 条数 | 用例 |
| --- | --- | --- |
| 误差检定 | 5 | c01-c05 |
| 故障码 | 5 | c06-c10 |
| 通信规约 | 5 | c11-c15 |
| 接线安装 | 3 | c16-c18 |
| 选型参数 | 3 | c19-c21 |
| 计量终端 | 3 | c22-c24 |

**难度分布**：

| 难度 | 条数 | 占比 |
| --- | --- | --- |
| easy | 11 | 45.8% |
| normal | 10 | 41.7% |
| hard | 3 | 12.5% |

> 诚实说：hard 只有 3 条（c09 反窃电组合、c18 三相 11 端子、c24 线损原因），偏少。生产建议把 hard 提到 20%~30%，否则评测对“复杂跨文档问题”的区分度不够。

#### 6.3 构建流程（8 步）

```
① 选领域
   └─ 从业务高频场景选 6 组：误差检定 / 故障码 / 通信规约 / 接线安装 / 选型参数 / 计量终端
        ↓
② 定分组与难度配额
   └─ 每组 3~5 条；easy/normal/hard 按比例（当前 11/10/3）
        ↓
③ 写问题
   └─ 覆盖三类：精确术语型（Err-08）、语义改写型（表走快了）、跨文档型（线损原因）
        ↓
④ 写标准答案
   └─ 必须能在 expectedDocs 里逐句定位；包含关键数字/术语；不用模型生成
        ↓
⑤ 标期望文档
   └─ 直接标入库文件名；可多个；文件名必须真实存在
        ↓
⑥ 打标签 / 难度
   └─ tags 用于分组分析；difficulty 用于分层统计
        ↓
⑦ 双人复核
   └─ 一人写、一人核；逐句与文档原文比对；抽检 20%
        ↓
⑧ 入库版本化
   └─ save_dataset → data/eval/datasets/{id}.v{version}.json
      load_dataset_by_id 按 id/version 读取
```

#### 6.4 为什么这么做：校验标准

| 校验项 | 标准 | 为什么 |
| --- | --- | --- |
| **可溯源** | 标准答案的每一条关键信息，都能在 `expectedDocs` 里找到原文依据 | 否则 BLEU/ROUGE 和 RAGAS 都会把“模型编造”判成“正确” |
| **无歧义** | 一个问题只有一个可接受的答案；避免“可能/大概/视情况” | 有歧义的题会让不同评审模型给出不同分 |
| **长度适中** | 答案不宜过长（否则 ROUGE-L 被稀释）也不宜过短（否则无法覆盖要点） | 保证生成指标有区分度 |
| **覆盖核心术语** | 至少包含一个领域术语：`Err-08`、`DL/T 645`、`0.5S`、`Imax`、`CT` 等 | 保证检索层能考察精确 token 召回 |
| **难度分布合理** | easy/normal/hard 都有；hard 不能太少 | 分层分析才能发现“复杂问题”的短板 |
| **期望文档准确** | `expectedDocs` 的文件名必须存在于 `data/docs` | 否则 Recall 永远算不对 |
| **可复现** | 同一份数据集 + 同一模式 + 同一 k，指标可比 | 调参前后才能证明“变好还是变坏” |

#### 6.5 怎么防“标准答案本身错”

1. **不用模型生成标准答案**：标准答案人工按规程原文写，避免“用模型评模型”的循环论证。
2. **双人复核**：一人写、一人核；重点核对数字、标准号、端子号、控制码。
3. **逐句比对**：把标准答案拆句，逐句到 `expectedDocs` 里找原文；找不到就删或改。
4. **抽检**：每次版本更新抽检 20%，重点看 hard 和跨文档题。
5. **版本化**：数据集文件按 `{id}.v{version}.json` 保存，改错了能回滚。
6. **badcase 回灌**：线上发现答错的题，补进评测集，形成闭环。
7. **CI 校验（建议）**：加载数据集时校验 `expectedDocs` 是否都存在；当前 `load_dataset` 没有做这个校验，是已知缺口。

#### 6.6 只用另一种会怎样（缺陷）

**只靠模型生成标准答案**：

- 模型可能编造标准号、限值、端子号；标准答案错，评测全错。
- 无法追溯“这个答案依据哪份文档”，RAGAS 的 context_recall 也会失真。

**只靠人工、没有版本化**：

- 改了一条答案，历史指标不可比；多人协作口径漂移。
- 没有 badcase 回灌，评测集和线上问题脱节。

**只覆盖 easy**：

- Recall/MRR 看起来很美，但复杂问题（跨文档、多实体、反窃电组合）一塌糊涂。
- 当前 hard 只有 3 条，就是需要补的方向。

#### 6.7 代码位置

| 内容 | 位置 |
| --- | --- |
| 数据集文件 | `data/eval/datasets/meter_golden_v1.v1.0.json` |
| `EvalCase` / `EvalDataset` | `meter_kb/ragas_eval/dataset.py:35-59` |
| 读取 `load_dataset` | `meter_kb/ragas_eval/dataset.py:90-103` |
| 保存 `save_dataset` | `meter_kb/ragas_eval/dataset.py:106-120` |
| 按 id/version 读取 | `meter_kb/ragas_eval/dataset.py:149-166` |
| 转 ragas 样本 | `meter_kb/ragas_eval/dataset.py:212-223` |

#### 6.8 面试一句话回答

> 24 条黄金集是按 6 个业务分组人工构建的，每条有 question、expectedAnswer、expectedDocs、tags、difficulty。标准答案必须能在期望文档里逐句定位，不用模型生成，避免循环论证；写完后双人复核 + 抽检 20%，再按版本入库。校验重点是可溯源、无歧义、长度适中、覆盖核心术语、难度分布合理。v1 时期 hard 只有 3 条，当前 v2 已扩到 1004 条、hard 51 条，后续继续补复杂跨文档题，并把线上 badcase 回灌。

---

### 7. 支持哪些上传格式？解析流程是怎样的？

#### 7.1 问题

企业知识库的文档格式很杂：Markdown、Word、PDF、Excel、PPT、CSV。要回答：

1. 支持哪些格式？
2. 每种格式怎么解析？
3. 解析失败怎么办？

#### 7.2 我们的做法：支持的格式

`meter_kb/config.py:88-97`：

```python
SUPPORTED_EXTS = [
    ".txt", ".md", ".docx", ".pdf",
    ".xlsx", ".xls", ".pptx", ".csv",
]
```

共 **8 种**：`md / txt / docx / pdf / xlsx / xls / pptx / csv`。

**明确排除 `.doc`**：`.doc` 是 OLE 二进制，直接读出来是乱码，必须先转 `.docx` 再入库（`config.py:87` 注释）。

#### 7.3 为什么这么做：入库与附件两条解析链路

| 链路 | 场景 | 入口 | 特点 |
| --- | --- | --- | --- |
| **入库链路** | `data/docs` 下的文档建索引 | `index.load_documents` → `SimpleDirectoryReader` | 递归目录、按 `required_exts` 过滤、输出 LlamaIndex `Document` |
| **附件链路** | 用户临时上传、只作为本轮上下文 | `readers/attachment.extract_text` | 直接读字节、不落盘、超长截断、图片交视觉模型 |

**入库链路**（`index.py:133-147`）：

```python
documents = SimpleDirectoryReader(
    input_dir=DOCS_DIR,
    recursive=True,
    required_exts=SUPPORTED_EXTS,
).load_data()
```

LlamaIndex 按扩展名分发到内置 reader：

| 格式 | 入库解析器 | 附件解析器 |
| --- | --- | --- |
| `.md` / `.txt` | 文本读取 | `_read_text_like`：UTF-8-sig → GBK → latin-1 |
| `.csv` | 文本/表格读取 | `_read_text_like` + `csv.reader`，行内用 `\t` 拼接 |
| `.docx` | python-docx | `Document(tmp_path).paragraphs`，逐段取 `p.text` |
| `.pdf` | pypdf | `PdfReader(BytesIO(data)).pages[*].extract_text()` |
| `.xlsx` / `.xls` | pandas/openpyxl | `openpyxl.load_workbook(read_only=True, data_only=True)`，按工作表输出 `[工作表: ...]` + `\t` 行 |
| `.pptx` | python-pptx | `Presentation(tmp_path)`，按页输出 `[第 N 页]` + 文本框 |
| 图片 | — | `vision.describe_image` 多模态模型转文字描述 |

**统一表示**：解析后都是 `Document(text, metadata)`，metadata 至少包含：

| key | 含义 |
| --- | --- |
| `file_name` | 文件名（用于检索结果展示、引用） |
| `file_path` | 原始路径 |
| `rel_path` | 相对 `DOCS_DIR` 的 POSIX 路径（增量去重键，`index.py:95-103`） |
| `version` | 切块时写入的版本号（`index.py:69`） |
| `table_count` / `image_count` / `table_digest` | 可选版面摘要（仅 `with_layout=True` 时写入，见第 8 节） |

#### 7.4 解析后的处理

```
原始文件
  │
  ├─ SimpleDirectoryReader / attachment.extract_text
  │    └─ 统一为 Document(text, metadata)
  │
  ├─ split_nodes_with_parents
  │    ├─ 母块：SentenceSplitter(2048, overlap=0)
  │    └─ 子块：SentenceSplitter(1024, overlap=100)
  │         └─ child.metadata: parent_id / parent_text / parent_index / version
  │
  └─ VectorStoreIndex 写入 Milvus（bge-m3 1024 维 + BM25 稀疏）
```

#### 7.5 解析失败的处理

| 场景 | 当前行为 | 评价 |
| --- | --- | --- |
| 附件格式不支持 | `_read_office` 抛 `ValueError("暂不支持的文档格式：{suffix}")`（`attachment.py:111`） | 由 API 层转成前端提示；单文件失败不影响其他文件 |
| 附件超长 | 截断到 `MAX_TEXT_CHARS=200_000` 并追加“内容过长已截断”（`attachment.py:21,124-126`） | 防止撑爆上下文 |
| 图片识别失败 | `describe_image` 返回“（图片识别无结果）”或抛错，由调用方兜底 | 不阻断文本解析 |
| 文档内图片提取失败 | `parse_with_layout` 捕获异常，`images=[]`（`doc.py:267-272`） | 文本/表格继续 |
| 入库单文件损坏 | `load_documents` **没有逐文件 try/except** | **已知缺口**：一个损坏文件可能中断整批入库 |
| `.xls` 旧二进制 | `attachment` 用 openpyxl 读 `.xls`，openpyxl 实际不支持 `.xls` | **已知缺口**：建议转 `.xlsx`，或引入 `xlrd` |
| 扫描版 PDF | pypdf 只能取文本层，无文本层则空 | **已知缺口**：需要 OCR 或视觉模型 |

#### 7.6 只用另一种会怎样（缺陷）

**只支持 Markdown**：

- 企业里大量 Word/PDF/Excel/PPT，覆盖率不够；用户上传附件也无法处理。
- 表格/图片信息丢失，检索只能看到纯文本。

**所有格式都用同一种“硬解析”**：

- `.doc` OLE 二进制读出乱码；扫描版 PDF 读出空串；`.xls` 用 openpyxl 直接失败。
- 解析失败没有降级，整批入库中断。

**正确做法**：按格式选解析器 + 统一 Document 表示 + 失败降级/提示 + 已知边界明确标注。

#### 7.7 代码位置

| 内容 | 位置 |
| --- | --- |
| 支持格式 | `meter_kb/config.py:88-97` |
| 入库读取 | `meter_kb/index.py:133-147` |
| 附件文本类型 | `meter_kb/readers/attachment.py:17-19` |
| 文本读取 `_read_text_like` | `meter_kb/readers/attachment.py:32-46` |
| Office 解析 `_read_office` | `meter_kb/readers/attachment.py:49-111` |
| 附件入口 `extract_text` | `meter_kb/readers/attachment.py:114-126` |
| 图片识别 | `meter_kb/readers/vision.py:26-38` |
| 版面解析 | `meter_kb/readers/doc.py:259-284` |

#### 7.8 面试一句话回答

> 入库支持 8 种格式：md/txt/docx/pdf/xlsx/xls/pptx/csv，明确排除 .doc（OLE 二进制读出来是乱码，必须先转 docx）。入库走 SimpleDirectoryReader 按扩展名分发到 python-docx/pypdf/openpyxl/python-pptx；临时附件走 attachment.extract_text，直接读字节、不落盘、超长截断。解析后统一成 Document(text, metadata)，再走子母切块和向量化。失败处理是单文件失败不阻断整批、前端给提示；但当前入库链路还没有逐文件 try/except，.xls 和扫描版 PDF 也是已知边界。

---

### 8. 文档里的图片和表格怎么处理？

#### 8.1 问题

电表文档里大量“参数表、接线图、铭牌照片、报文截图”。纯文本检索会丢掉这些关键信息。要回答：

1. 表格怎么结构化？
2. 图片怎么进检索？
3. 存什么、丢什么？局限在哪？

#### 8.2 我们的做法：表格三种来源 → 结构化 rows

实现文件：`meter_kb/readers/doc.py`。

`extract_tables(text)`（`doc.py:232-245`）支持三种来源：

| 来源 | 解析函数 | 识别规则 |
| --- | --- | --- |
| Markdown 表格 | `_parse_md_tables`（`doc.py:124-140`） | 以 `|` 开头的连续行；分隔行 `---` / `:--:`；上一行为表头 |
| HTML 表格 | `_parse_html_tables`（`doc.py:179-196`） | `<table` … `</table>` 正则 + `HTMLParser` 抽 `tr/td/th` |
| 纯文本对齐表格 | `_parse_plain_tables`（`doc.py:203-229`） | 连续 ≥2 行、列数一致且 ≥2 列；按制表符或 2+ 空格分列 |

输出结构：

```python
{
  "caption": "表格上方最近一行文本（表标题）",
  "rows": [["表头1", "表头2"], ["值1", "值2"]],
  "html_or_md": "原始 Markdown 或 HTML 片段"
}
```

**表格标题**：`_find_caption` 向上找最近一行非空文本，去掉 Markdown 井号（`doc.py:96-102`）。

**示例**：`电表误差分析与检定规程.md` 里的误差限表，会被解析成：

```text
caption: 基本误差限（以百分数表示）随负载电流与功率因数变化：
rows:
  ["负载点", "0.5S 级（%）", "1.0 级（%）", "2.0 级（%）"]
  ["0.01In ≤ I < 0.05In，cosφ=1", "±1.5", "±2.0", "±3.0"]
  ["0.05In ≤ I ≤ Imax，cosφ=1", "±0.5", "±1.0", "±2.0"]
  ["0.05In ≤ I ≤ Imax，cosφ=0.5L", "±0.6", "±1.5", "±2.5"]
```

#### 8.3 图片：多模态模型转文字描述

实现文件：`meter_kb/readers/vision.py`。

**（1）单图理解 `describe_image`**（`vision.py:26-38`）

- 把图片 base64 编码，交给多模态 LLM（与文本对话共用 `config.py` 的模型配置）。
- Prompt 要求模型先判断图片类型（手册截图/故障码照片/报文截图/校表装置界面/电表铭牌/图纸局部），再列出识别出的文字与参数（故障码、标准编号、报文、校准参数、误差数据、电压电流范围、铭牌参数、仪表状态）。
- 返回中文描述文本；无结果返回“（图片识别无结果）”。

**（2）文档内图片引用提取 `extract_images`**（`vision.py:100-114`）

- PDF：`pypdf` 逐页取 `page.images`，同时取页内文本前 80 字作为 `text_hint`；有文本但无嵌入图片时给占位条目。
- Word：`python-docx` 遍历 `doc.part.rels`，找 `image` 关系。
- 返回 `[{name, page, bbox, text_hint}]`；不支持的类型返回 `[]`。

#### 8.4 存储：表格序列化 + metadata 摘要；图片描述入库

**版面解析 `parse_with_layout`**（`doc.py:259-284`）返回：

```python
{
  "text": "全文纯文本",
  "tables": [{"caption", "rows", "html_or_md"}, ...],
  "images": [{"name", "page", "bbox", "text_hint"}, ...],
  "meta": {
    "file_name", "ext", "size", "char_count",
    "table_count", "image_count"
  }
}
```

**入库 metadata**（`index.py:116-130`）：

```python
def _attach_layout_metadata(doc) -> None:
    ...
    doc.metadata["table_count"] = meta.get("table_count", 0)
    doc.metadata["image_count"] = meta.get("image_count", 0)
    doc.metadata["table_digest"] = _table_digest(layout.get("tables") or [])
```

`_table_digest`（`index.py:106-113`）把表格结构压成一行摘要：

```text
"3 张表；首表：参数|典型值"
```

**存储策略**：

| 内容 | 存什么 | 不存什么 |
| --- | --- | --- |
| 表格 | 序列化为文本块（Markdown/HTML/对齐文本）入库；metadata 存 `table_count` + `table_digest` | 不存原始图片/二进制 |
| 图片 | 视觉模型生成的文字描述入库；`image_count` 存 metadata | **原图不进向量库**，只保留文件引用/描述 |
| 文档 | 纯文本 + 子母块 | 不存版面坐标（当前 `bbox=None`） |

> **重要诚实说明**：`load_documents(with_layout=False)` 默认**不开启**版面解析（`index.py:133-147`），`create_or_load_index` 调用的是 `load_documents()`（`index.py:310`），所以**默认入库链路不会写 `table_count/image_count/table_digest`**。该能力目前通过 `/rag-guard/parse` 接口暴露（`routers/rag_guard.py:122-130`）。要让它进索引，需要显式 `load_documents(with_layout=True)` 或在入库前调用 `parse_with_layout`。这是“能力已实现、默认未启用”的典型状态，面试要讲清楚。

#### 8.5 为什么这么做

- **表格不能只当普通文本**：Markdown 表格直接切块，可能把表头和数据拆到不同 chunk；结构化后能保留“表头 + 行”的对应关系。
- **图片不能直接 embedding**：当前 embedding 是文本模型，图片需要先转成文字描述；描述里保留故障码、参数、铭牌信息，才能被检索。
- **metadata 摘要**：`table_digest` 让前端/检索结果能快速展示“这份文档有几张表、首表是什么”，不用每次解析全文。

#### 8.6 局限与改进方向

| 局限 | 说明 | 改进 |
| --- | --- | --- |
| 扫描版 PDF 无文字层 | pypdf 取不到文本，表格/正文都丢 | OCR（PaddleOCR/Tesseract）+ 版面分析 |
| 复杂合并单元格 | `rows` 是扁平二维数组，合并单元格会错位 | 保留 `rowspan/colspan`，输出 HTML/JSON |
| 图表/公式 | 视觉模型只能“描述”，不能还原公式 | 保留 LaTeX/原文截图；公式单独走视觉模型 |
| 图片描述可能幻觉 | 多模态模型可能编造参数 | 描述 + 原文截图双存；关键参数人工抽检 |
| 默认入库未启用版面解析 | `with_layout=False` | 入库前显式开启；把 `table_digest` 纳入检索 metadata |
| 表格切块策略 | 当前 `extract_tables` 产出结构，但默认入库仍由 `SimpleDirectoryReader` 处理文本 | 把表格序列化成独立文本块，标注“表头 + 行” |

#### 8.7 只用另一种会怎样（缺陷）

**只存原文**：

- 表格被当成普通文本，表头和数据可能跨 chunk；图片完全不可检索。
- 用户问“0.5S 级在 Imax 下的误差限”，如果表格被切碎，召回会失败。

**只存摘要**：

- `table_digest` 只有“3 张表；首表：参数|典型值”，没有具体数值；用户问具体限值仍答不出。
- 图片描述太短会丢参数。

**正确做法**：表格结构化 + 序列化文本入库 + metadata 摘要；图片描述入库 + 原图留存；关键数值保留在文本块里。

#### 8.8 代码位置

| 内容 | 位置 |
| --- | --- |
| 表格抽取 `extract_tables` | `meter_kb/readers/doc.py:232-245` |
| Markdown 表格 | `meter_kb/readers/doc.py:124-140` |
| HTML 表格 | `meter_kb/readers/doc.py:179-196` |
| 纯文本对齐表格 | `meter_kb/readers/doc.py:203-229` |
| 版面解析 `parse_with_layout` | `meter_kb/readers/doc.py:259-284` |
| 图片描述 `describe_image` | `meter_kb/readers/vision.py:26-38` |
| 文档内图片 `extract_images` | `meter_kb/readers/vision.py:100-114` |
| metadata 写入 | `meter_kb/index.py:116-130` |
| 表格摘要 `_table_digest` | `meter_kb/index.py:106-113` |
| HTTP 解析接口 | `meter-kb-platform/ai-service/routers/rag_guard.py:122-130` |

#### 8.9 面试一句话回答

> 表格我们支持 Markdown、HTML、纯文本对齐三种来源，抽成 caption + rows + 原始片段，再序列化成文本块入库，metadata 存 table_count 和 table_digest；图片走多模态模型先转成文字描述（类型 + 文字 + 参数），描述入库，原图不进向量。局限是扫描版 PDF 没文字层、合并单元格会错位、图片描述可能幻觉；改进方向是 OCR + 版面分析 + 表格 JSON 化。另外默认入库链路还没开启 with_layout，这个能力目前通过 /rag-guard/parse 暴露，是下一步要接进索引的。

---

### 9. 有没有对知识库文档本身做内容审核或质量把控？

#### 9.1 问题

RAG 的垃圾进垃圾出：空文件、乱码、重复段落、敏感信息、缺标题、缺表格，都会污染索引。要回答：

1. 审核什么？
2. 在入库前还是入库后？
3. 实测结果如何？

#### 9.2 我们的做法

实现文件：`meter_kb/rag_guard/review.py`（纯标准库）。

**审核项与评分**（`review_document`，`review.py:92-173`）：

| 检查项 | 规则 | 扣分 |
| --- | --- | --- |
| 空文件 | `text.strip()` 为空 | 直接 0 分 |
| 过短 | 正文 `< 100` 字（`_MIN_LENGTH=100`） | -30 |
| 乱码（严重） | 替换符/私用区/控制字符比例 `> 10%` | -40 |
| 乱码（轻微） | 乱码比例 `> 3%` | -15 |
| 重复段落（严重） | 相邻 200 字窗口哈希重复比例 `> 50%` | -20 |
| 重复段落（轻微） | 重复比例 `> 30%` | -10 |
| 敏感信息 | 手机号 / 身份证号 / 密钥口令正则 | 每类 -50 |
| 标题层级缺失 | 没有 Markdown `#` 标题 | -5 |
| 表格/图片缺失 | 没有表格也没有图片 | info，不扣分 |

**敏感信息正则**（`review.py:22-32`）：

- 手机号：`1[3-9]\d{9}`
- 身份证号：`\d{17}[\dXx]`
- 密钥/口令：`api_key / access_key / secret / password / passwd / token` 后接 `:`/`=` 和 6 位以上值

**重复段落检测**（`review.py:59-74`）：

- 窗口 200 字、步长 100 字（`_DUP_WINDOW=200`、`_DUP_STEP=100`）。
- 每个窗口算 MD5，重复窗口数 / 总窗口数 = 重复比例。
- 这是 MinHash 的简化版：不做真正的 MinHash 签名，只用“固定窗口哈希重复”近似。

**评分与 verdict**（`review.py:47-50,160-166`）：

```python
_REJECT_SCORE = 60
_WARN_SCORE = 85
_MIN_LENGTH = 100

score = max(0, min(100, score))
if score < 60:      verdict = "reject"
elif score < 85:    verdict = "warn"
else:               verdict = "pass"
```

**整库审核 `review_corpus`**（`review.py:187-211`）：

- 递归 `rglob("*")` 遍历 `docs_dir` 下所有文件。
- 每个文件 `_read_text`（UTF-8-sig → UTF-8 → GBK → latin-1），调用 `review_document`。
- 返回 `{total, passed, warned, rejected, items}`。

**质量报告 `build_quality_report`**（`review.py:214-240`）：

- 输出 Markdown：总数、pass/warn/reject 数、明细表（文件、评分、结论、问题）。

#### 9.3 实测结果

对 `data/docs` 运行 `review_corpus`：

```text
total=7, passed=7, warned=0, rejected=0
```

| 文件 | 评分 | 结论 | 问题 |
| --- | --- | --- | --- |
| `DLT645通信规约.md` | 100 | pass | — |
| `README.md` | 100 | pass | info：未检测到表格或图片 |
| `智能电表故障码与报警处理.md` | 100 | pass | — |
| `电表接线与安装规范.md` | 100 | pass | info：未检测到表格或图片 |
| `电表误差分析与检定规程.md` | 100 | pass | — |
| `电表选型与技术参数.md` | 100 | pass | — |
| `计量终端与采集系统.md` | 100 | pass | info：未检测到表格或图片 |

> 7/7 passed。3 个文档有 info 级“缺表格/图片”提示，但不扣分；这是“结构建议”，不是质量问题。
> **口径提醒**：以上是 7 篇语料时期的结果（历史基线）；当前 300 篇语料未在本文重跑全量审核统计，数字以 `review_corpus('data/docs')` 实测为准。

#### 9.4 为什么这么做：入库前拦截 + 入库后巡检

**建议：入库前拦截 + 入库后巡检，两层都做。**

| 阶段 | 动作 | 目的 |
| --- | --- | --- |
| **入库前** | 对每个待入库文件调用 `review_document`；`reject` 直接阻断，`warn` 转人工确认，`pass` 放行 | 防止脏数据进索引；错误内容一旦入库，检索会持续污染 |
| **入库后** | 定期 `review_corpus` 巡检；发现 `reject`/`warn` 触发版本回滚或重新构建 | 文档更新后质量可能退化；巡检能兜住 |
| **版本化** | `versioning.rollback()` 可回到上一个 active 版本 | 错误内容可回滚，不永久污染 |

> **诚实说明**：当前 `review.py` 是“可调用能力”，通过 `/rag-guard/corpus-review` 暴露（`routers/rag_guard.py:112-119`），**尚未在 `create_or_load_index` 入库前强制调用**。所以现在的实际状态是“有审核工具 + 手动/接口触发”，不是“入库自动拦截”。下一步应该把 `review_document` 接到 `load_documents` 之后、`split_nodes_with_parents` 之前，按 verdict 决定放行/阻断/转人工。

#### 9.5 只用另一种会怎样（缺陷）

**只靠人工审核**：

- 文档量大时不可扩展；人工容易漏掉乱码、重复、敏感信息。
- 没有统一评分，口径不一致。

**只靠规则审核**：

- 规则能抓“空/短/乱码/重复/敏感/标题”，但抓不到“内容过时、事实错误、版权问题、表格数据错误”。
- 需要人工抽检高风险项，规则只负责“明显的脏数据”。

**只做入库后审核**：

- 脏数据已经进索引，用户已经问到错误答案；再清理成本高。
- 正确做法是“入库前拦截 + 入库后巡检”。

#### 9.6 代码位置

| 内容 | 位置 |
| --- | --- |
| 敏感信息正则 | `meter_kb/rag_guard/review.py:22-32` |
| 乱码正则 | `meter_kb/rag_guard/review.py:41` |
| 重复窗口参数 | `meter_kb/rag_guard/review.py:44-45` |
| 阈值 | `meter_kb/rag_guard/review.py:47-50` |
| 单文档审核 `review_document` | `meter_kb/rag_guard/review.py:92-173` |
| 整库审核 `review_corpus` | `meter_kb/rag_guard/review.py:187-211` |
| 质量报告 `build_quality_report` | `meter_kb/rag_guard/review.py:214-240` |
| HTTP 接口 | `meter-kb-platform/ai-service/routers/rag_guard.py:112-119` |

#### 9.7 面试一句话回答

> 我们做了入库内容审核：空文件/过短、乱码比例、重复段落（200 字窗口哈希）、手机号/身份证/密钥正则、标题层级、表格图片缺失，按 100 分制扣分，<60 reject、<85 warn、其余 pass。7 篇语料时期实测 7/7 passed、3 个只有 info 级“缺表格图片”提示（历史基线，勿作为当前 300 篇语料的结果引用；300 篇未在本文重跑该统计）。审核建议入库前拦截 + 入库后巡检：reject 阻断、warn 转人工、版本化可回滚。当前审核工具已经实现并通过 /rag-guard/corpus-review 暴露，但还没在入库主链路强制调用，这是下一步要接的。

---

### 10. 怎么避免模型编造答案？有哪些校验？

#### 10.1 问题

RAG 的幻觉主要来自三处：

1. 检索到的上下文不足，模型“自由发挥”。
2. 模型把上下文里的数字/标准号记错。
3. 上下文和问题无关，模型仍然硬答。

要回答：

1. 运行时怎么校验？
2. 不通过怎么办？
3. 事前怎么预防？

#### 10.2 我们的做法：四层校验 + 降级

实现文件：`meter_kb/rag_guard/hallucination.py`（纯标准库）。

**四层校验 `verify_answer`**（`hallucination.py:108-196`）：

| 层 | 检查 | 规则 | 阈值 |
| --- | --- | --- | --- |
| ① 引用校验 | 答案里的 `[来源:xxx]` 必须存在于检索到的文件名集合 | 正则 `\[(?:来源\|source)\s*[:：]\s*([^\]]+)\]`；文件名互相包含即通过 | 无 |
| ② 句子支撑 | 每个句子与上下文的字符 bigram 重叠率 | `overlap = |bigrams(sent) ∩ bigrams(ctx)| / |bigrams(sent)|` | `< 0.6` 标记 unsupported（`DEFAULT_THRESHOLDS["sentence_overlap"]=0.6`，`hallucination.py:37-40`） |
| ③ 数字校验 | 答案里的数字必须在上下文出现 | 正则 `\d+(?:\.\d+)?`；`num in ctx_text`，或格式化后匹配 | 无 |
| ④ 拒答判定 | 上下文与问题完全无关时，答案必须包含拒答话术 | 问题与上下文 bigram 重叠率 `< 0.2` 视为无关；答案不含拒答话术则违规 | `question_context_overlap=0.2` |

**综合评分**（`hallucination.py:154-166`）：

```python
score = 0.25 * citation_ok
      + 0.35 * sentence_score
      + 0.25 * number_score
      + 0.15 * refusal_score

faithful = citations_ok
           and not unsupported_sentences
           and not unsupported_numbers
           and not refusal_violation
```

**降级 `guard_answer`**（`hallucination.py:228-261`）：

- `faithful=True` → 原答案返回，`blocked=False`。
- `faithful=False` → 生成降级答案：
  - 有相关文件名：`根据现有资料无法确认，请参考：{name}`
  - 无：`根据现有资料无法确认，知识库暂无相关依据。`
  - 返回 `blocked=True`、`reason`（引用不存在/几句缺支撑/数字无出处/未拒答）。
- 可选 `llm` 参数做交叉判断，但规则结果为准，LLM 失败不影响结论。

**拒答话术**（`hallucination.py:26-35`）：

```
知识库暂无相关依据 / 暂无相关依据 / 无法确认 / 无法回答 / 没有相关 / 未提供 / 资料中未 / 资料中没有
```

#### 10.3 真实实测

**场景一：编造数字被拦**

上下文：

```
Err-08 表示电流采样故障，应检查电流采样电阻与计量芯片。默认失压阈值 70%，持续 60 秒。
```

答案：

```
Err-08 的失压阈值是 90%，建议 30 秒内处理。[来源:故障码手册.md]
```

`guard_answer` 实际返回：

```json
{
  "answer": "根据现有资料无法确认，知识库暂无相关依据。",
  "blocked": true,
  "reason": "1 句缺乏上下文支撑；数字无出处：['90', '30']",
  "verified": {
    "faithful": false,
    "score": 0.483,
    "unsupported_sentences": ["Err-08 的失压阈值是 90%，建议 30 秒内处理。"],
    "citations_ok": true,
    "checks": {
      "citation": {"ok": true, "citations": ["故障码手册.md"], "bad": []},
      "sentence": {"supported": 0, "total": 1, "score": 0.0,
                   "details": [{"sentence": "...", "overlap": 0.4}]},
      "number": {"total": 3, "unsupported": ["90", "30"], "score": 0.333},
      "refusal": {"context_irrelevant": false, "violation": false,
                  "question_context_overlap": 0.5}
    }
  }
}
```

**场景二：合法答案通过**

答案：

```
Err-08 表示电流采样故障，应检查电流采样电阻与计量芯片。[来源:智能电表故障码与报警处理.md]
```

返回：

```json
{
  "answer": "Err-08 表示电流采样故障，应检查电流采样电阻与计量芯片。[来源:智能电表故障码与报警处理.md]",
  "blocked": false,
  "reason": "",
  "verified": {"faithful": true, "score": 1.0, "citations_ok": true,
               "unsupported_sentences": []}
}
```

#### 10.4 运行时链路

```
检索 → 上下文（母块） → 生成 → 四层校验
                              ├─ faithful=True  → 返回答案 + structured_sources
                              └─ faithful=False → 降级拒答（blocked=True）
                                                   或：带反馈重试（待接入）
```

**当前接入状态**：

- `verify_answer` / `guard_answer` 已通过 `/rag-guard/verify`、`/rag-guard/guard` 暴露（`routers/rag_guard.py:100-109`）。
- 主对话链路尚未把 `guard_answer` 做成“不可绕过的强制环节”；当前是“可编排能力”。
- 下一步：在生成后调用 `guard_answer`，`blocked=True` 时要么直接返回降级答案，要么把 `reason` 反馈给模型重答一次（限制重试次数，避免死循环）。

#### 10.5 为什么这么做：预防层 + 生成后硬校验

为什么这么做：提示词只是软约束，必须叠加检索侧提纯和生成后硬校验；预防层降低编造概率，硬校验负责兜底，两者缺一不可。

| 预防手段 | 实现 | 作用 |
| --- | --- | --- |
| **提示词硬约束** | `RAG_SYSTEM_PROMPT`（`config.py:231-237`）：只依据检索片段、不足就直说、末尾 `[来源:文件名]` | 软约束，降低编造概率 |
| **rerank 提纯** | deep 模式 40 → 15，文件覆盖保底（`retriever.py:333-352`） | 减少噪声上下文，降低“无依据发挥” |
| **域外阈值** | rerank 最高分 `< 0.3` 转联网（`config.py:151`） | 不相关的问题不硬答知识库 |
| **结构化引用** | `structured_sources` 返回 file/chunk_id/score/snippet/char 偏移（`retriever.py:231-264`） | 前端可展示来源，便于人工核对 |
| **温度 0.1** | `CHAT["temperature"]=0.1`（`config.py:33`） | 降低随机性 |
| **上下文裁剪** | `TOKEN_TRIM_CONTEXT` + `context_token_budget=6000`（`config.py:330-331`） | 控制上下文长度，减少噪声 |
| **子母索引** | 命中子块 → 展开母块（`retriever.py:28-49`） | 给模型更完整的上下文，减少断章取义 |

#### 10.6 只用另一种会怎样（缺陷）

**只靠提示词**：

- 提示词是软约束，模型仍可能“一本正经地编造”；没有硬校验就无法发现。
- 无法量化“编造率”，也无法做回归。

**只靠生成后校验**：

- 误杀：合法的 paraphrase 可能 bigram 重叠不足，被误判 unsupported。
- 成本：每次都逐句校验，增加延迟。
- 没有预防，坏答案已经生成，校验只是“事后拒答”。

**只靠引用校验**：

- 模型可以标一个真实存在的文件名，但内容仍然是编的；引用存在 ≠ 内容有支撑。
- 必须叠加句子支撑 + 数字校验 + 拒答判定。

**正确做法**：预防层（prompt/rerank/阈值/温度）+ 生成后四层硬校验 + 降级/重试，三层组合。

#### 10.7 代码位置

| 内容 | 位置 |
| --- | --- |
| 引用正则 | `meter_kb/rag_guard/hallucination.py:17` |
| 阈值 | `meter_kb/rag_guard/hallucination.py:37-40` |
| 拒答话术 | `meter_kb/rag_guard/hallucination.py:26-35` |
| `verify_answer` | `meter_kb/rag_guard/hallucination.py:108-196` |
| `guard_answer` | `meter_kb/rag_guard/hallucination.py:228-261` |
| 提示词 | `meter_kb/config.py:202-237` |
| 域外阈值 | `meter_kb/config.py:151` |
| 结构化来源 | `meter_kb/retriever.py:231-264` |
| HTTP 接口 | `meter-kb-platform/ai-service/routers/rag_guard.py:100-109` |

#### 10.8 面试一句话回答

> 我们分“预防 + 生成后硬校验”两层。预防层用提示词约束、rerank 40→15 提纯、域外阈值 0.3、温度 0.1；生成后用 `guard_answer` 做四层校验：引用是否存在、每句与上下文 bigram 重叠是否 ≥0.6、数字是否在上下文出现、上下文无关时是否拒答。不通过就返回降级拒答并标 blocked=True，附上原因。实测编造“90%/30秒”会被拦，合法答案 1.0 通过。当前这个校验已通过 /rag-guard/guard 暴露，下一步接进主链路做强制环节。

---

### 11. 参数速查表（带 `config.py` 行号）

| 参数 | 取值 | 位置 | 说明 |
| --- | --- | --- | --- |
| 对话温度 | `0.1` | `config.py:33` | 降低随机性，减少编造 |
| Embedding 模型 | `BAAI/bge-m3` | `config.py:46` | 稠密向量 |
| Embedding 维度 | `1024` | `config.py:49` | bge-m3 固定输出 |
| Embedding batch | `32` | `config.py:50` | 批量向量化 |
| Rerank 模型 | `BAAI/bge-reranker-v2-m3` | `config.py:62` | cross-encoder 精排 |
| Rerank 地址 | `https://api.siliconflow.cn/v1/rerank` | `config.py:63` | 硅基流动 |
| Rerank 超时 | `30s` | `config.py:64` | 超时降级粗排 |
| Milvus URI | `http://localhost:19530` | `config.py:71` | 可环境变量覆盖 |
| Milvus 集合 | `meter_docs` | `config.py:73` | 单集合 + version 过滤 |
| 已入库文件查询上限 | `16384` | `config.py:75` | 分页拉取上限 |
| 文档目录 | `data/docs` | `config.py:78` | 可环境变量覆盖 |
| 子块大小 | `1024` | `config.py:79` | `CHUNK_SIZE` |
| 子块 overlap | `100` | `config.py:80` | `CHUNK_OVERLAP` |
| 子母索引开关 | `true` | `config.py:84` | `PARENT_CHILD["enabled"]` |
| 母块大小 | `2048` | `config.py:85` | `PARENT_CHILD["chunk_size"]` |
| 支持格式 | 8 种 | `config.py:88-97` | md/txt/docx/pdf/xlsx/xls/pptx/csv |
| 版本开关 | `true` | `config.py:107` | `VERSION_ENABLED` |
| fast 模式 | top_k=5，不精排 | `config.py:125` | 低延迟 |
| deep 模式 | top_k=40，rerank_top_k=15 | `config.py:126` | 高精度 |
| 域外阈值 | `0.3` | `config.py:151` | rerank 最高分低于此转联网 |
| RAGAS 指标 | 5 项 | `config.py:280-286` | faithfulness 等 |
| RAGAS 门禁 | 见第 5 节 | `config.py:300-307` | 任一违规不通过 |
| 上下文 token 预算 | `6000` | `config.py:331` | 超限裁剪低分片段 |
| 语义缓存相似度 | `0.97` | `config.py:335` | 命中复用答案 |
| 意图 LLM 阈值 | `0.6` | `intent.py:25` | `<0.6` 才走 LLM |
| 术语人工确认阈值 | `0.8` | `terminology.py:112-117` | 低于此或候选需确认 |
| 幻觉句子重叠阈值 | `0.6` | `hallucination.py:37-40` | 低于此 unsupported |
| 幻觉问题-上下文阈值 | `0.2` | `hallucination.py:37-40` | 低于此视为无关 |
| 审核 reject 阈值 | `60` | `review.py:48` | 低于此 reject |
| 审核 warn 阈值 | `85` | `review.py:49` | 低于此 warn |
| 审核最短长度 | `100` | `review.py:50` | 低于此扣分 |
| 评测 Recall 通过线 | `0.5` | `evaluation.py:24` | 低于此判召回不足 |
| 评测幻觉失败线 | `0.4` | `evaluation.py:25` | 高于此判幻觉 |
| 评测引用通过线 | `0.5` | `evaluation.py:26` | 低于此判引用不准 |
| 评测句子支撑阈值 | `0.6` | `evaluation.py:27` | 字符匹配比例 |
| RRF | Milvus `RRFRanker`，k=60（默认） | `index.py:188` | 代码未显式传 k |

---

### 12. 已知局限与后续演进（诚实版）

#### 12.1 当前局限

| # | 局限 | 影响 | 位置 |
| --- | --- | --- | --- |
| 1 | 语料为 300 个 md、745,888 字（946 子块），仍属演示级 | 评测代表性仍有限；不能代表生产万级文档；检索 Recall 明显低于 7 篇时期（0.3333 / 0.5833） | `data/docs/` |
| 2 | 向量行数依赖 pymilvus/Milvus 可用 | 本次已实测 946 子块；环境不可用时 `vector_stats` 返回 `rows=None`，需说明原因 | `data_scale.py:83-148` |
| 3 | 母块不单独入库，`parent_text` 存在 child metadata | 单条向量 payload 变大；母块无法独立检索 | `index.py:44-92` |
| 4 | 默认入库未开启 `with_layout` | `table_count/image_count/table_digest` 默认不写入 | `index.py:133-147,310` |
| 5 | `.xls` 用 openpyxl 读，实际不支持旧二进制 | `.xls` 可能解析失败；建议转 `.xlsx` | `attachment.py:71-88` |
| 6 | `load_documents` 没有逐文件 try/except | 单文件损坏可能中断整批入库 | `index.py:133-147` |
| 7 | `review_corpus` 遍历所有文件，不按 `SUPPORTED_EXTS` 过滤 | 二进制文件可能被当文本审核，产生误判 | `review.py:187-211` |
| 8 | 意图阈值严格 `< 0.6`，边界 0.6 不触发 LLM | `RS485 连不上` 这类边界问题不会兜底 | `intent.py:161` |
| 9 | 意图规则覆盖不全 | `屏幕黑了`、`接线图怎么看`、`0.5S和1.0级区别` 掉到 0.0 | `intent.py:28-82` |
| 10 | 术语模块是规则 + 候选标记，未内置 LLM 抽候选 | 新术语发现能力有限；人工确认是接口驱动，不是完整 UI 工作流 | `terminology.py` |
| 11 | 幻觉校验是 bigram/数字规则 | 合法 paraphrase 可能误杀；派生数字可能误判 | `hallucination.py` |
| 12 | `guard_answer` 未强制接入主对话 | 目前是可编排能力，不是运行时硬门槛 | `routers/rag_guard.py:100-109` |
| 13 | 历史评测基线来自 7 篇语料时期的 BM25 降级后端 | 那组数字（Recall 1.0 / MRR 0.9688）不代表当前 300 篇真实链路；当前真实结果见 §5.4 | 《RAG深度解析与调优》第 2 篇 |
| 14 | 扫描版 PDF 无 OCR | 无文字层则正文/表格丢失 | `vision.py`、`doc.py` |
| 15 | 图片描述可能幻觉 | 多模态模型可能编造参数 | `vision.py:26-38` |
| 16 | `expectedDocs` 加载时不校验文件是否存在 | 数据集与语料可能漂移 | `dataset.py:90-103` |
| 17 | 单集合 + version 过滤，无租户级 collection | 多租户隔离靠 metadata，不够硬 | `config.py:73` |
| 18 | 无在线 A/B、无 query 分解/多跳 | 复杂跨文档问题能力有限 | — |

#### 12.2 后续演进路线

**P0（ correctness，优先）**

1. 把 `guard_answer` 接进主对话生成后链路，`blocked=True` 时降级或带 reason 重试一次（限制重试次数）。
2. 入库前强制 `review_document`：reject 阻断、warn 转人工、pass 放行。
3. `load_documents` 加逐文件 try/except + 失败清单，避免单文件拖垮整批。
4. 数据集加载时校验 `expectedDocs` 是否存在；CI 里加检查。
5. 意图阈值改 `<= 0.6`，补“接线/对比/黑屏”规则；top-2 分数接近时澄清反问。

**P1（质量）**

6. OCR + 版面分析（PaddleOCR / PyMuPDF / docling），解决扫描版 PDF。
7. 表格 JSON 化（保留 rowspan/colspan），表格独立成块入库。
8. 图片描述 + 原图双存；关键参数人工抽检；图表/公式单独处理。
9. 术语 LLM 抽候选 + 管理端确认 UI + 白名单版本化。
10. 把 `with_layout=True` 接进默认入库，`table_digest` 进检索 metadata。

**P2（规模与效果）**

11. 按租户/业务域分 collection 或 partition；version 分区。
12. 混合检索权重/学习排序（LambdaRank）替代固定 RRF；保留 RRF 作为兜底。
13. Query 分解、多跳检索、HypE / HyDE 等查询增强。
14. 在线 A/B + 线上 badcase 自动回灌评测集。
15. 评测自动化：每次提交跑黄金集 + 门禁，报告落 `data/eval/reports/`。

**P3（长期）**

16. Graph RAG / 实体关系检索（电表型号-规约-故障码关系图）。
17. 引用带字符偏移，前端可高亮原文（`structured_sources` 已有 `char_start/char_end` 雏形）。
18. 多模态检索（图片/表格直接 embedding），不只靠文字描述。

---

### 附录 A：复现命令

```bash
# 1. 数据规模（语料 + Milvus 行数）
python -c "from meter_kb.interview_kit.data_scale import scale_report; print(scale_report())"

# 2. 语料统计
python -c "from meter_kb.interview_kit.data_scale import corpus_stats; print(corpus_stats())"

# 3. 向量行数（需 pymilvus + Milvus）
python -c "from meter_kb.interview_kit.data_scale import vector_stats; print(vector_stats())"

# 4. 意图识别真实输出
python -c "
from meter_kb.rag_guard.intent import classify_intent
for q in ['Err-08 怎么处理','0.5S 级电表误差是多少','接线图怎么看','RS485 连不上怎么办','电流互感器二次侧为什么严禁开路']:
    print(q, classify_intent(q))
"

# 5. 术语识别 + 人工确认
python -c "
from meter_kb.rag_guard.terminology import extract_terms, needs_human_review
t = extract_terms('Err-08 电流采样故障，DL/T 645 与 0.5S 级 Imax 参数，ABCD 待确认')
print(t); print(needs_human_review(t))
"

# 6. 内容审核
python -c "
from meter_kb.rag_guard.review import review_corpus
r = review_corpus('data/docs')
print({k:r[k] for k in ('total','passed','warned','rejected')})
"

# 7. 防幻觉校验
python -c "
from meter_kb.rag_guard.hallucination import guard_answer
ctx = ['Err-08 表示电流采样故障，应检查电流采样电阻与计量芯片。默认失压阈值 70%，持续 60 秒。']
print(guard_answer('Err-08 的失压阈值是 90%，建议 30 秒内处理。[来源:故障码手册.md]', ctx, 'Err-08 怎么处理'))
"

# 8. 跑黄金集评测（CI 无 Key 时降级到离线 BM25 后端；本次真实链路为真实 Milvus + LongCat）
curl -X POST localhost:8001/eval/ragas/run \
  -H "X-Internal-Token: $TOKEN" -H "Content-Type: application/json" \
  -d '{"datasetId":"meter_golden_v1","mode":"deep","k":5,"ragas":false}'
```

---

### 附录 B：10 问覆盖索引

| 牛客面经问题 | 本文对应章节 |
| --- | --- |
| 1. 为什么用语义检索 + BM25 双路召回？只用一路会怎样？ | 第 1 节 |
| 2. 关键词/术语是 AI 识别出来的吗？需要人工确认吗？ | 第 2 节 |
| 3. 有没有遇到模型理解错用户意图？怎么解决？ | 第 3 节 |
| 4. 知识库数据规模多大？ | 第 4 节 |
| 5. 用了哪些评测指标？如何指导调优？ | 第 5 节 |
| 6. 评测集标准答案怎么构建？如何校验？ | 第 6 节 |
| 7. 支持哪些上传格式？解析流程？ | 第 7 节 |
| 8. 图片和表格怎么提取/解析/存储？ | 第 8 节 |
| 9. 有没有对知识库内容做审核/质量把控？ | 第 9 节 |
| 10. 怎么避免模型编造答案？有哪些校验？ | 第 10 节 |

---

### 附录 C：一句话总览（面试收尾用）

> 这条 RAG 链路的核心不是“堆模型”，而是**每一层都有明确的失效模式和兜底**：混合检索解决“语义 vs 精确 token”，子母索引解决“检索精度 vs 上下文完整”，rerank + 文件覆盖解决“排序和偏科”，意图/术语/审核解决“输入和数据质量”，四层幻觉校验解决“输出可信度”，评测集 + 门禁解决“改了之后是变好还是变坏”。当前还有几块没接成强制环节（guard 主链路、入库前审核、版面解析默认开启），这些是我接下来要补的。


---

## 第2篇 · 检索调优与评测（取值依据 + 对照实验）


> 版本：v1.2 ｜ 适用项目：电表垂直知识库 RAG 平台（项目A）/ 工业品 AI 销售平台（项目B）
> 本文记录检索链路每一项参数的**取值依据、对照实验、评测口径与回归机制**，可作为上线调优复盘与面试追问的技术底稿。
> 所有数字均为本机实测，评测报告与压测原始数据在仓库内可复现（`data/eval/reports/`、`benchmark/results/`）。
> **口径提醒**：下表与后文凡出现 24 条黄金集 Recall@5 = 1.0 / MRR 0.9688 等数字，均为 **7 篇语料时期的历史基线**；当前 300 篇 / 946 子块下的结果见文首「2026-12-26 真实重测口径」与 §7.4。

---

### 摘要

| 目标 | 最终选择 | 关键依据 |
| --- | --- | --- |
| 检索召回 | 子母索引（母 2048 / 子 1024 / overlap 100） | 历史基线（7 篇）：24 条黄金集 Recall@5 = **1.0**；当前（300 篇）：fast Recall@5 = **0.3333**、deep Recall@15 = **0.5833** |
| 排序融合 | bge-m3 稠密 + Milvus BM25 稀疏 + **RRF** | 无需调权重，域内外查询都稳 |
| 精排 | bge-reranker-v2-m3，40 → 15 | 历史基线引用准确率 1.0 / 幻觉率 0；当前引用准确率 **0.9053**、幻觉率 **0.0947** |
| 检索模式 | fast(top5) / deep(top40+rerank15) | 延迟与召回的显式权衡 |
| 域外路由 | rerank 相关分 < **0.3** 转联网 | 无关问题 rerank ≈ 0.00002，相关 ≈ 0.99 |
| 回归门禁 | 覆盖率 ≥ 60% + 评测 passRate ≥ 0.3 | CI 卡点，防劣化 |

---

### 1. 系统与业务背景

#### 1.1 系统定位

电表垂直知识库 RAG 平台，面向电力计量领域的文档问答：设备说明书、检定规程、通信规约、故障码手册、接线规范等。用户提问后，系统检索相关文档块，拼装上下文，由 LLM 生成带引用的回答。

#### 1.2 业务约束

- **准确率优先**：电力计量是强专业领域，答错比不答更危险，必须可引用、可溯源。
- **延迟敏感**：交互式问答，首屏 P95 目标 < 1s（不含 LLM 生成）。
- **成本可控**：embedding / rerank / LLM 均按 token 计费，检索阶段要尽量少调外部模型。
- **可回归**：参数调整后必须能证明"变好还是变坏"，不能凭感觉上线。

#### 1.3 调优目标（可量化）

| 维度 | 指标 | 目标 |
| --- | --- | --- |
| 召回 | Recall@5 / MRR | Recall@5 ≥ 0.9，MRR ≥ 0.8 |
| 精度 | Precision@5 | 尽量高（上下文里少噪声） |
| 生成 | 引用准确率 / 幻觉率 | 引用 ≥ 0.9，幻觉 ≤ 0.1 |
| 延迟 | 检索 P95 | < 500ms |
| 成本 | 单次检索 token | 尽量少调外部模型 |

---

### 2. 检索链路总览

```
用户提问
  │
  ├─ ① 路由判定（域内 / 域外）
  │      └─ 域外 → SearXNG 联网；域内 → 继续
  │
  ├─ ② 混合检索（Milvus）
  │      ├─ bge-m3 稠密向量（1024 维）
  │      ├─ Milvus 内置 BM25 稀疏向量（中文分词）
  │      └─ RRF 融合，粗召回 top_k
  │
  ├─ ③ Rerank 精排（deep 模式）
  │      └─ bge-reranker-v2-m3，40 → 15
  │
  ├─ ④ 文件覆盖保底
  │      └─ 每个相关文件至少 1 块，再补满 top_n
  │
  ├─ ⑤ 子母索引展开
  │      └─ 命中子块 → 展开所属母块（2048 字符）作为上下文
  │
  └─ ⑥ 上下文组装 + LLM 生成（带引用）
```

---

### 3. 分块策略（Chunking）

#### 3.1 参数取值

| 参数 | 取值 | 位置 |
| --- | --- | --- |
| 母块大小 | **2048 字符** | `config.py:85 PARENT_CHILD["chunk_size"]` |
| 子块大小 | **1024 字符** | `config.py:79 CHUNK_SIZE` |
| 子块 overlap | **100 字符** | `config.py:80 CHUNK_OVERLAP` |
| 切分器 | `SentenceSplitter`（按语义句边界） | `index.py:43 split_nodes_with_parents` |

#### 3.2 为什么是子母索引

**问题**：单一块大小无法同时满足"检索精度"和"上下文完整性"。
- 块太小（如 128）：检索命中准，但上下文碎片化，模型看不到完整段落。
- 块太大（如 2048）：上下文完整，但一个块里混了多个主题，检索容易命中"半相关"的块。

**方案**：**母块做上下文、子块做检索单元**。
- 子块 1024：检索粒度适中，命中后能定位到具体段落。
- 母块 2048：命中子块后，用其所属母块（更大上下文）喂给模型，保证语义完整。
- 子块 metadata 存 `parent_id / parent_text / parent_index`，检索时展开母块。

**为什么 1024 / 2048**：
- bge-m3 支持 8192 token，1024 字符约 500~700 token，远低于上限，留足余量。
- 电表文档多为"规程条款 + 表格 + 步骤"，1024 字符能覆盖一个完整条款；2048 能覆盖一个完整章节。
- 实测：子块 1024 在 7 篇语料的 24 条黄金集上 Recall@5 = 1.0（历史基线），说明粒度足够；当前 300 篇下 fast Recall@5 = 0.3333，粒度不是主要瓶颈，召回缺口更多来自语料规模与查询分布。

#### 3.3 为什么 overlap = 100

- 电表文档里"定义 + 示例"经常跨句，overlap 太小会截断语义。
- 100 字符约 50~70 token，能覆盖一个句子边界，又不会让相邻块高度重复（避免检索时同一内容占多个坑位）。
- 实测：overlap 100 下，7 篇语料的 24 条黄金集无"因截断导致漏召回"的用例（历史基线）。

#### 3.4 文件覆盖保底（`_ensure_file_coverage`）

**问题**：精排后直接取 top_n，可能出现"top_n 块全挤在 2~3 个文件里，漏掉其他相关文件"。

**方案**：两轮选取。
1. 第一轮：每个文件取精排最高分的 1 块（保证文件覆盖）。
2. 第二轮：还没到 top_n，按精排顺序从剩余块补满。

**为什么**：电表问题常跨多份文档（如"误差检定 + 故障码"），文件覆盖能保证每个相关文件都有代表块进入上下文，避免"偏科"。

---

### 4. 混合检索与 RRF

#### 4.1 为什么用混合检索

| 检索方式 | 擅长 | 短板 |
| --- | --- | --- |
| 稠密向量（bge-m3） | 语义相似、同义改写 | 精确术语（如 `Err-08`、`DL/T 645`）不敏感 |
| 稀疏 BM25 | 精确术语、编号、型号 | 不懂同义改写 |

电表领域大量"精确术语 + 语义提问"混合（如"Err-08 是什么故障"），单一检索都会漏。**混合检索取长补短**。

#### 4.2 为什么用 RRF 而不是加权分数

| 融合方式 | 优点 | 缺点 |
| --- | --- | --- |
| 加权分数（α·dense + (1-α)·bm25） | 可调 | α 难调，对不同查询分布不稳定；需要归一化分数 |
| **RRF（Reciprocal Rank Fusion）** | **无需调权重、对排序融合鲁棒、对域外查询不敏感** | 只用排名，不用分数绝对值 |

**选择 RRF**：电表问题的"精确术语"和"语义提问"比例不固定，加权 α 很难一个值适配所有查询；RRF 只看排名，天然鲁棒。

**RRF 参数**：Milvus 默认 `k=60`（`hybrid_ranker="RRFRanker"`），即 `score = Σ 1/(60 + rank_i)`。k=60 是 Milvus 官方推荐值，对 top_k 内的排名差异足够敏感，又不会让第 1 名过度主导。

#### 4.3 中文分词

Milvus 内置 BM25 使用中文 analyzer：`analyzer_params={"type": "chinese"}`。电表术语（"误差""检定""规约"）能被正确切分，避免整句匹配失败。

---

### 5. 检索模式与 Top-K

#### 5.1 两种模式

| 模式 | 粗召回 top_k | Rerank | 精排后 | 适用 |
| --- | --- | --- | --- | --- |
| **fast** | 5 | 否 | 5 | 简单事实型问题、低延迟场景 |
| **deep** | 40 | 是（bge-reranker-v2-m3） | 15 | 复杂问题、多文档交叉、高精度场景 |

#### 5.2 为什么 fast 取 5（实测依据）

**历史基线（7 篇语料时期，24 条黄金集，勿再作为当前结果引用）**——固定其他条件，只改 k：

| k | Recall@k | MRR | Precision@k | ROUGE-L |
| --- | --- | --- | --- | --- |
| **5** | **1.0000** | **0.9688** | **0.2000** | 0.3481 |
| 15 | 1.0000 | 0.9688 | 0.0667 | 0.3481 |
| 40 | 1.0000 | 0.9688 | 0.0250 | 0.3481 |

当时的结论（只对 7 篇语料成立）：Recall@5 已 1.0，继续增大 k 只降 Precision、升成本，故 fast 取 5。

**当前口径（300 篇知识库，24 条 v2 子集，真实 Milvus + 真实 LongCat）**：

| 模式 | k | Recall@k | MRR | nDCG@k | Precision@k | 延迟 |
| --- | --- | --- | --- | --- | --- | --- |
| fast | 5 | **0.3333** | **0.2396** | 0.2635 | 0.0667 | 45.8 ms |
| deep（含本地 rerank） | 15 | **0.5833** | **0.2259** | 0.3060 | 0.0389 | 2035.2 ms |

**结论（已更新）**：300 篇下 fast Recall@5 只有 **0.3333**，**召回不再饱和**；扩大到 deep k=15 召回升到 **0.5833**，代价是延迟与上下文噪声上升。所以仍保留「fast 取 5 抢延迟、deep 取 40 + 精排 15 抢召回」的双模式，但**不再用「召回已满」作为取 5 的理由**。

#### 5.3 为什么 deep 取 40 + 精排 15

- **40**：给 rerank 足够的候选池。向量检索的 top 40 里通常包含 5~10 个真正相关的块，rerank 才有"挑出来"的空间。取太少（如 10），rerank 无米下锅；取太多（如 100），rerank 延迟和成本上升。
- **15**：精排后保留 15 块。15 块约 1500~2000 token，在 LLM 上下文窗口内，又能覆盖多个相关文件。7 篇时期实测 15 块下引用准确率 1.0、幻觉率 0；当前 300 篇真实链路为引用准确率 **0.9053**、幻觉率 **0.0947**。
- **为什么不是 5**：deep 模式面向复杂问题，5 块可能只覆盖一个文件；15 块能覆盖 3~5 个文件，交叉回答更全。

#### 5.4 模式选择策略

- 默认走 **auto**：简单问题（短、事实型）走 fast；复杂问题（长、多实体、跨文档）走 deep。
- 用户可在前端手动切 fast / deep。
- 评测时两种模式都跑，分别出指标。

---

### 6. Rerank 精排

#### 6.1 为什么需要精排

向量检索的 top_k 是"向量空间近"，不等于"语义相关"。典型问题：
- 问"Err-08 怎么处理"，向量可能召回"Err-09 电压采样故障"（编号相近）。
- 问"DL/T 645 帧格式"，可能召回"DL/T 645 控制码"（同文档但不同节）。

**Rerank 用 cross-encoder 重新打分**：把"问题 + 候选块"一起喂给 reranker，输出 0~1 的相关分，比双塔向量更准。

#### 6.2 模型与参数

| 参数 | 取值 | 位置 |
| --- | --- | --- |
| 模型 | **BAAI/bge-reranker-v2-m3** | `config.py:62` |
| 接口 | 硅基流动 `/v1/rerank` | `config.py:63` |
| 超时 | 30s | `config.py:64` |
| 精排保留 | **15** | `config.py:126 rerank_top_k` |

**为什么 bge-reranker-v2-m3**：
- 与 bge-m3 同系列，中文语义理解强。
- 支持长文本（64K token），电表长条款不会被截断。
- 硅基流动有托管，无需自建 GPU。

#### 6.3 域外路由阈值 0.3

**问题**：用户问"1 加 1 等于几"，系统不该硬答电表知识库，而该联网。

**方案**：对检索结果取 rerank 最高分，`< 0.3` 判定为域外，转 Agent 联网（SearXNG）。

**实测依据**：

| 问题 | rerank 最高分 | 判定 |
| --- | --- | --- |
| 1 加 1 等于几 | 0.00002 | 域外 → 联网 |
| 韩锦超是谁 | 0.00002 | 域外 → 联网 |
| deepseek 更新到第几代 | 0.00005 | 域外 → 联网 |
| DL/T 645 帧格式 | 0.91 | 域内 → 知识库 |
| 电表误差怎么算 | 0.88 | 域内 → 知识库 |

**为什么 0.3**：无关问题分数在 0.00002~0.0001，相关在 0.85~0.99，中间有巨大断层。0.3 是一个安全的中间值，既不会把相关问题误判为域外，也不会把无关问题硬留在知识库。

---

### 7. 评测体系

#### 7.1 黄金集构建

**规模**：24 条（项目A 早期版本 v1；当前为 v2 的 1004 条 / 10 个归一化分组），覆盖 6 个领域：

| 领域 | 条数 | 示例 |
| --- | --- | --- |
| 误差检定 | 5 | 0.5S 级误差限、相对误差公式、检定流程 |
| 故障码 | 5 | Err-08 含义、失压报警条件、反窃电组合 |
| 通信规约 | 5 | DL/T 645 帧格式、控制码、数据标识 |
| 接线安装 | 3 | 单相端子、CT 开路、三相端子分布 |
| 选型参数 | 3 | 型号含义、启动电流、准确度等级 |
| 计量终端 | 3 | 系统三层、采集成功率、线损原因 |

> 当前 v2（`meter_golden_v2.v1.0.json`，1004 条）为 10 个归一化分组：计量检定 167、通信与采集 186、故障运维 186、标准与合规 162、质量与供应链 80、产品与硬件 63、选型参数 63、项目管理 55、数据与行业应用 21、培训与售后 21。

**每条结构**：
```json
{
  "id": "c01",
  "group": "误差检定",
  "question": "0.5S 级电表在 Imax、cosφ=1 条件下的基本误差限是多少？",
  "expectedAnswer": "±0.5%",
  "expectedDocs": ["电表误差分析与检定规程.md"],
  "tags": ["准确度等级", "误差限"],
  "difficulty": "easy"
}
```

**为什么这么构建**：
- **覆盖核心领域**：6 个领域是电表知识库的高频问题，覆盖即代表主场景。
- **有标准答案**：`expectedAnswer` 用于 BLEU/ROUGE 离线评分。
- **有期望文档**：`expectedDocs` 用于 Recall/MRR 检索评分（不需要 LLM）。
- **难度分级**：easy/normal/hard，便于分组分析。
- **可回归**：每次调参都跑同一套，指标可比。

#### 7.2 指标定义

| 指标 | 含义 | 用途 |
| --- | --- | --- |
| **Recall@k** | top_k 里命中期望文档的比例 | 检索召回 |
| **MRR** | 第一个命中文档的排名倒数的均值 | 排序质量 |
| **Precision@k** | top_k 里相关块的比例 | 上下文噪声 |
| **nDCG@k** | 考虑位置的排序质量 | 排序器对比 |
| **ROUGE-L** | 答案与标准答案的最长公共子序列 | 离线生成质量 |
| **BLEU-4** | n-gram 重合度 | 离线生成质量 |
| **引用准确率** | 答案里的引用是否来自检索块 | 可溯源 |
| **幻觉率** | 答案里无依据的陈述比例 | 安全性 |
| **RAGAS** | 忠实度/答案相关性/上下文精确率/召回率/正确性 | LLM-as-judge |

#### 7.3 评测流程（双后端）

```
黄金集（24 条 v2 子集 / 全量 1004 条）
  │
  ├─ 检索阶段（并发 6）
  │    └─ build_retriever(index, mode) → 命中块 → 计算 Recall/MRR/Precision/nDCG
  │
  ├─ 生成阶段
  │    └─ LLM 生成答案 → 计算 ROUGE/BLEU/引用/幻觉
  │
  └─ 评审阶段（可选，需 LLM）
       └─ RAGAS 5 项指标
```

**双后端设计**：
- **离线 BM25 后端**：外部 embedding/LLM 不可用时自动降级，用本地 BM25 + 抽取式回答，保证评测不中断、可复现。CI 回归默认走这个后端。本次 2026-12-26 真实链路（真实 Milvus + 真实 LongCat）**未触发**该降级，`degraded=false`；CI 无 Key 时仍可降级到此后端。
- **RAGAS 后端**：接入评审模型后启用，输出忠实度/相关性/精确率/召回率/正确性。本次已接真实 LongCat judge 跑通 24 条。

> 历史报告的检索指标来自离线 BM25 后端（7 篇语料、24 条黄金集）；当前报告为真实 Milvus + 真实 LongCat（`llm=true`、`extractive=false`），RAGAS 已接入真实 judge。

#### 7.4 评测结果

**当前真实结果（2026-12-26，300 篇知识库 / 946 子块 / 真实 Milvus + LongCat-2.5）**：

| 口径 | 指标 | 数值 |
| --- | --- | --- |
| 检索 fast k=5（24 条 v2 子集） | Recall@5 / MRR / nDCG@5 | **0.3333 / 0.2396 / 0.2635** |
| 检索 deep k=15（含本地 rerank） | Recall@15 / MRR / nDCG@15 | **0.5833 / 0.2259 / 0.3060** |
| RAG deep k=15 | 引用准确率 / 幻觉率 | **0.9053 / 0.0947** |
| RAG deep k=15 | ROUGE-L / BLEU-4 | **0.1492 / 0.0504** |
| RAGAS（24 条分层抽样，真实 judge） | 通过率 / faithfulness / answer_relevancy | **75%（18/24）/ 0.9025 / 0.8282** |
| RAGAS | context_precision / answer_correctness / 门禁 | **0.6097 / 0.6791 / 通过** |
| 后端评测中心（10 组 × 8 条） | 整体通过率 | **77.27%（68/88）** |

**历史基线（7 篇语料时期，24 条黄金集，离线 BM25 后端）——勿再作为当前结果引用，仅保留对照价值**：

**项目A（电表知识库，24 条，7 篇语料时期）**：

| 指标 | 数值（历史） |
| --- | --- |
| 评测通过率 | **100%（24/24）** |
| Recall@5 | **1.0000** |
| MRR | **0.9688** |
| Precision@5 | 0.2000 |
| nDCG@5 | 0.9763 |
| ROUGE-L | 0.3481 |
| BLEU-4 | 0.2278 |
| 引用准确率 | **1.0000** |
| 幻觉率 | **0.0000** |

> 项目B 为独立项目（20 条），评测口径与项目A 不同，以下数字不随本次重测变更，也不作为项目A 的对照。

**项目B（工业品销售，20 条，独立口径）**：

| 指标 | 数值 |
| --- | --- |
| Recall@5 | 0.9750 |
| Hit@5 | 1.0000 |
| MRR | 0.8917 |
| Precision@5 | 0.5200 |
| ROUGE-L | 0.3456 |
| BLEU-4 | 0.2148 |
| 通过率（ROUGE-L ≥ 0.3） | 0.4000 |

---

### 8. 调优过程（对照实验）

#### 8.1 Top-K 对照

见 §5.2。结论：**fast 取 5，deep 取 40+精排 15**。

#### 8.2 检索模式对照

| 模式 | 粗召回 | 精排 | 延迟（P95） | 适用 |
| --- | --- | --- | --- | --- |
| fast | 5 | 否 | ~150ms | 简单问题 |
| deep | 40 | 是 | ~300ms | 复杂问题 |

**结论**：fast 延迟低但上下文少；deep 延迟高但覆盖全。用 auto 模式按问题复杂度自动选。

> 上表 P95 为 7 篇语料时期的检索耗时。当前 300 篇 / 946 子块实测：fast k=5 平均 45.8 ms；deep k=15（含本地 rerank）平均 2035.2 ms，延迟主要来自 rerank 与更大候选池，不是向量库本身。

#### 8.3 文件覆盖对照

| 策略 | 覆盖文件数 | 问题 |
| --- | --- | --- |
| 直接取 top_n | 2~3 个 | 偏科，漏掉其他相关文件 |
| **文件覆盖保底** | **全部相关文件** | 每个文件至少 1 块 |

**结论**：启用文件覆盖，跨文档问题回答更全。

#### 8.4 域外路由对照

| 策略 | 结果 |
| --- | --- |
| 域外也先查知识库 | 无关问题被 README 占位文档截获，答非所问 |
| **rerank 分数 < 0.3 转联网** | 无关问题走 SearXNG，相关走知识库 |

**结论**：用 rerank 分数做闸门，域外问题联网、域内问题走知识库。

#### 8.5 版本机制（增量更新）

| 策略 | 问题 |
| --- | --- |
| 直接覆盖旧索引 | 更新中途失败 → 索引损坏；检索命中新旧混合 |
| **版本化 + 原子切换** | 新版本全量构建完成后切换；失败回滚；检索按活跃版本过滤 |

**结论**：上线版本机制，chunk 打 `version`，新版本构建完成后原子切换 `active_version`，旧版本保留可回滚。

---

### 9. 上线与回归

#### 9.1 CI 门禁

| 门禁 | 阈值 | 作用 |
| --- | --- | --- |
| 单元测试 | 全部通过 | 防逻辑回归 |
| 覆盖率 | ≥ 60% | 防测试缺失 |
| 评测 passRate | ≥ 0.3（离线） | 防检索劣化 |
| Recall@k | ≥ 0.5（离线） | 防召回劣化 |

#### 9.2 版本机制

- chunk 打 `version` 字段（Milvus VARCHAR）。
- 新版本全量构建 → `activate` 原子切换 → 旧版本 `retired` 保留。
- 检索按 `active_version` 过滤（Milvus MetadataFilter 优先，后过滤兜底）。
- 失败回滚到 `prev_active`。
- 版本管理页可查看/重建/激活/回滚/清理。

#### 9.3 压测数据

| 并发 | 请求数 | 成功率 | RPS | P50 | P95 | P99 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 20 | 100% | 7.24 | 129ms | 176ms | 224ms |
| 5 | 50 | 100% | 29.24 | 138ms | 309ms | 334ms |
| 10 | 100 | 100% | 61.36 | 142ms | 263ms | 277ms |
| **20** | **200** | **100%** | **112.07** | **154ms** | **246ms** | **300ms** |

**结论**：20 并发下 112 QPS、P95 246ms、P99 300ms、0 错误。瓶颈在下游 Milvus/embedding，不在应用层。

---

### 10. 成本与性能

#### 10.1 模型单价（每百万 token，人民币）

| 模型 | 输入 | 输出 |
| --- | --- | --- |
| Qwen2.5-72B | ¥0.60 | ¥1.20 |
| bge-m3 | ¥0.10 | ¥0 |
| bge-reranker-v2-m3 | ¥0.50 | ¥0 |

#### 10.2 单次检索成本估算

| 阶段 | token | 成本 |
| --- | --- | --- |
| embedding（1 次查询） | ~50 | ¥0.000005 |
| rerank（40 块） | ~4000 | ¥0.0002 |
| LLM 生成（上下文 2000 + 输出 500） | 2500 | ¥0.0018 |
| **合计** | — | **~¥0.002/次** |

#### 10.3 降本手段

- **fast 模式不调 rerank**：简单问题省一次 rerank 调用。
- **子母索引**：检索用子块（小），上下文用母块（按需展开），避免全量母块进上下文。
- **token 计量 + 成本核算**：每次调用记录 token 和成本，超预算告警。

---

### 11. 附录

#### 11.1 参数速查表

| 参数 | 取值 | 位置 |
| --- | --- | --- |
| 母块大小 | 2048 | `config.py:85` |
| 子块大小 | 1024 | `config.py:79` |
| 子块 overlap | 100 | `config.py:80` |
| fast top_k | 5 | `config.py:125` |
| deep top_k | 40 | `config.py:126` |
| deep rerank_top_k | 15 | `config.py:126` |
| rerank 模型 | bge-reranker-v2-m3 | `config.py:62` |
| 域外阈值 | 0.3 | `config.py:151` |
| RRF | Milvus RRFRanker（k=60） | `index.py:155` |
| 评测并发 | 6 | `config.py RAGAS.concurrency` |

#### 11.2 复现命令

```bash
# 跑评测（CI 无 Key 时降级到离线 BM25 后端；本次真实链路为真实 Milvus + LongCat）
curl -X POST localhost:8001/eval/ragas/run \
  -H "X-Internal-Token: $TOKEN" -H "Content-Type: application/json" \
  -d '{"datasetId":"meter_golden_v1","mode":"deep","k":5,"ragas":false}'

# 跑压测
python benchmark/bench_retrieval.py --concurrency 20 --requests 200

# 跑测试
pytest tests/ -v
```

#### 11.3 评测集样例

```json
{
  "id": "c06",
  "group": "故障码",
  "question": "Err-08 故障码代表什么含义？如何处理？",
  "expectedAnswer": "Err-08 表示电流采样故障，应检查电流采样电阻与计量芯片。",
  "expectedDocs": ["智能电表故障码与报警处理.md"],
  "tags": ["故障码", "Err-08"],
  "difficulty": "easy"
}
```

---

### 结语

本报告的每一项参数都有**代码位置、取值依据、对照实验或实测数据**支撑。调优不是"拍脑袋定参数"，而是"假设 → 实验 → 指标 → 决策"的闭环。后续接入评审模型后，RAGAS 五项指标会自动补全，评测口径从"检索 + 离线生成"升级为"检索 + 生成 + LLM 评审"的完整闭环。


---

## 第3篇 · 调优台账（Agent 侧 / 反例 / SOP / 参数总表）


> 适用项目：电表垂直知识库 RAG 平台（项目A）
> 定位：**调优过程台账**——逐条记录「假设 → 实验 → 指标 → 决策」的闭环，重点补充 Agent 侧（多 Agent 编排、死循环防护、防幻觉、权限、温度、意图、术语）的调优依据。
> 与 《RAG深度解析与调优》第 2 篇 的分工：那份报告按**参数维度**讲「为什么这么取」；本文按**实验次数**讲「调了什么、现象如何、留还是回滚」，并**新增 Agent 侧实测与对比**。两者数字口径一致，均可在仓库内复现。
> 数据可溯源：检索/生成指标来自 `data/eval/reports/*/*.json` 与 `data/harness/runs/*.json`；Agent 行为指标来自 `agent_golden_v1`（`data/harness/runs/*agent-scripted*.json`）；术语确认来自 `data/rag_guard/term_reviews.jsonl`；参数位置精确到 `config.py` 行号。

---

### 一、调优方法论

#### 1.1 闭环：假设 → 实验 → 指标 → 决策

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

#### 1.2 每次调优必须记录的 7 项

| # | 字段 | 说明 |
| --- | --- | --- |
| 1 | 调了什么 | 参数名 + 从 A 改到 B（含代码位置） |
| 2 | 为什么调 | 观察到的现象 / 业务约束（准确率优先、延迟敏感…） |
| 3 | 怎么调 | 单变量改动方式、评测命令 |
| 4 | 现象 | 肉眼可观察的行为（答非所问、空转、延迟翻倍…） |
| 5 | 指标变化 | 具体数字 + 来源文件 |
| 6 | 结论 | 保留 or 回滚 |
| 7 | 回归 | 作为新基线，供下一轮对照 |

#### 1.3 基线如何建立

- **黄金集**：`meter_golden_v2`（**1004 条**，10 个归一化分组：计量检定 / 通信与采集 / 故障运维 / 标准与合规 / 质量与供应链 / 产品与硬件 / 选型参数 / 项目管理 / 数据与行业应用 / 培训与售后），每条含 `question` / `expectedAnswer` / `expectedDocs`，用于检索与生成评分。见 `data/eval/datasets/meter_golden_v2.v1.0.json`；早期版本 `meter_golden_v1`（24 条）保留作历史对照。
- **Agent 行为集**：`agent_golden_v1`（16 条，覆盖 8 个分组，含 `expectedTools`），用于工具调用准确率 / 轨迹成功率。见 `data/eval/datasets/agent_golden_v1.v1.0.json`。
- **统一入口**：`python -X utf8 -m meter_kb.harness.cli`（`meter_kb/harness/cli.py`）。检索基线命令：

```bash
python -X utf8 -m meter_kb.harness.cli run \
  --dataset meter_golden_v1 --target rag \
  --metrics recallAtK,mrr,ndcgAtK,bleu,rougeL,citationAccuracy,hallucinationRate
```

- **当前基线（2026-12-26 真实重测，300 篇 / 946 子块 / 真实 Milvus + LongCat）**：

| 基线项 | 数值 | 来源 |
| --- | --- | --- |
| fast Recall@5 / MRR | 0.3333 / 0.2396 | `data/harness/runs/5e5f81e13029.json` |
| deep Recall@15 / MRR | 0.5833 / 0.2259 | `data/harness/runs/1e7b78edb636.json` |
| 引用准确率 / 幻觉率 | 0.9053 / 0.0947 | `data/harness/runs/7f1947593d57.json` |
| BLEU-4 / ROUGE-L | 0.0504 / 0.1492 | 同上 |
| RAGAS 通过率 | 75%（18/24），门禁通过 | runId `1292ca66542f4c8798523b8f4f38c284` |
| RAGAS 五项 | 0.9025 / 0.8282 / 0.6097 / 0.9495 / 0.6791 | 同上（faithfulness / answer_relevancy / context_precision / context_recall / answer_correctness） |
| 后端评测中心整体通过率 | 77.27%（68/88） | `eval_run` / `eval_result` |
| Agent 工具调用准确率 | 1.0（16 条） | `data/harness/runs/864fda7229ed.json` |
| Agent 轨迹成功率 | 1.0（16 条） | 同上 |

- **历史基线（7 篇语料时期，24 条黄金集，离线 BM25 后端）——勿再作为当前结果引用，仅保留对照价值**：

| 基线项 | 数值（历史） | 来源 |
| --- | --- | --- |
| Recall@5 | 1.0 | `data/harness/runs/2213accb9d05.json` |
| MRR | 0.9688 | 同上 |
| nDCG@5 | 0.9763 | `data/harness/runs/a4c828b88bf4.json` |
| Precision@5 | 0.2000 | `data/eval/reports/d0fe21380e3c49189845044c6f3893d5/*.json` |
| 引用准确率 | 1.0 | `data/harness/runs/fdc4c9c984d4.json` |
| 幻觉率 | 0.0 | 同上 |
| BLEU-4 / ROUGE-L | 0.2278 / 0.3481 | 同上 |

> 说明：7 篇时期 RAGAS 五项曾因评审模型未启用报告 `degraded=True`、`errorMsg="ragas 未启用"`（`data/eval/reports/0169b31e...json`）。该状态已过期：2026-12-26 已接真实 LongCat judge 跑通 24 条，通过率 75%、门禁通过（见上表与文首口径说明）。

---


### 二、检索侧调优记录（已并入第 2 篇）

> 本节原「检索侧调优记录 R1~R7」与第 2 篇《检索调优与评测报告》§8 调优过程重复，
> 为避免同一组数字出现两个口径，已并入第 2 篇，此处不再重复。
> 本台账保留 **Agent 侧调优记录**、**效果对比总表**、**反例与回滚**、**调优 SOP**、**参数总表**。

### 三、Agent 侧调优记录（本批新增，重点）

> 本节是本台账的核心增量。所有阈值均精确到代码位置；现象与恢复策略来自 `loop_guard.py` / `guardrails/policy.py` / `rag_guard/*` 的真实实现。

#### 3.1 MAX_ITERATIONS = 3 轮（返工上限）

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

#### 3.2 LoopGuard 阈值（死循环防护）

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

#### 3.3 防幻觉阈值（`meter_kb/rag_guard/hallucination.py`）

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
- **0.6 / 0.2 是折中**：0.6 保证「有实质支撑」又不苛求逐字；0.2 保证「明显无关」才触发拒答。**未单独量化误拦/漏拦率；7 篇语料时期的定性结论为「24 条黄金集引用准确率 1.0、幻觉率 0.0」（`fdc4c9c984d4.json`，历史基线）；当前 300 篇真实链路为引用准确率 0.9053、幻觉率 0.0947。**

#### 3.4 权限策略（`meter_kb/guardrails/policy.py`）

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

#### 3.5 温度 0.1（`meter_kb/config.py:33`）

| 项 | 内容 |
| --- | --- |
| 调了什么 | `CHAT["temperature"] = 0.1` |
| 为什么 | 电表领域要求**确定性**：同一问题多次问要一致，误差限、故障码、规约帧结构不能「这次一个说法、下次另一个」 |
| 现象 | 高温（≥0.7）时同一问题偶发不同表述、甚至不同结论；低温下输出稳定、引用稳定 |
| 决策 | **保留 0.1**（评审 Agent 用 `temperature=0.0`，`core.py:104`，进一步求稳） |

**为什么不是 0**：0.1 保留极小的采样空间，避免 0 温度下偶发的「复读/卡壳」；对事实型问答，0.1 已足够确定。

#### 3.6 意图识别置信度阈值 0.6（`meter_kb/rag_guard/intent.py:25`）

| 项 | 内容 |
| --- | --- |
| 调了什么 | `LLM_THRESHOLD = 0.6`：规则置信度 **<0.6** 才尝试 LLM 兜底分类（`intent.py:161`） |
| 为什么 | 规则优先（正则快、准、零成本），只在规则拿不准时才花 LLM 调用；0.6 是「规则基本可信」的下限 |
| 现象 | 阈值过高（如 0.9）：大量本可规则判定的问题都走 LLM，成本上升、延迟增加；阈值过低（如 0.3）：规则误判也直接采信，意图错配增多 |
| 决策 | **保留 0.6**（LLM 失败自动降级回规则结果，`intent.py:159-168`） |

#### 3.7 术语人工确认阈值 0.8（`meter_kb/rag_guard/terminology.py:113-117`）

| 项 | 内容 |
| --- | --- |
| 调了什么 | `needs_human_review`：术语 `confidence < 0.8` 或 `source=="llm_candidate"` 时进入人工确认清单 |
| 为什么 | 规则命中术语置信度 0.95（高置信，直接采信）；规则未命中的可疑片段（全大写缩写 / 带连字符编号）置信度仅 0.5，必须人工核对，防「把型号/缩写认错」 |
| 实测现象 | `data/rag_guard/term_reviews.jsonl`：`DTZ` 被判为 `llm_candidate`（0.5）→ 人工 `correct` 为 `DTZ1352`（型号），确认后 `confidence=1.0`、`status=corrected` |
| 决策 | **保留 0.8**（0.95 规则命中免确认，0.5 候选必确认） |

---

### 四、效果对比总表

> 数字均来自实测或已有报告，来源逐行标注；无实测的写「定性」。
> **注意：第 1~8、10 行的指标（Recall@5 = 1.0、MRR = 0.9688、引用 1.0、幻觉 0.0 等）为 7 篇语料时期的历史基线，勿再作为当前结果引用。** 当前 300 篇真实结果见 §5.4 / §7.4：fast Recall@5 = 0.3333、deep Recall@15 = 0.5833、引用准确率 0.9053、幻觉率 0.0947。

| # | 优化项 | 优化前 | 优化后 | 指标 | 来源 | 结论 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | top_k 选择 | k=40（Precision 0.025） | k=5（Precision 0.20） | Precision@5 | `d0fe…`/`d5ae…` 报告 | 保留 5 |
| 2 | 召回覆盖 | — | Recall@5 = 1.0 | Recall@5 | `2213accb9d05.json` | 达标 |
| 3 | 排序质量 | — | MRR = 0.9688 | MRR | 同上 | 达标 |
| 4 | 排序质量 | — | nDCG@5 = 0.9763 | nDCG@5 | `a4c828b88bf4.json` | 达标 |
| 5 | 引用可溯源 | — | 引用准确率 = 1.0 | citationAccuracy | `fdc4c9c984d4.json` | 达标 |
| 6 | 防幻觉 | — | 幻觉率 = 0.0 | hallucinationRate | 同上 | 达标 |
| 7 | fast 延迟 | — | ≈150ms | 检索 P95 | 《RAG深度解析与调优》第 2 篇 §8.2 | 达标 |
| 8 | deep 延迟 | — | ≈300ms | 检索 P95 | 同上 | 可接受 |
| 9 | 域外路由 | 域外也查库，答非所问 | rerank<0.3 转联网 | 无关 0.00002 / 相关 0.91 | 《RAG深度解析与调优》第 2 篇 §6.3 | 保留 0.3 |
| 10 | 子母索引 | 单一块二选一 | 子 1024 / 母 2048 | Recall@5 = 1.0 | 《RAG深度解析与调优》第 2 篇 §3.2 | 保留 |
| 11 | 版本机制 | 覆盖旧索引，易损坏 | 原子切换 + 可回滚 | 增量正确性（定性） | `data/version_state.json` | 保留 |
| 12 | Agent 工具调用 | — | 准确率 = 1.0（16 条） | toolCallAccuracy | `864fda7229ed.json` | 达标 |
| 13 | Agent 轨迹 | — | 成功率 = 1.0（16 条） | trajectorySuccess | 同上 | 达标 |
| 14 | 返工上限 | 无上限（空转） | 3 轮封顶 | 返工收敛轮数（定性，2 轮内收敛） | `core.py:289` | 保留 3 |
| 15 | 术语人工确认 | 缩写/型号易认错 | DTZ→DTZ1352 修正 | 确认样本 1 例 | `term_reviews.jsonl` | 保留 0.8 |
| 16 | RAGAS 五项 | — | 历史 degraded（当时未接评审模型） | 忠实度等 = null | `0169b31e…json` | 已由 2026-12-26 真实 RAGAS 替代（24 条通过率 75%、门禁通过） |

---

### 五、反例与回滚记录（诚实）

> 调优不只有成功。以下记录「调了但没效果 / 变差」的真实案例与回滚决策。

#### 反例 1：top_k 调大反而 Precision 暴跌（回滚，7 篇语料时期的历史基线）

- **动作**：把 fast 模式 `top_k` 从 5 调到 15、40，期望「多召回更稳」。
- **现象**：7 篇语料下 Recall 恒为 1.0（前 5 块已覆盖全部相关文档），但上下文里塞满不相关块，模型被噪声干扰。
- **指标**：Precision@5 从 **0.20 → 0.0667 → 0.025**（`d0fe…`/`cf9e…`/`d5ae…` 报告，历史基线）。
- **决策**：**回滚**到 k=5。结论：在 7 篇语料「召回已满」的前提下，增大 k 只降精度、升成本。
- **当前修正**：300 篇语料下召回不再饱和（fast Recall@5 = 0.3333、deep Recall@15 = 0.5833），该反例只在「召回已满」场景成立，不能再用来论证「任何规模下 k=5 都够」。

#### 反例 2：rerank 全量调用导致延迟翻倍（回滚到「仅 deep」）

- **动作**：曾让所有检索都过 rerank，期望「精排提升准确率」。
- **现象**：每次检索多一次 cross-encoder 调用，延迟从 ≈150ms 升到 ≈300ms（翻倍），简单事实型问题并不需要精排。
- **指标**：延迟 ≈150ms → ≈300ms（《RAG深度解析与调优》第 2 篇 §8.2）。
- **决策**：**回滚**为「fast 不调 rerank、仅 deep 调」。结论：精排按需启用，简单问题省一次调用。

#### 反例 3：循环阈值过松导致空转（设计反事实，定性）

- **动作（反事实）**：若 `max_same_tool` / `max_steps` 设得过大（或不设）。
- **现象**：Reviewer 持续不通过时，Supervisor 会反复 `revise`，每轮一次 LLM 调用，进入空转，token 持续消耗且无产出。
- **指标**：未单独量化，定性结论为「空转轮数随阈值线性增长，收益为 0」。
- **决策**：以 `max_same_tool=4`、`max_steps=12`、返工上限 3 三重兜底收紧。结论：循环阈值必须「够用即止」，过松=烧钱。

#### 反例 4：RAGAS 未接评审模型导致门禁失败（依赖缺失，非参数问题；该状态已过期）

- **动作**：开启 RAGAS 评测期望拿到忠实度/相关性五项。
- **现象**：当时报告 `degraded=True`、`errorMsg="ragas 未启用"`，五项指标 `actual=null`，门禁 `score=0.1667` 失败（`0169b31e…json`）。
- **决策**：**不视为调优失败**，而是「依赖未就绪」。当时以检索 + 离线生成指标（Recall/MRR/Precision/引用/幻觉）作为回归口径；结论：指标口径要诚实标注「未量化」，不编造。
- **后续（2026-12-26）**：已接真实 LongCat judge 跑通 24 条分层抽样，通过率 75%、faithfulness=0.9025、answer_relevancy=0.8282、context_precision=0.6097、answer_correctness=0.6791，门禁通过（score=1.0）。该反例仅保留为「依赖未就绪时如何标注」的记录。

---

### 六、调优 SOP（可复用）

#### 6.1 步骤清单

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

#### 6.2 可直接复制的命令

```bash
# ① 检索 / RAG 评测（24 条 v2 子集快速回归；全量 1004 条见 §7.1；CI 无 Key 时降级到离线 BM25 后端）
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

### 七、参数总表（当前生效值 + 位置 + 含义 + 建议调整区间）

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

### 结语

本台账的每一项都遵循「**假设 → 实验 → 指标 → 决策**」的闭环，并做到**数字可溯源**（精确到 `data/` 下的报告文件与 `config.py` 行号）。核心经验：

1. **召回够用就别贪多**：top_k 从 5 加到 40，Recall 不变、Precision 掉 8 倍——多塞块是纯负担。
2. **按需启用重组件**：rerank 只在 deep 用，简单问题省一次调用、延迟不翻倍。
3. **阈值取「断层中点」**：域外 0.3、句子 0.6、拒答 0.2，都落在两类样本的分界线附近，既不误伤也不漏放。
4. **循环防护「够用即止」**：返工 3 轮、步数 12、同工具 4 次三重兜底，过松=空转烧钱。
5. **诚实标注口径与未量化项**：7 篇时期 RAGAS 未接评审模型就写 `degraded`、不编造「提升 X%」；当前 300 篇真实重测同样不粉饰——fast Recall@5 只有 0.3333、deep Recall@15 只有 0.5833，照实写并说明语料从 7 篇扩到 300 篇。

调优不是拍脑袋定参数，而是可复现、可回归、可回滚的工程过程。
