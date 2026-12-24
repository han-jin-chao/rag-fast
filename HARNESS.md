# 评测 Harness · 可复现的 RAG / Agent 评测框架

> 项目A「智衡 KnowledgeCore」的评测基础设施：用**声明式实验**替代一次性脚本，把「数据集 → 目标 → 指标 → 结果 → 报告 / 门禁」收敛成一条可复现、可对比、可回归的流水线。
> 代码位置：`meter_kb/harness/`；配置示例：`harness.example.yaml`；前端页面：`/harness`；结果落盘：`data/harness/runs/`。

---

## 一、什么是评测 Harness，为什么需要

**评测 Harness** 是一个把「评测这件事」本身工程化的框架：它规定统一的样本结构（Sample）、统一的被测目标接口（Target）、可插拔的指标（Metric）、可复现的实验（Experiment）与可执行的回归门禁（Gate）。换数据集、换指标、换目标，都只是换配置或注册一个插件，而不是复制粘贴一份脚本。

### 写死脚本的痛点

在没有 Harness 之前，评测往往是一堆 `eval_xxx.py`：

| 痛点 | 写死脚本 | 评测 Harness |
| --- | --- | --- |
| 换数据集 | 改路径、改字段解析、改循环 | `dataset: meter_golden_v1` 一行切换 |
| 换指标 | 每个脚本各算一遍，口径漂移 | 指标注册中心统一实现、统一命名 |
| 换被测目标 | 检索 / RAG / Agent 各写一套调度 | Target 适配层，指标与目标解耦 |
| 结果留存 | 打印到终端或散落 JSON | 统一落盘 `data/harness/runs/{run_id}.json`，可列表、可加载 |
| 对比实验 | 手工拉两份数字对表 | `compare` 输出逐指标 delta 与胜/负 |
| 回归门禁 | 靠人眼看指标有没有掉 | `gate` 按 `min / max_drop` 规则自动判 PASS / FAIL |
| 并发与耗时 | 串行、无超时、无失败隔离 | runner 并发执行，单样本异常不拖垮整轮实验 |
| 外部依赖 | LLM Key 一失效整个评测跑不起来 | 目标不可用时自动降级本地 BM25 + 抽取式回答 |
| 复现性 | 环境变量、随机性、时间戳混在一起 | run 记录配置快照、数据集版本、目标与指标列表 |

一句话：**脚本解决「跑一次」，Harness 解决「每次都能跑、跑完能比、比完能卡」**。

---

## 二、整体架构

```
                 ┌──────────────────────────────┐
                 │        Datasets 数据集        │
                 │  meter_golden_v1 (24 条)      │
                 │  agent_golden_v1 (12~16 条)   │
                 └───────────────┬──────────────┘
                                 │ HarnessSample[]（question / expectedDocs / expectedAnswer / expectedTools ...）
                                 ▼
                 ┌──────────────────────────────┐
                 │         Targets 目标          │
                 │  retrieval / rag              │
                 │  agent / agent-scripted       │
                 │  ── 外部 API 不可用 → 降级 BM25 │
                 └───────────────┬──────────────┘
                                 │ TargetOutput[]（retrieved / answer / contexts / trajectory / latency）
                                 ▼
                 ┌──────────────────────────────┐
                 │         Metrics 指标          │
                 │  recallAtK / mrr / precisionAtK│
                 │  ndcgAtK / hitAtK / bleu      │
                 │  rougeL / citationAccuracy    │
                 │  hallucinationRate / tool*    │
                 └───────────────┬──────────────┘
                                 │ 逐样本分 → 聚合均值
                                 ▼
                 ┌──────────────────────────────┐
                 │   Runner 实验执行 → 结果落盘    │
                 │   data/harness/runs/{id}.json │
                 └───────┬───────────────┬──────┘
                         ▼               ▼
             ┌───────────────────┐  ┌──────────────────────┐
             │  Report 报告       │  │  Gate 回归门禁        │
             │  markdown / json   │  │  rules: min / max_drop│
             │  compare 两次实验  │  │  → PASS / FAIL → CI   │
             └───────────────────┘  └──────────────────────┘
```

