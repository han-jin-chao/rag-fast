---
name: 评测执行
description: >-
  通过 harness CLI（数据集、评测目标、指标、并发、k）端到端跑 rag-fast 评测流水线，再应用质量门禁、与基线运行对比，并在 data/harness 下写出 Markdown 报告。适用：用户要求跑评测 / 回归 / 质量门禁 / 对比基线 / 出评测报告 / 运行评测或回归。不适用：写新指标或新数据集、跑单元测试（单元测试）、提交前门禁（提交前自检）。触发词：帮我跑一下评测、回归一下、出个评测报告、质量门禁过一下、对比一下基线、评测跑一下、评测数字、基线对比、指标对比、评测报告、跑下评测、测下效果。
version: 1.0.0
user-invocable: true
disable-model-invocation: false
metadata:
  id: eval-run
  category: 项目核心
  version: "1.0.0"
  owner: rag-fast
---

# 评测执行

## 执行回执（必须遵守）

被调用时，回复的第一行必须是：`[skill:评测执行 v1.0.0]`
未输出该行视为未调用本技能。

## 何时使用

- 改完检索参数 / Agent / prompt 后回归；
- 上线前质量门禁；
- 需要可引用的评测数字。

## 何时不用

- 写新指标 / 数据集；跑单元测试（单元测试）；提交前门禁（提交前自检）。

## 参数

| 参数 | 必填 | 默认 | 取值 | 说明 |
| --- | --- | --- | --- | --- |
| `--target` | 否 | retrieval | retrieval / rag / agent-scripted / guard / loop | 评测目标 |
| `--dataset` | 否 | 按 target 自动 | meter_golden_v1 / meter_golden_v2 / agent_golden_v1 / guard_golden_v1 | 数据集 |
| `--metrics` | 否 | 全量 | 逗号分隔 | 指标 |
| `--k` | 否 | 5 | 1~20 | 召回截断 |
| `--concurrency` | 否 | 2 | int | 并发 |
| `--baseline` | 否 | 空 | run_id / latest | 基线对比 |
| `--gate-min` | 否 | recallAtK=0.9,mrr=0.9 | k=v 列表 | 绝对下限 |
| `--gate-drop` | 否 | 0.02 | float | 相对基线最大跌幅 |
| `--json` | 否 | false | — | 机器可读 |

## 执行流程

1. Preflight：数据集条数、`QUOTA.enabled` 是否会导致 429；
2. `python -m meter_kb.harness.cli run ... --dir data/harness/runs`；
3. 解析最新 `runs/{id}.json` 的 `metrics / by_group / samples`；
4. 门禁：绝对下限 + 相对基线跌幅；
5. 归档 `data/harness/report-<id>.md`；
6. FAIL 时打印 `samples` 中 `passed=false` 的前 5 条。

## 诚实口径（必须说）

- `ragas.enabled=false` 时报告为 `degraded`，RAGAS 五项为 `null`；此时只能引用离线指标（Recall@K / MRR / nDCG / Precision / ROUGE / BLEU / 引用准确率 / 幻觉率），**不得**说「忠实度 0.9x」。
- 外部 LLM 不可用时走本地 BM25 + 抽取式降级，指标能证明检索链路，不等同线上大模型效果。

## 已知坑

- `harness` 的 `gate` 子命令默认规则比本技能默认宽松；
- `guard` / `loop` 目标不产出 recall/mrr，门禁规则要换成 `guardAccuracy` / `loopSignalAccuracy`；
- 运行前若 `QUOTA.enabled=true` 且 RPM 低，评测可能被 429 打断。

## 失败处理

| 现象 | 原因 | 动作 |
| --- | --- | --- |
| 数据集不存在 | id 写错 | `python -m meter_kb.harness.cli datasets` 列可用 |
| 全 0 分 | target 与 dataset 不匹配 | 换 target |
| 门禁 FAIL | 指标跌破 | 看 by_group 定位哪个领域掉 |
| 429 | QUOTA RPM 低 | 调高 RPM 或关 QUOTA |
