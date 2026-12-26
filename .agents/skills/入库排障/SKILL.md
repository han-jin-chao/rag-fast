---
name: 入库排障
description: >-
  诊断 rag-fast 入库链路：探测 ai-service 健康状态，经 GET /documents 列出已入库文件与 chunk，抽查母块与子块，把 data/docs 与 Milvus 求差集，覆盖解析失败、中文编码、大文件、Milvus 不可用、版本切换、重复入库六类失败点。适用：点「触发入库」后进度停在 parse 或 index、文档在 data/docs 里但检索不到、中文入库后变乱码、报 409 已有入库任务在执行、Milvus 连接超时、版本切换后检索为空、怀疑同一文件重复入库。不适用：文档数字或行号回填、生成技能清单、直接删文件改数据、通用报错（错误排查）、环境起不来（环境体检）。触发词：入库卡住了、刚入库的文档搜不到、向量库和磁盘对不上、中文入库乱码、409 已有入库任务、Milvus 连不上、版本切换后检索为空、重复入库、触发入库后进度停在解析、搜不到、入库失败、传不进去。
version: 1.0.0
user-invocable: true
disable-model-invocation: false
metadata:
  id: ingest-debug
  category: 项目核心
  version: "1.0.0"
  owner: rag-fast
---

# 入库排障

## 执行回执（必须遵守）

被调用时，回复的第一行必须是：`[skill:入库排障 v1.0.0]`
未输出该行视为未调用本技能。

## 何时使用

- 点「触发入库」后进度停在 parse / index；
- 文档在 `data/docs` 里但检索不到；
- 中文内容入库后变乱码，或大 PDF/Word 入库卡住；
- 报 409、Milvus 超时、版本切换后检索为空；
- 怀疑重复入库。

## 何时不用

- 文档数字 / 行号对不上；通用报错（错误排查）；环境起不来（环境体检）。

## 参数

| 参数 | 必填 | 默认 | 取值 | 说明 |
| --- | --- | --- | --- | --- |
| `--file` | 否 | 空 | 文件名 / 子串 | 只看指定文件 |
| `--deep` | 否 | false | — | 抽查全部文件母块 / 子块 |
| `--fix` | 否 | false | — | 只打印建议命令，不改数据 |
| `--json` | 否 | false | — | 机器可读 |
| `--base-url` | 否 | 自动探测 8001→8000 | URL | ai-service 基地址 |
| `--internal-token` | 否 | dev 令牌 | 字符串 | X-Internal-Token |

## 执行流程

1. 探 `GET {base}/health`（先 8001 再 8000）；
2. 不可用 → `SKIP` + 手动命令（`curl /health`、`docker compose ps`、`docker compose logs --tail=200 ai-service`）；
3. 可用 → `GET /documents` 拿 `files[]`，`GET /documents/{file}/chunks` 抽查母块→子块；
4. 扫 `data/docs` 与已入库文件名求差集；
5. 按 6 类失败点判定，输出诊断树；
6. `--fix` 只打印建议命令，绝不直接改库。

## 已知坑

- **Milvus 重试很贵**：`retries=60, delay=2.0`，没起时阻塞约 2 分钟；
- **编码回退链**：`utf-8-sig → gbk → latin-1`，`latin-1` 永不抛错，坏字节静默变乱码；
- **409 并发**：`state.ingest_status["running"]` 为真时直接 409；
- 入库按 `rel_path` 去重，跨目录同名是两份；
- 解析阶段只扫清单，真正解析在 `add_new_documents`；
- `.doc` 不在 `SUPPORTED_EXTS`，必须先转 `.docx`。

## 失败处理

| 现象 | 原因 | 动作 |
| --- | --- | --- |
| `SKIP: ai-service 不可达` | 服务没起 | 起服务后重跑 |
| 409 `已有入库任务在执行` | 上次任务未复位 | 查 `/ingest/status`，必要时重启 ai-service |
| 入库成功但检索为空 | 版本未激活 / chunk 为 0 | 看 `data/version_state.json` 的 `active_version` |
| 中文乱码 | 落到 latin-1 分支 | 转存 UTF-8 后重新入库 |
| 大文件卡住 | 解析超时 / 超上限 | 拆分文档或调大上限 |