### 模块职责

| 模块 | 职责 |
| --- | --- |
| `types.py` | 数据结构：`HarnessSample` / `TargetOutput` / `SampleResult` / `ExperimentResult` |
| `registry.py` | 插件注册中心：metric / target / dataset 三类注册与查找 |
| `metrics.py` | 检索与生成指标实现（Recall@K / MRR / nDCG@K / BLEU / ROUGE-L / 引用 / 幻觉） |
| `targets.py` | `retrieval` / `rag` 目标适配，外部 API 不可用时降级本地 BM25 |
| `datasets.py` | 数据集加载（`meter_golden_v1` 等） |
| `runner.py` | 并发执行 `run_experiment` / `save_result` / `list_results` / `load_result` |
| `report.py` | 报告渲染：markdown / json / compare |
| `gate.py` | 回归门禁 `evaluate_regression` |
| `cli.py` | 命令行入口 |
| `agent_metrics.py` | Agent 专项指标：`toolCallAccuracy` / `toolSuccessRate` / `trajectorySuccess` 等 |
| `agent_target.py` | Agent 目标：`agent`（真实执行）/ `agent-scripted`（脚本化轨迹） |

---

## 三、核心概念

| 概念 | 定义 | 关键字段 |
| --- | --- | --- |
| **Sample（样本）** | 一条评测用例，描述「问什么、期望什么」 | `id`、`question`、`expectedDocs`、`expectedAnswer`、`group`、`expectedTools`（Agent） |
| **Target（目标）** | 被测系统的一次调用适配器：吃一个 `Sample`，吐一个 `TargetOutput` | `name`、`invoke(sample) -> TargetOutput` |
| **Metric（指标）** | 对单样本 `(sample, output)` 打分的纯函数，可被 runner 聚合成均值 | `name`、`compute(sample, output) -> float` |
| **Experiment（实验）** | 一次完整评测：数据集 × 目标 × 指标集合 × 并发参数，产出一个 `ExperimentResult` 并落盘 | `dataset`、`target`、`metrics`、`concurrency`、`limit` |
| **Gate（门禁）** | 对一次实验（相对基线）按规则判定是否放行，用于 CI 阻断回归 | `run_id`、`baseline_id`、`rules[]` |

数据流：`Sample --Target--> TargetOutput --Metric--> SampleResult(score) --Runner 聚合--> ExperimentResult --Report/Gate--> 报告 / 门禁`。

---

## 四、内置指标

### 4.1 检索与生成指标（`metrics.py`）

| 指标 | 名称 | 含义 / 口径 |
| --- | --- | --- |
| `recallAtK` | Recall@K | 命中的相关文档数 / 相关文档总数，**文件级去重**（同文件多块取最高分，与线上检索排序一致）；k 默认 5 |
| `precisionAtK` | Precision@K | top-K 中相关文档数 / K |
| `hitAtK` | Hit@K | top-K 是否至少命中一篇相关文档（0/1），跨样本取均值 |
| `mrr` | MRR | 首个相关文档排名倒数的均值：`mean(1 / rank_first_relevant)`，未命中记 0 |
| `ndcgAtK` | nDCG@K | `DCG@K / IDCG@K`，相关性二值，按排名位置折损 `1 / log2(rank + 1)` |
| `bleu` | BLEU | 字符级 4-gram 裁剪精度几何平均 × 短句惩罚（BP），与 `meter_kb/evaluation.py` 同口径，无额外语料依赖 |
| `rougeL` | ROUGE-L | 字符级最长公共子序列的 F1：`2PR / (P + R)` |
| `citationAccuracy` | 引用准确率 | 被检索上下文支撑的句子数 / 回答总句数；单句字符级最长匹配块支持度 ≥ 0.6 判为「有支撑」 |
| `hallucinationRate` | 幻觉率 | 未被上下文支撑的句子占比，越低越好（`1 - 逐句支持率`） |

### 4.2 Agent 专项指标（`agent_metrics.py`）

