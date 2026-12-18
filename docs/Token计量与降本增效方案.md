# Token 计量与降本增效方案（企业级）

> 目标：把「模型每一次调用」变成可计量、可限额、可优化、可审计的企业资产。
> 一句话：**先计量，再裁剪，后复用** —— 让每一分 token 都有归属、有预算、有下降曲线。

---

## 1. 总体方案

```
                    ┌──────────────────────────────────────────────┐
  用户/前端  ──►    │ Spring Boot 后端（身份透传 + 管理鉴权）        │
                    └───────────────┬──────────────────────────────┘
                                    │ X-User-Id / X-Username / X-User-Role / X-User-Department
                                    ▼
                    ┌──────────────────────────────────────────────┐
                    │ ai-service（FastAPI）                         │
                    │  ① call_context 注入身份/场景/run_id          │
                    │  ② 配额预检 precheck()                        │
                    │  ③ 降本：语义缓存 → 上下文裁剪 → LLM          │
                    │  ④ UsageCallback 自动埋点（llm.py 单点接入）  │
                    │  ⑤ 结束：drain() → summary_by_run() → consume │
                    └───────────────┬──────────────────────────────┘
                                    │ 异步队列（内存）+ 后台线程批量落库
                                    ▼
                    ┌──────────────────────────────────────────────┐
                    │ SQLite  data/tokens.db（WAL）                  │
                    │  token_usage  明细：谁/何时/哪个场景/多少 token │
                    │  token_quota  配额：上限/已用/周期/状态         │
                    │  answer_cache 语义缓存：问题→答案→向量          │
                    └───────────────┬──────────────────────────────┘
                                    │
                                    ▼
                    ┌──────────────────────────────────────────────┐
                    │ Token 中台（前端）                             │
                    │  全员：我的配额 / 我的用量 / 我的流水           │
                    │  管理员：全局看板 / 按场景·按用户排行 /         │
                    │           配额分配 / 一键清零                   │
                    └──────────────────────────────────────────────┘
```

**关键设计决策**

| 决策 | 说明 |
| --- | --- |
| 埋点收口在 `llm.py` | 全项目 10+ 处 LLM 调用点全部走 `make_chat_llm()`，改一处即全覆盖，不散落 |
| 内存队列 + 后台批量落库 | 埋点零阻塞主链路，单轮结束再 `drain()` 汇总，对对话 RT 无可感知影响 |
| 配额与用量同库存放 | 都在 `data/tokens.db`，后端只转发 ai-service，避免跨库事务 |
| 配额拦截默认关闭 | `TOKEN_QUOTA_ENABLED=false`，先全量计量，运行稳定后再开启拦截 |
| 数据随 `./data` 挂载 | 容器重启不丢，历史可追溯 |

---

## 2. 代码落地清单

### 2.1 计量内核（新增 `meter_kb/token_meter/`）

| 文件 | 职责 |
| --- | --- |
| [context.py](../../meter_kb/token_meter/context.py) | `CallContext` + `ContextVar`，一次请求的身份/场景/run_id 透传 |
| [store.py](../../meter_kb/token_meter/store.py) | `TokenStore`：`token_usage` / `token_quota` 两张表 + 汇总/日序列/扣减 |
| [record.py](../../meter_kb/token_meter/record.py) | `UsageCallback` 埋点、异步队列、`drain()` 落库 |
| [trim.py](../../meter_kb/token_meter/trim.py) | `count_tokens`（tiktoken cl100k_base）+ `trim_text` / `trim_nodes` |
| [cache.py](../../meter_kb/token_meter/cache.py) | `AnswerCache`：归一化精确命中 → embedding 余弦相似度命中 |
| [quota.py](../../meter_kb/token_meter/quota.py) | `precheck` / `consume` / `set_quota` / `list_quotas` / `reset_used` |
| [benchmark.py](../../meter_kb/token_meter/benchmark.py) | 降本基准：三轮真实调用对比，输出实测 token |

