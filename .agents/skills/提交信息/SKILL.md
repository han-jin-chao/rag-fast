---
name: 提交信息
description: >-
  根据当前改动生成 conventional commit message，可选执行提交：先取 git status/diff，按文件类型推断 type 与 scope，生成「type(scope): 中文摘要」+ body（动机/改动点）+ footer（BREAKING CHANGE 如有），再用 git add 指定文件后 commit。适用：用户说 提交信息 / commit message / 帮我提交 / 生成 commit / 提交代码 / 写提交信息 时。不适用：提交前门禁（提交前自检）、代码评审（代码评审）。触发词：提交信息、commit message、帮我提交、生成 commit、提交代码、写提交信息、怎么提交、提交一下、传git、传一下git、推送、push、上传、git push、同步到git、提交下。
version: 1.0.0
user-invocable: true
disable-model-invocation: false
metadata:
  id: commit-message
  category: 通用开发
  version: "1.0.0"
  owner: rag-fast
---

# 提交信息

## 执行回执（必须遵守）

被调用时，回复的第一行必须是：`[skill:提交信息 v1.0.0]`
未输出该行视为未调用本技能。

## 何时使用

- 需要生成 commit message；
- 用户说「帮我提交 / 写提交信息」。

## 何时不用

- 提交前门禁（提交前自检）；代码评审（代码评审）。

## 参数

| 参数 | 必填 | 默认 | 取值 | 说明 |
| --- | --- | --- | --- | --- |
| `--scope` | 否 | 自动 | 任意 | 作用域 |
| `--type` | 否 | 自动推断 | feat/fix/docs/refactor/test/chore/style | 提交类型 |
| `--no-commit` | 否 | false | — | 只生成不提交 |
| `--json` | 否 | false | — | 机器可读 |

## 执行流程

1. `git status --porcelain` + `git diff` 取改动；
2. 按文件类型推断 type 与 scope；
3. 生成「type(scope): 中文摘要」+ body + footer；
4. `--no-commit` 时只输出；否则 `git add` 指定文件后 commit。

## 已知坑

- **禁止 `git add -A`**（工作区有其他会话改动）；
- 只 add 本次相关文件；
- 摘要用中文、≤50 字；
- 不要编造未改动的文件；
- 不要动别人的改动。

## 失败处理

| 现象 | 原因 | 动作 |
| --- | --- | --- |
| 无改动 | 工作区干净 | 提示先改代码 |
| 取不到 diff | 不在 git 仓库 | 确认仓库根 |
| 提交冲突 | 他人已提交 | 先 pull 再提交 |
| 钩子拦截 | 门禁未过 | 先跑 提交前自检 |