| 指标 | 名称 | 含义 / 口径 |
| --- | --- | --- |
| `toolCallAccuracy` | 工具调用准确率 | 实际工具调用（名称 + 顺序）与期望序列的匹配度，跨样本取均值 |
| `toolSuccessRate` | 工具成功率 | 成功返回的工具调用次数 / 总工具调用次数 |
| `trajectorySuccess` | 轨迹成功率 | 整条轨迹是否同时满足「工具序列正确 + 终态答案达标」（0/1），取均值 |

> 指标全部是纯 Python 实现的确定性函数，不依赖在线服务；同一份输入必然得到同一分数。

---

## 五、内置目标（`targets.py` / `agent_target.py`）

| 目标名 | 输入 | 输出（TargetOutput） | 降级策略 |
| --- | --- | --- | --- |
| `retrieval` | `sample.question` | 检索结果列表：文档名 + 分数 + 片段 | 外部检索 API 不可用 → 本地 BM25（`meter_kb` 离线索引） |
| `rag` | `sample.question` | `answer`、`contexts`、`citations`、检索结果、`latency_ms` | LLM/API 不可用 → 本地 BM25 检索 + 抽取式回答 |
| `agent` | `sample.question` / 任务描述 | `answer`、`trajectory`（工具调用序列、每步参数与结果、耗时）、`success` | 真实 Agent 不可用 → 由 `agent-scripted` 承担离线口径验证 |
| `agent-scripted` | `sample.question` + 脚本化步骤 | 预置的确定性轨迹与答案，用于**无外部依赖**地验证 Agent 指标口径与门禁 | 无（本身即离线目标） |

> 降级是为了让评测**永远跑得起来**：CI 与本地无 Key 环境也能产出稳定指标；接入可用 LLM Key 后自动切回稠密检索 + LLM 生成，指标口径不变。

---

## 六、内置数据集（`datasets.py`）

| 数据集 | 条数 | 来源 / 结构 | 适用目标 |
| --- | --- | --- | --- |
| `meter_golden_v1` | 24 条（6 领域：误差检定 / 故障码 / DL/T645 规约 / 接线安装 / 选型参数 / 计量终端） | `data/eval/datasets/meter_golden_v1.v1.0.json`；字段：`id / group / question / expectedAnswer / expectedDocs / tags / difficulty` | `retrieval`、`rag` |
| `agent_golden_v1` | 12~16 条 | 任务型样本，额外含期望工具序列与期望终态（`expectedTools` / `expectedTrajectory`） | `agent`、`agent-scripted` |

---

## 七、CLI 用法（`meter_kb/harness/cli.py`）

统一入口：`python -X utf8 -m meter_kb.harness.cli <子命令>`（Windows 下为 `.venv\Scripts\python`）。

```bash
# 1) run：按配置/参数跑一次实验，结果写入 data/harness/runs/
python -X utf8 -m meter_kb.harness.cli run --dataset meter_golden_v1 --target rag \
  --metrics recallAtK,mrr,ndcgAtK,bleu,rougeL,citationAccuracy,hallucinationRate

# 2) list：列出历史实验
python -X utf8 -m meter_kb.harness.cli list

# 3) metrics：列出已注册指标
python -X utf8 -m meter_kb.harness.cli metrics

# 4) targets：列出已注册目标
python -X utf8 -m meter_kb.harness.cli targets

# 5) datasets：列出已注册数据集
python -X utf8 -m meter_kb.harness.cli datasets

# 6) compare：对比两次实验
python -X utf8 -m meter_kb.harness.cli compare --ids run-20261224-001,run-20261224-002

# 7) gate：回归门禁（当前实验 vs 基线）
python -X utf8 -m meter_kb.harness.cli gate --run-id run-20261224-002 \
  --baseline-id run-20261224-001 --rules "recallAtK:min=0.95,mrr:max_drop=0.03"
```

> 子命令名、参数名以 `cli.py --help` 为准；上例展示标准用法。

---

## 八、声明式配置 `harness.example.yaml`

把「跑哪些实验」写成 YAML，一条命令全跑完：