### 2.2 接入点（修改）

| 文件 | 改动 |
| --- | --- |
| [config.py](../../meter_kb/config.py) | 新增第 13 段 `TOKEN_METER` 配置契约（唯一配置中心） |
| [llm.py](../../meter_kb/llm.py) | `make_chat_llm()` 注入 `UsageCallback`、流式开 `stream_usage`；新增 `make_lite_llm()` 轻量模型工厂 |
| [services/rag_direct.py](../../meter-kb-platform/ai-service/services/rag_direct.py) | 降本主链路：缓存命中回放 → 上下文裁剪 → 流式回答 → 写缓存 |
| [routers/chat.py](../../meter-kb-platform/ai-service/routers/chat.py) | `call_context` 注入身份、配额预检、`done` 事件回传本轮 token 与配额 |
| [routers/token.py](../../meter-kb-platform/ai-service/routers/token.py) | 9 个 token 接口（状态/总览/汇总/流水/日曲线/我的配额/配额清单/分配/清零） |
| [app_state.py](../../meter-kb-platform/ai-service/app_state.py) | startup `configure()`，shutdown `drain()` |
| [main.py](../../meter-kb-platform/ai-service/main.py) | 注册 token 路由 |
| [memory/store.py](../../meter_kb/memory/store.py) | 摘要压缩改用 `make_lite_llm()`，并归入 `compact` 场景 |

### 2.3 平台中台（Java + 前端）

| 文件 | 改动 |
| --- | --- |
| [AiClient.java](../../meter-kb-platform/backend/src/main/java/com/meterkb/platform/service/AiClient.java) | 9 个 token 接口转发（自动带上用户身份头） |
| [TokenController.java](../../meter-kb-platform/backend/src/main/java/com/meterkb/platform/controller/TokenController.java) | `/api/token/**`、`/api/quota`、`/api/admin/quota/**`，管理员接口首行 `LoginUser.requireAdmin()` |
| [Requests.java](../../meter-kb-platform/backend/src/main/java/com/meterkb/platform/dto/Requests.java) | `TokenQuota` 请求体（校验注解） |
| [TokenCenter.tsx](../../meter-kb-platform/front/src/pages/TokenCenter.tsx) | Token 中台页面：统计卡 / 全局排行 / 配额分配 / 调用流水 |
| [AppLayout.tsx](../../meter-kb-platform/front/src/components/AppLayout.tsx) | 侧边菜单「Token 中台」 |
| [App.tsx](../../meter-kb-platform/front/src/App.tsx) | 路由 `/token` |

---

## 3. 降本三件套

### ① 上下文裁剪（`TOKEN_TRIM_CONTEXT` / `TOKEN_CONTEXT_BUDGET`）

深召回（`deep` 模式）一次可拿回 40 个片段，远超模型需要。
`trim_nodes()` 按 token 预算（默认 6000）保留高分片段、丢弃低分片段，
首条超限则截断保留，保证不会把唯一相关片段整条丢掉。

```
原始 prompt ≈ 20,583 token/题  →  裁剪后 ≈ 6,171 token/题
```

### ② 语义缓存（`TOKEN_CACHE_ENABLED` / `TOKEN_CACHE_SIMILARITY`）

`AnswerCache` 两级命中：

1. **归一化精确命中**（去标点/空白/大小写）—— 零成本，命中率最高；
2. **embedding 余弦相似度**（阈值默认 0.97）—— 同一问题的不同问法也能复用。

命中直接回放答案并记 `cache_hit=1`，**本轮 0 token 消耗**。
缓存库 `data/answer_cache.db` 与用量库同目录持久化。

### ③ 轻量模型分级（`TOKEN_LITE_MODEL`）

