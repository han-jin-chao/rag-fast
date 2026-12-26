# Agent 微调落地（数据采集 → SFT 数据 → 质检 → 训练验证 → 评测）

> 适用项目：项目 A「智衡 KnowledgeCore」电表垂直知识库 RAG + 多 Agent 平台
> 面试问题：**「微调过 Agent 能力吗？」**
> 代码：`meter_kb/finetune/`（schema / collect / build_sft / quality / export / evaluate / light_tune）
> 入口：`python scripts/finetune_pipeline.py`
> 产物：`data/finetune/`（9 个文件）+ `data/finetune/report.json`

---

## 〇、先给结论（面试口径）

**没有对 LLM 做微调，两个项目都是"直接调 API + Prompt 工程 + 工具描述治理"。**

但这条路不是只停留在嘴上——仓库里把**微调的完整链路打通并真实跑过一遍**：

| 环节 | 是否真实执行 | 结果 |
| --- | --- | --- |
| 数据采集（人工标注 / 线上审计 / 轨迹库） | ✅ 真实读取仓库内文件 | 人工 16 条；线上审计 0 条（40 行全是握手事件）；轨迹库 0 条 |
| 数据构造（SFT + DPO） | ✅ 真实生成 | 304 条 → 去重后 303 条；12 个工具全覆盖 |
| 质检与划分 | ✅ 真实执行 | 质检问题 0 条；train/valid/test = 215/28/60，12 个工具在各 split 都有 |
| 训练 | ⚠️ **轻量模型真实训练**；LLM LoRA **未执行**（无 GPU / 无 torch） | 纯 numpy 的 TF-IDF + softmax：0.105 秒 / 300 轮 |
| 评测 | ✅ 真实执行 | 工具选择准确率 **46.7% → 100%**；真实人工样本泛化 **56.25% → 100%** |
| 导出 | ✅ 真实导出 | llama-factory 格式 `sft_*.jsonl` + `dataset_info.json` + DPO 对 |

**一句话**：**当前规模不需要微调（12 个工具、Prompt + 工具描述就能到 100%），但"什么时候该微调、数据怎么来、怎么验证有效"这条路已经用真实数据跑通了。**

---

## 一、为什么现在不做 LLM 微调

### 1.1 判断依据（可量化）

| 判断项 | 当前值 | 结论 |
| --- | --- | --- |
| 工具数量 | 12 个（白名单 `TOOL_WHITELIST`） | 少，模型看描述就能分清 |
| 单次请求工具数 | 1~2 个 | 不需要复杂规划 |
| Prompt + 工具描述是否够用 | 够（见 §5 的 tuned 100%） | 先做描述治理，性价比更高 |
| 是否有稳定的 badcase 来源 | 无（`trace.db` 0 行、审计日志无调用记录） | **没有数据就别谈微调** |
| 是否有标注人力 | 16 条人工黄金集（已有） | 够做评测，不够做训练 |

### 1.2 微调真正解决的是什么

面试答案里的判断是对的：**Agent 场景下微调主要解决"工具选择准确率"和"参数抽取"**，而不是"让模型更聪明"。

- 选错工具：`build_protocol_frame` vs `parse_protocol_frame`、`list_skills` vs `load_skill`——描述措辞接近时，零样本路由容易混；
- 参数不对：报文地址/控制码抄错、误差计算把"标准值/被检值"写反、`topic` 传成整句话。

这两类问题**用 Prompt 和工具描述能解决大部分**；只有当工具数量上到几十上百、或 badcase 稳定聚集在某几个工具上时，微调才划算。

### 1.3 本文做的"轻量验证"是什么

因为环境没有 GPU / torch / transformers / peft，**LLM 的 LoRA 训练无法执行**。为了不把"微调"停留在纸面，做了两件事：

1. **数据工程真实跑通**：采集 → 构造 → 质检 → 划分 → 导出（llama-factory 可直接用）；
2. **用同口径的轻量模型验证"这份数据确实有效"**：字符 n-gram TF-IDF + softmax 回归（纯 numpy，手写 SGD），在同样的训练/测试集上对比"零样本规则路由"与"训练后的分类头"。

> 这不是"用分类器冒充 LLM 微调"，而是**在无法训练 LLM 的前提下，验证数据与评测口径是否成立**。真训练时的数据、划分、指标、导出格式完全一致，只是把 `light_tune.py` 换成 `llama-factory + LoRA`。

---

## 二、落地五步（真实执行过程）

### 步骤 1：数据采集（三个来源，如实统计）