```yaml
# harness.example.yaml —— 声明式实验配置（示例）
defaults:
  concurrency: 4          # 并发执行样本数
  top_k: 5                # 检索指标取 top-K
  timeout_s: 60           # 单样本超时（秒）

experiments:
  - name: retrieval_baseline
    dataset: meter_golden_v1
    target: retrieval
    metrics: [recallAtK, mrr, precisionAtK, hitAtK, ndcgAtK]
    top_k: 5

  - name: rag_full
    dataset: meter_golden_v1
    target: rag
    metrics: [recallAtK, mrr, ndcgAtK, bleu, rougeL, citationAccuracy, hallucinationRate]
    concurrency: 4

  - name: agent_scripted_smoke
    dataset: agent_golden_v1
    target: agent-scripted
    metrics: [toolCallAccuracy, toolSuccessRate, trajectorySuccess]
    limit: 12             # 只跑前 N 条，用于冒烟

gate:
  baseline: retrieval_baseline
  rules:
    - metric: recallAtK
      min: 0.95
    - metric: mrr
      max_drop: 0.03      # 相对基线最多下降 0.03
```

### 字段说明

| 字段 | 说明 |
| --- | --- |
| `defaults.concurrency` | 样本级并发数（runner 线程池） |
| `defaults.top_k` | 检索类指标统一 top-K，可被单个实验覆盖 |
| `defaults.timeout_s` | 单样本超时，超时记失败样本而非中断实验 |
| `experiments[].name` | 实验名，写入结果元数据便于对比 |
| `experiments[].dataset` | 已注册数据集名 |
| `experiments[].target` | 已注册目标名 |
| `experiments[].metrics` | 指标名列表，均需已注册 |
| `experiments[].limit` | 可选，只取前 N 条样本（冒烟 / 快速回归） |
| `gate.baseline` | 基线实验名（对应同配置内的实验，或已有 run id） |
| `gate.rules[].metric` | 受检指标名 |
| `gate.rules[].min` | 绝对下限：指标值低于该值即 FAIL |
| `gate.rules[].max_drop` | 相对基线的最大允许下降幅度：`baseline - current > max_drop` 即 FAIL |

---

## 九、如何扩展

### 9.1 新增自定义指标

在任意模块实现一个 `Metric` 并注册到 `registry`，无需改动 runner：

```python
from meter_kb.harness.registry import register_metric
from meter_kb.harness.types import HarnessSample, TargetOutput

@register_metric(
    "answerKeywordCoverage",
    description="期望答案中的字符被生成答案覆盖的比例",
)
def answer_keyword_coverage(sample: HarnessSample, output: TargetOutput) -> float:
    """期望答案覆盖率：生成答案覆盖的期望答案字符数 / 期望答案字符总数。"""
    expected = set(sample.expectedAnswer or "")
    if not expected:
        return 0.0
    covered = expected & set(output.answer or "")
    return round(len(covered) / len(expected), 4)
```

之后即可在 CLI（`--metrics answerKeywordCoverage`）、YAML 与 API 中直接引用。

### 9.2 新增目标

实现 `invoke(sample) -> TargetOutput` 并注册：

```python
from meter_kb.harness.registry import register_target
from meter_kb.harness.types import HarnessSample, TargetOutput

@register_target("rag_v2", description="新版 RAG 链路（带 rerank）")
class RagV2Target:
    def __init__(self, top_k: int = 5):
        self.top_k = top_k

    def invoke(self, sample: HarnessSample) -> TargetOutput:
        # 调用线上 /v2 问答接口，返回统一结构
        data = call_my_v2_endpoint(sample.question, top_k=self.top_k)
        return TargetOutput(
            answer=data["answer"],
            contexts=data["contexts"],
            retrieved=data["retrieved"],   # [{doc, score}, ...]
            latency_ms=data["latency_ms"],
        )
```

### 9.3 新增数据集

两种方式任选其一：

**方式 A：注册加载函数**