后台低难度、高频任务（**对话摘要压缩**）改用更便宜的模型，把昂贵的主模型留给用户对话。
配置项：`TOKEN_LITE_MODEL` / `TOKEN_LITE_BASE_URL` / `TOKEN_LITE_API_KEY` / `TOKEN_LITE_TEMPERATURE`。
留空 = 不启用分级，自动回退主模型（功能不受影响）。

---

## 4. 每轮 token 用量实测记录

**基准环境**：真实 LLM 调用（LongCat-2.5），真实知识库语料
（`data/docs` 下 21,759 字符 / 20,383 token，模拟一次深召回），6 个固定问题。

复现命令：

```bash
python -X utf8 -m meter_kb.token_meter.benchmark
```

### 4.1 三轮对比总表

| 轮次 | 策略 | 输入 token | 输出 token | 合计 token | 缓存命中 | 较基准降幅 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| **A** | 优化前（不裁剪 + 不缓存） | 123,523 | 711 | **124,234** | 0/6 | — |
| **B** | 开启上下文裁剪（预算 6000） | 37,026 | 3,092 | **40,118** | 0/6 | **↓ 67.7%** |
| **C** | 再开启语义缓存（同批问题重问） | 0 | 0 | **0** | 6/6 | **↓ 100.0%** |

> 结论：**单次请求平均 token 从 20,706 降到 6,686（↓67.7%）；重复问题降到 0。**
> 按一天 1,000 次问答、其中 40% 为重复问题估算：
> 优化前 ≈ 2,070 万 token/天，优化后 ≈ 401 万 token/天，**每天省约 1,670 万 token**。

### 4.2 逐题明细（轮次 A / B / C）

| # | 问题 | A 输入 | A 合计 | B 合计 | C 合计 |
| --- | --- | ---: | ---: | ---: | ---: |
| 1 | 单相智能电表的基本电流和最大电流怎么选？ | 20,589 | 20,638 | 6,382 | 0 |
| 2 | 电表显示 Err-04 是什么原因，怎么处理？ | 20,585 | 20,819 | 6,856 | 0 |
| 3 | 1 级电能表在 5% 基本电流下的误差限是多少？ | 20,594 | 20,716 | 6,578 | 0 |
| 4 | 645 规约读总电能量帧怎么组？ | 20,583 | 20,730 | 6,795 | 0 |
| 5 | 集中器抄表失败如何排查？ | 20,579 | 20,644 | 6,759 | 0 |
| 6 | 关口表与普通居民表在准确度等级上有什么区别？ | 20,593 | 20,687 | 6,748 | 0 |

完整明细（含每题 prompt/completion 拆分）见 `data/token_benchmark.json`。

---

## 5. 管理员 Token 中台

入口：左侧菜单 **「Token 中台」**（`/token`）。

### 5.1 全员可见

- **统计卡**：累计调用、累计 Token（输入/输出拆分）、我的配额用量进度条、降本策略开关状态；
- **我的配额**：周期上限、已用、剩余、周期键（`YYYY-MM-DD` / `YYYY-MM` / `all`）；
- **调用流水**：每条模型调用的用户、场景、模式、模型、是否缓存命中、输入/输出/合计 token、耗时。

### 5.2 管理员额外能力（角色 `ADMIN`）

- **全局看板**：按场景 / 按用户 Top 的 token 排行，快速定位「谁在被谁消耗」；
- **配额分配**：
  1. 顶部下拉选择用户（支持搜索），或在配额表点「调整」；
  2. 设置**周期配额上限**（0 = 不限）、**周期**（按天 / 按月 / 累计不清零）、**是否启用限制**；
  3. 保存即生效，`token_quota` 表落库，用户下一轮请求按新配额执行；
- **一键清零**：把某用户当前周期已用量清零（不改上限），用于临时解限；
- 接口：`GET /api/admin/quota`、`POST /api/admin/quota`、`POST /api/admin/quota/{userId}/reset`。

### 5.3 配额机制说明

