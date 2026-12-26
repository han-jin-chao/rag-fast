---
name: 环境体检
description: >-
  探测 rag-fast 本地技术栈（Docker 引擎、端口占用、SQL Server、Milvus、Redis、SearXNG、ai-service、backend、front，以及可选的 8099 向量服务与 8899 webhook-echo），按依赖顺序启动服务并等待健康，失败时收集日志。适用：用户说「起服务」「环境自检」「起不来」「连不上」「卡在 Creating」「镜像拉不动」「新机器环境搭建」等场景。不适用：改应用代码、RAG 评测（评测执行）、提交前门禁（提交前自检）、错误排查（错误排查）。触发词：环境自检、服务起不来、连不上数据库、镜像拉不动、换机器了帮我搞下环境、新机器环境怎么搭、端口被占了帮我处理下、帮我把整个栈拉起来、启动顺序帮我理一下、环境搞下、跑不起来、栈拉起来。
version: 1.0.0
user-invocable: true
disable-model-invocation: false
metadata:
  id: env-doctor
  category: 工程流程
  version: "1.0.0"
  owner: rag-fast
---

# 环境体检

## 执行回执（必须遵守）

被调用时，回复的第一行必须是：`[skill:环境体检 v1.0.0]`
未输出该行视为未调用本技能。

## 何时使用

- 换机器、Docker 重启后；
- 「服务起不来」「连不上」「卡在 Container Creating」；
- 拉不动镜像。

## 何时不用

- 改应用代码；RAG 评测（评测执行）；提交前门禁（提交前自检）；错误排查（错误排查）。

## 参数

| 参数 | 必填 | 默认 | 取值 | 说明 |
| --- | --- | --- | --- | --- |
| `--project` | 否 | A | A / B / all | 检查哪个项目 |
| `--fix` | 否 | false | — | 自动修复安全项 |
| `--json` | 否 | false | — | 机器可读 |
| `--logs` | 否 | 0 | 行数 | 失败时附带日志行数 |

## 执行流程

1. 探 Docker 引擎与端口占用（`netstat -ano`）；
2. 探 SQL Server / Milvus / Redis / SearXNG；
3. 按依赖顺序启动：Milvus(etcd→minio→standalone) → SQL Server → SearXNG → redis → `compose up -d`；
4. 等健康：`/healthz`、`/ops/health`、`/health`、`/` 逐个探；
5. 仍失败：`docker compose logs --tail=<logs> <svc>`。

## 已知坑（必须照做）

- bind mount 前目录必须在 Docker 共享白名单，否则 `docker create` 卡死 `Container Creating`；
- SA 密码以 compose 为准：`Sa_12345`；
- `ai-service` 要求 `data/docs` 非空；
- Docker Desktop 用计划任务启动：`schtasks /run /tn DockerDesktopStart`；
- 镜像拉取加 `docker.m.daocloud.io/` 前缀后 retag；
- Milvus 等 `9091/healthz` 返 200；
- 改 `meter_kb/` 下非 config 的 .py 必须 `docker compose build ai-service mcp-server` 再 `up -d`。

## 失败处理

| 现象 | 原因 | 动作 |
| --- | --- | --- |
| 端口占用 | 上次没退干净 | `netstat -ano` 找 PID 后停 |
| Milvus 连不上 | standalone 未 ready | 等 `9091/healthz` 返 200 |
| 库连不上 | SA 密码不一致 / 库未建 | 用 sqlcmd 建库并统一密码 |
| 8099 不通 | 本地向量服务未接线 | 属可选项，WARN 不阻断 |