```python
from meter_kb.harness.registry import register_dataset
from meter_kb.harness.types import HarnessSample

@register_dataset("meter_golden_v2", description="电表黄金集 v2（40 条）")
def load_meter_golden_v2() -> list[HarnessSample]:
    raw = load_json("data/eval/datasets/meter_golden_v2.json")
    return [
        HarnessSample(
            id=c["id"],
            question=c["question"],
            expectedAnswer=c.get("expectedAnswer"),
            expectedDocs=c.get("expectedDocs", []),
            group=c.get("group"),
            meta={"tags": c.get("tags", []), "difficulty": c.get("difficulty")},
        )
        for c in raw["cases"]
    ]
```

**方式 B：在 `datasets.py` 的目录注册表中追加** 一条 `name -> 路径 + 字段映射`，沿用现有 `meter_golden_v1` 的解析逻辑即可（新增数据集只需满足 `id / question / expectedAnswer / expectedDocs` 最小字段集）。

---

## 十、API 与前端

### 10.1 API 端点（AI 服务 `http://localhost:8001`）

| 方法 | 路径 | 说明 | 鉴权 |
| --- | --- | --- | --- |
| GET | `/harness/metrics` | 已注册指标列表（名称、说明） | 读 |
| GET | `/harness/targets` | 已注册目标列表 | 读 |
| GET | `/harness/datasets` | 已注册数据集列表（名称、条数） | 读 |
| POST | `/harness/run` | 发起一次实验（body：`dataset / target / metrics / limit / concurrency`），返回 `run_id` 与结果摘要 | 需 `X-Internal-Token` |
| GET | `/harness/runs` | 历史实验列表（按时间倒序） | 读 |
| GET | `/harness/runs/{id}` | 单次实验详情（聚合指标 + 逐样本结果 + 配置快照） | 读 |
| GET | `/harness/compare?ids=a,b` | 对比两次实验，返回逐指标 delta | 读 |
| GET | `/harness/gate?run_id=&baseline_id=` | 执行回归门禁判定，返回 PASS/FAIL 与明细 | 读 |

> 写接口（`POST /harness/run`）需在请求头携带 `X-Internal-Token`（与 AI 服务内部鉴权一致，环境变量 `AI_INTERNAL_TOKEN`）。

### 10.2 前端页面 `/harness`「评测 Harness」

- **运行实验**：选择数据集 / 目标 / 指标，一键发起（调用 `POST /harness/run`）。
- **指标表**：聚合指标 + 耗时、样本数、通过率。
- **分组柱状图**：按指标分组的对比柱状图（ECharts）。
- **逐样本表**：每条样本的 question、指标得分、检索/回答摘要，可展开看详情。
- **历史实验**：`/harness/runs` 列表，点击查看单次详情。
- **对比**：勾选两次实验 → `/harness/compare`，高亮提升/回退指标。

---

## 十一、回归门禁（Gate）

`gate.evaluate_regression(current, baseline, rules)` 接收当前实验、基线实验与规则列表，返回 `{passed, checks[], failures[]}`。

### 规则语法

每条规则是一个 `{metric, ...}` 对象，支持两类约束（可同时使用）：

| 关键字 | 语义 | 判定 |
| --- | --- | --- |
| `min` | 绝对下限 | `current[metric] < min` → FAIL |
| `max_drop` | 相对基线最大允许下降 | `baseline[metric] - current[metric] > max_drop` → FAIL |

CLI 简写：`--rules "recallAtK:min=0.95,mrr:max_drop=0.03"`；YAML 写法见第八节 `gate.rules`。

### CI 集成

- CI（`.github/workflows/`）中包含 **harness 冒烟步骤**：跑 `agent-scripted`（离线、确定性）或 `retrieval` 降级链路，验证插件注册、runner、报告与门禁链路可用。
- 发布前回归：以历史稳定 run 为 `baseline`，跑 `gate`，返回非 0 退出码即阻断合并/发布。
- 门禁只依赖落盘的 `ExperimentResult`，可离线重放判定，便于审计。

---

## 十二、一次真实运行示例

> 以下为一次 `meter_golden_v1`（24 条、降级链路）运行的**示例输出**：检索指标为项目实测值，`bleu` 与输出排版为示例，**具体字段以 `report.py` 实际渲染为准**。

