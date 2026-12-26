---
name: 提交前自检
description: >-
  提交 / 提 PR 前跑最小校验集：先枚举已改动与未跟踪文件，再按改动后缀挑选校验范围（ruff、pytest、容器内 mvn、容器内 npm build），最后输出 PASS/FAIL 报告，附首条错误与 文件:行号。适用：用户说 提交前检查 / 自检 / 跑门禁 / 准备 commit / pre-commit check / 改动过不过门禁 时。不适用：生成提交信息（提交信息）、RAG 评测（评测执行）、全仓扫描（全仓扫描）。触发词：提交前检查、自检、跑门禁、准备 commit、pre-commit check、改动过不过门禁、提交前帮我跑一遍校验、能不能提交、跑下门禁、能不能提交、检查下改动。
version: 1.0.0
user-invocable: true
disable-model-invocation: false
metadata:
  id: precheck
  category: 工程流程
  version: "1.0.0"
  owner: rag-fast
---

# 提交前自检

## 执行回执（必须遵守）

被调用时，回复的第一行必须是：`[skill:提交前自检 v1.0.0]`
未输出该行视为未调用本技能。

## 何时使用

- commit 前、提 PR 前；
- 不确定改了什么、担心漏 untracked。

## 何时不用

- 生成提交信息（提交信息）；RAG 评测（评测执行）；全仓扫描（全仓扫描）。

## 参数

| 参数 | 必填 | 默认 | 取值 | 说明 |
| --- | --- | --- | --- | --- |
| `--scope` | 否 | auto | auto / py / ts / java / all | 校验范围 |
| `--fast` | 否 | false | — | 只跑 py 且 pytest -x |
| `--with-build` | 否 | false | — | 额外跑容器内 mvn / npm build |
| `--json` | 否 | false | — | 机器可读 |

## 执行流程

1. `git status --porcelain` 枚举改动与未跟踪（untracked 不参与 CI，必须先 `git add`）；
2. 按改动后缀选范围：`.py → py`、`.ts/.tsx → ts`、`.java/.xml → java`；
3. 逐项跑，记录退出码与首条错误；
4. 汇总 PASS/FAIL 报告。

## 通过标准

| 项 | 命令 | 标准 |
| --- | --- | --- |
| ruff | `python -m ruff check --no-cache --select E9,F63,F7,F82 .` | 退出码 0 |
| pytest | `python -m pytest tests/ -q` | 退出码 0（基线 589 passed, 3 skipped） |
| java | 容器内 `mvn -B -q compile` | 退出码 0 |
| ts | 容器内 `npm ci && npm run build` | 退出码 0（`tsc --noEmit` 硬门禁） |

## 已知坑

- untracked 文件不参与 CI，必须先 `git add`；
- 本机无 mvn / node，必须用容器跑；
- `ci-backend.yml` 跳过测试，本地编译通过 ≠ 后端测试通过；
- ruff 报 F821 是未定义变量。

## 失败处理

| 现象 | 原因 | 动作 |
| --- | --- | --- |
| ruff 报 F821 | 未定义变量 | 修 import |
| pytest 大量失败 | 改动破坏契约 | 看首条失败，勿逐个改 |
| tsc 报 implicit any | strict 模式 | 给回调参数显式类型 |
| 容器构建失败 | 镜像 / 依赖 | 看容器日志 |