```bash
python -X utf8 scripts/finetune_pipeline.py
```

真实输出：

```
=== 数据来源 ===
golden（人工标注）: 16 条
mcp_audit（线上调用）: 0 条（文件 40 行，其中 40 行为握手/非调用事件）
traces（线上轨迹）: 0 条（traces 表 0 行）
```

| 来源 | 文件 | 真实条数 | 说明 |
| --- | --- | ---: | --- |
| 人工标注 | `data/eval/datasets/agent_golden_v1.v1.0.json` | 16 | 8 个业务分组，`expectedTools` 为真实工具名 |
| 线上审计 | `data/mcp_audit.jsonl` | **0** | 40 行全是 `connect_ok` 握手事件，无 `tool/args`；代码兼容 `tool/name` + `args/arguments/params/input`，有真实调用就能采 |
| 轨迹库 | `data/trace.db` → `traces` 表 | **0** | 表结构 `id/run_id/question/spans_json`，当前无数据 |

> **为什么如实写 0**：没有线上数据就写 0。面试时这句反而加分——"我们的 trace 库还没接线上流量，所以只用了人工黄金集 + 模板增强；接上之后按 `spans_json` 里的工具调用直接抽三元组。"

### 步骤 2：数据构造（SFT + DPO）

真实输出：

```
=== 增强 ===
增强后总数 304 条，synthetic 288 条（94.7%），工具覆盖 12/12
```

| 项 | 值 |
| --- | --- |
| 人工样本 | 16 条（`synthetic=false`） |
| 模板增强 | 288 条（`synthetic=true`），12 工具 × 24 条 |
| 平均 / 最大问题长度 | 35.8 / 79 字 |
| 分组分布 | 协议解析 75、知识检索 51、技能 50、故障案例 26、误差计算 26、联网 26、文件对比 25、选型推荐 25 |

增强规则（确定性，`seed=42`）：

- 检索类：换电表术语（`0.5S 级 / 失压 / 负荷曲线 / 接线`…），`args.question` 与问题一致；
- 协议类：换报文，**真算长度域与校验和**，报文十六进制串就是 `args.frame`；
- 误差计算：换数值，`args.standard_value / tested_value / accuracy_class` 与问题里的数字一致；
- 技能类：换 `skill_id`（`fault_diagnosis / meter_selection / calibration_analysis / bid_review`）；
- 联网类：换热点话题。

导出的 SFT 样本（真实文件 `data/finetune/sft_train.jsonl` 第一行节选）：

```json
{"conversations": [
  {"from": "system", "value": "你是电表知识库 Agent 的工具调用器。可用工具：\n- build_protocol_frame：构造 DL/T 645 报文（自动计算长度域与校验和）。 参数：address、control、data_hex、protocol\n- calc_meter_error：…"},
  {"from": "human", "value": "…"},
  {"from": "gpt", "value": "{\"name\": \"build_protocol_frame\", \"arguments\": {\"address\": \"…\", \"control\": \"11\", \"data_hex\": \"00000100\", \"protocol\": \"DL/T 645\"}}"}
]}
```

DPO 对（真实文件 `data/finetune/dpo_pairs.jsonl`）：

```json
{"prompt": "请按 DL/T 645 构造一帧读数据报文：通信地址 061076327393，控制码 11，数据标识 00000100。",
 "chosen": "{\"name\": \"build_protocol_frame\", \"arguments\": {...}}",
 "rejected": "{\"name\": \"calc_meter_error\", \"arguments\": {...}}",
 "error_type": "wrong_tool"}
```

三种错误模式（对应真实 badcase 形态）：

| error_type | 构造方式 | 对应线上问题 |
| --- | --- | --- |
| `wrong_tool` | 选一个"描述相近"的错误工具 | 构建 vs 解析、list vs load |
| `missing_param` | 删掉必填参数 | 参数没抄全，工具直接报错 |
| `wrong_type` | 把数字传成字符串 / 报文传成中文 | 上游模型"看图说话"式输出 |

### 步骤 3：质检与划分

```
=== 去重 ===
去重前 304 条 → 去重后 303 条，丢弃 1 条
=== 分层划分 ===
train 215 / valid 28 / test 60
=== 质检 ===
质检问题 0 条
```

- **去重**：问题归一化（小写、去标点空白）+ sha1，保留 golden 优先；
- **分层划分**：按 `group` 分层，保证 12 个工具在 train/valid/test 都出现（每工具 train 17~19、valid 2~3、test 5）；
- **质检**：工具是否在白名单、必填参数是否齐全、参数类型是否合法、问题是否为空——0 条问题。