| 项 | 行为 |
| --- | --- |
| 周期 | `day`（`YYYY-MM-DD`）/ `month`（`YYYY-MM`）/ `total`（`all`） |
| 周期切换 | 自动清零已用量（`period_key` 变化即重置），无需人工干预 |
| 新用户 | 首次调用自动建档，默认配额 `TOKEN_QUOTA_DEFAULT`（默认 200 万 token/月） |
| 超额行为 | `TOKEN_QUOTA_ENABLED=true` 时返回 SSE `error` 事件（含已用/上限/周期），前端提示联系管理员 |
| 计量口径 | 按**实际发生**的模型调用逐条记账；缓存命中记 `cache_hit=1` 且 token 为 0 |

---

## 6. 配置契约（`meter_kb/config.py` → `TOKEN_METER`）

| 键 | 环境变量 | 默认 | 说明 |
| --- | --- | --- | --- |
| `enabled` | `TOKEN_METER_ENABLED` | `true` | 总开关，关闭后埋点/裁剪/缓存全部失效 |
| `db_path` | `TOKEN_METER_DB` | `<repo>/data/tokens.db` | 落库路径 |
| `queue_size` | `TOKEN_METER_QUEUE_SIZE` | `20000` | 内存队列容量 |
| `flush_interval` | `TOKEN_METER_FLUSH_INTERVAL` | `5` | 后台落库间隔（秒） |
| `flush_batch` | `TOKEN_METER_FLUSH_BATCH` | `200` | 单次批量写入条数 |
| `quota_enabled` | `TOKEN_QUOTA_ENABLED` | `false` | 是否开启超额拦截 |
| `quota_period` | `TOKEN_QUOTA_PERIOD` | `month` | 配额周期 |
| `quota_default` | `TOKEN_QUOTA_DEFAULT` | `2000000` | 新用户默认配额 |
| `trim_context` | `TOKEN_TRIM_CONTEXT` | `true` | 上下文裁剪开关 |
| `context_token_budget` | `TOKEN_CONTEXT_BUDGET` | `6000` | 单次 prompt 上下文预算 |
| `cache_enabled` | `TOKEN_CACHE_ENABLED` | `true` | 语义缓存开关 |
| `cache_similarity` | `TOKEN_CACHE_SIMILARITY` | `0.97` | 相似度命中阈值 |
| `cache_ttl` | `TOKEN_CACHE_TTL` | `3600` | 缓存有效期（秒） |
| `lite_model` | `TOKEN_LITE_MODEL` | 空 | 轻量模型名，空则不分级 |

---

## 7. 上线步骤

1. **镜像重建**：改 Python / `meter_kb` → `docker compose up -d --build ai-service`；改后端 → `docker compose up -d --build backend`（多阶段构建，无需本地 Maven）。
2. **开启计量**：保持默认（已开），观察 1~2 天用量数据。
3. **调优**：按全局看板确认裁剪预算与缓存阈值的实际收益。
4. **开启限额**：确认数据合理后 `TOKEN_QUOTA_ENABLED=true`，按部门/角色分配配额。
5. **持续运营**：每周看「按用户排行」与「缓存命中率」，把高频重复问题沉淀为知识库条目，进一步压低 token。

---

## 8. 审计与排障

| 现象 | 排查 |
| --- | --- |
| 没有用量数据 | ① `TOKEN_METER_ENABLED` 是否为 false；② `data/tokens.db` 是否生成；③ 直接查 `/token/status` |
| 缓存始终不命中 | 检查 `answer_cache.db` 条目数（`AnswerCache.stats()`）、`cache_similarity` 是否过高、embedding 是否可用 |
| 配额未拦截 | `TOKEN_QUOTA_ENABLED` 默认 false；确认用户配额行 `status=1` |
| 队列丢弃 | 日志 `[Token] 队列溢出`，调大 `TOKEN_METER_QUEUE_SIZE` 或缩短 `flush_interval` |