```
$ python -X utf8 -m meter_kb.harness.cli run \
    --dataset meter_golden_v1 --target rag \
    --metrics recallAtK,mrr,ndcgAtK,bleu,rougeL,citationAccuracy,hallucinationRate

Experiment  run-20261224-002
Dataset     meter_golden_v1 (24 samples)
Target      rag  [degraded: local BM25 + extractive answer]
Metrics     recallAtK, mrr, ndcgAtK, bleu, rougeL, citationAccuracy, hallucinationRate
Concurrency 4   Elapsed 3.21s

┌────────────────────┬────────┬─────────┐
│ metric             │  score │ samples │
├────────────────────┼────────┼─────────┤
│ recallAtK          │ 1.0000 │      24 │
│ mrr                │ 0.9688 │      24 │
│ ndcgAtK            │ 0.9763 │      24 │
│ bleu               │ 0.3120 │      24 │
│ rougeL             │ 0.3480 │      24 │
│ citationAccuracy   │ 1.0000 │      24 │
│ hallucinationRate  │ 0.0000 │      24 │
└────────────────────┴────────┴─────────┘
Result saved → data/harness/runs/run-20261224-002.json
```

对照参考数据（实测，非示例）：

- **项目A** 24 条黄金集：Recall@5 = **1.0**、MRR = **0.9688**、nDCG@5 = **0.9763**。
- **项目B** 20 条黄金集：Recall@5 = **0.975**、MRR = **0.8917**。
- **压测**：20 并发 **112 QPS**，P95 **246ms**。

---

## 十三、面试可讲点

### 1. Harness 与 RAGAS / 普通评测脚本的区别

- **RAGAS** 是「指标库 + LLM-as-judge」：擅长忠实度、答案相关性等语义指标，但强依赖外部 LLM，成本高、结果有波动；它是 Harness 里的**一类指标来源**，而不是评测框架本身。
- **普通评测脚本**是「一次性的」：换数据集改路径、换指标复制函数、对比靠手工，无法沉淀为回归能力。
- **Harness** 关注的是**评测工程化**：统一的 Sample/Target/Metric 抽象 + 注册中心 + 并发 runner + 结果落盘 + 对比 + 门禁。RAGAS 可以作为一个 Metric 插件接进来，检索指标、引用/幻觉、Agent 轨迹指标同样在同一个框架里统一口径。

### 2. 插件化设计（Registry）

- metric / target / dataset 三类插件统一通过 `registry` 注册，runner 只依赖接口不依赖实现。
- 新增一个指标或目标不需要改 runner、report、gate —— 对应开闭原则；CLI、YAML、API、前端自动可见。
- 指标与目标解耦：同一套检索指标可以同时评 `retrieval` 与 `rag` 的检索阶段，避免「目标换了、指标口径漂了」。

### 3. 离线降级

- 目标层内置降级：外部 API / LLM 不可用时自动切到本地 BM25 + 抽取式回答；Agent 提供 `agent-scripted` 离线目标验证指标口径。
- 价值：CI 无 Key 也能跑、本地开发随时可评、降级前后指标口径不变，评测结果不会因为额度耗尽而「断档」。
- 降级状态会记录在结果元数据中，报告里显式标注，避免把降级分数当线上分数。

### 4. 如何保证评测可复现

- **确定性指标**：全部纯 Python 实现（字符级 token、文件级去重排序），不依赖随机采样与外部服务。
- **配置快照**：每次 run 落盘时记录 dataset 版本、target、metrics 列表、top_k、并发数、是否降级。
- **隔离与容错**：单样本超时/异常记为该样本失败，不污染其他样本；并发执行不改变聚合口径（均值按样本顺序无关）。
- **落盘可重放**：结果即文件（`data/harness/runs/{id}.json`），对比与门禁基于文件重算，随时可审计、可在 CI 中离线复判。
- **门禁可执行**：`min / max_drop` 规则把「指标不能掉」变成可自动判定的硬约束，评测从「看报告」升级为「卡发布」。