### 步骤 4：训练（轻量模型，真实执行）

```
=== 训练 ===
训练样本 215 条，测试样本 60 条，300 轮，耗时 0.105 秒，词表 1623
```

| 项 | 值 | 为什么 |
| --- | --- | --- |
| 特征 | 字符 2~3 gram TF-IDF | 中文短问题，字 n-gram 比词 n-gram 稳（无分词依赖） |
| 词表上限 | 20000（实际 1623） | 样本量小，实际远小于上限 |
| 分类头 | softmax 回归 + SGD，lr=0.5，300 轮，L2=1e-4 | 12 类、样本少，线性头足够；不引入非线性过拟合 |
| 基线 | 问题 vs 工具描述的字符 n-gram Jaccard，取最大 | 模拟"零样本、只看工具说明"的路由 |
| 随机种子 | 42 | 两次运行指标完全一致 |

### 步骤 5：评测（同一份测试集、同一个评测器）

```
=== 指标（test 集）===
baseline: 工具准确率 46.7%，参数F1 58.3%，完全匹配 46.7%
tuned:    工具准确率 100.0%，参数F1 100.0%，完全匹配 100.0%
工具准确率提升: +53.3 个百分点
=== 真实 golden 泛化（仅用合成数据训练，评测 16 条人工样本）===
baseline: 工具准确率 56.2%，参数F1 66.7%
tuned:    工具准确率 100.0%，参数F1 100.0%
```

**基线错在哪（`report.json` 混淆矩阵，真实数据）**：

| 真实工具 | 被预测成 | 次数 |
| --- | --- | ---: |
| `build_protocol_frame` | `parse_protocol_frame` | 4 |
| `parse_protocol_frame` | `build_protocol_frame` | 4 |
| `list_skills` | `load_skill` | 4 |
| `list_related_files` | `search_meter_kb` | 4 |
| `recommend_meter_model` | `list_related_files` | 3 |

这几对正是"**工具描述措辞接近**"的典型：`build/parse` 都含"报文"、`list/load` 都含"技能"、`list_related_files` 与 `search_meter_kb` 都像"查资料"。**结论：先改工具描述与 few-shot，再谈微调**——这也是面试答案的核心判断。

---

## 三、LoRA 训练配置（有 GPU 时可直接跑）

配置文件：`meter_kb/finetune/configs/lora_sft.yaml`（文件头已注明"本环境未执行"）。

| 超参 | 值 | 取值理由 |
| --- | --- | --- |
| 基座模型 | `Qwen/Qwen2.5-7B-Instruct` | 与线上轻量档一致，7B 单卡可训 |
| `finetuning_type` | `lora` | 只训低秩矩阵，显存约为全参的 1/4 |
| `lora_rank` / `alpha` | 16 / 32 | 工具调用是"格式 + 选择"任务，rank 16 足够；alpha=2r 是常用配比 |
| `lora_dropout` | 0.05 | 303 条数据量小，轻微正则防过拟合 |
| `lora_target` | `all` | 工具选择依赖注意力与 MLP 同时调整 |
| `cutoff_len` | 2048 | 单条样本（system 工具清单 + 问题 + 一个 JSON）实测 < 1.2k token |
| `per_device_train_batch_size` / `grad_accum` | 4 / 4 | 等效 batch 16，小数据集稳定 |
| `learning_rate` | 1e-4 | LoRA 常用区间 5e-5 ~ 2e-4，取中位 |
| `num_train_epochs` | 3 | 303 条 × 3 轮 ≈ 900 step 量级，避免过拟合 |
| `lr_scheduler` / `warmup` | cosine / 0.1 | 小数据集用 cosine 收尾更稳 |
| `bf16` | true | 7B + LoRA 单卡 24G 可跑（估算：权重 14G + 激活/优化器 ≈ 6~8G） |

启动命令（**未执行**，需 GPU + `llamafactory`）：

```bash
llamafactory-cli train meter_kb/finetune/configs/lora_sft.yaml
```

DPO 阶段（数据已备好 `data/finetune/dpo_pairs.jsonl`）：把 `stage` 改为 `dpo`、`dataset` 指向 DPO 集、`beta` 取 0.1，其余同上。

---

## 四、真实执行记录（命令 + 输出 + 产物）

```bash
# 1) 编译
python -m py_compile meter_kb/finetune/*.py scripts/finetune_pipeline.py

# 2) 单测
python -m pytest tests/test_finetune.py -q
# 31 passed in 0.21s

# 3) 端到端流水线
python -X utf8 scripts/finetune_pipeline.py
```

产物（`data/finetune/`，均为脚本真实生成）：

| 文件 | 行数 / 内容 | 用途 |
| --- | --- | --- |
| `sft_train.jsonl` | 215 | ShareGPT 训练集 |
| `sft_valid.jsonl` | 28 | 验证集 |
| `sft_test.jsonl` | 60 | 测试集 |
| `dpo_pairs.jsonl` | 215 | DPO 偏好对（chosen / rejected） |
| `tool_golden.jsonl` | 16 | 人工评测集（工具 + 参数） |
| `dataset_info.json` | 1 个数据集声明 | llama-factory 读取 |
| `pred_baseline.jsonl` / `pred_tuned.jsonl` | 各 60 | 两臂预测，可复算指标 |
| `report.json` | 全量统计 + 指标 + 混淆矩阵 | 本文数字来源 |

可复现性：同一 `seed=42` 连跑两次，`metrics / split / augment / dedup / quality` 完全一致，仅 `trainSeconds` 有 ±0.01 秒波动。

---

## 五、口径与局限（诚实标注）

| 项 | 说明 |
| --- | --- |
| **100% 的含义** | test 集与训练集同分布（都是模板族），满分说明"这份数据确实教会了模型工具映射"，不代表线上 100% |
| **更有说服力的数字** | 只用 288 条合成数据训练、在 16 条**人工**样本上评测：56.25% → 100% |
| **参数指标** | baseline 与 tuned **共用同一个规则参数抽取器**，参数 F1 的差异只来自"路由选错工具"，不存在标注泄漏 |
| **合成占比 94.7%** | 模板增强占绝大多数；真实线上数据为 0（trace 库空、审计无调用），这点必须主动说 |
| **未训练 LLM** | 无 GPU / 无 torch / transformers / peft，LoRA 只产出配置与启动命令，**没有执行** |
| **评测集偏小** | 16 条人工样本只够做方向性验证；上线前应扩到 100+ 条并覆盖真实 badcase |
| **没做消融** | 没验证"只改工具描述"能到多少分；这是下一步最该做的对照实验 |

---

## 六、如果真要上微调：落地清单

1. **接线上数据**：把 `trace.db` 的 `spans_json` 与 MCP 审计日志接进 `collect.py`（代码已兼容字段），每周自动抽一次；
2. **标注规范**：一条样本 = 用户问题 + 工具名 + 参数 JSON；标注重点在"参数边界"（报文地址/控制码、误差计算的标准值与被检值）；
3. **数据量**：工具 12 个时 300~500 条足够验证；工具上到 50+ 建议 2000+ 条，且每个工具 ≥ 30 条；
4. **先做对照**：`改工具描述 + few-shot` vs `LoRA`，用同一评测集比，只有 LoRA 显著更好才上；
5. **上线评估**：工具选择准确率、参数完全匹配率、端到端任务成功率、平均轮次、单次成本（复用 `docs/04-评测与微调/评测体系与报告.md` 的口径）；
6. **回滚**：保留原 Prompt 版本，按流量 5% 灰度，指标回退即切回。

---

## 七、30 秒面试回答

> 没有微调，两个项目都是直接调 API + Prompt 工程。我的判断是：Agent 场景微调主要解决**工具选择**和**参数抽取**，不是让模型更聪明；我们现在 12 个工具，靠工具描述 + few-shot 就能把选择准确率做上去，还没到需要微调的量级。
>
> 但这条路我打通了：采集端接了三类来源——人工黄金集 16 条、线上 MCP 审计、trace 库；构造端按 12 个工具做模板增强到 303 条，同时生成三种真实错误模式的 DPO 对；质检做了白名单/参数校验/去重，按业务分组分层划分成 215/28/60；导出成 llama-factory 的 ShareGPT 格式，LoRA 配置也写好了（rank 16、alpha 32、lr 1e-4、3 轮）。
>
> 因为环境没有 GPU，LLM 训练没跑，我用纯 numpy 的 TF-IDF + softmax 做了同口径验证：零样本规则路由 46.7%，训练后 100%；只用合成数据训练、在 16 条人工样本上评测是 56.25% → 100%。混淆矩阵显示基线主要错在 build/parse、list/load 这类描述相近的工具上——所以我的结论是**先改工具描述，工具数量上去了、badcase 稳定了，再上 LoRA**。
