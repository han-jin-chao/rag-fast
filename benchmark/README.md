# benchmark — AI 服务性能压测方案

给 rag-fast 的 AI 服务（FastAPI，`http://localhost:8001`）做可复现的性能压测，产出可写进简历的量化数据（QPS / P50 / P95 / P99 / 并发承载）。

## 目录

```
benchmark/
├── locustfile.py            # Locust 压测场景（检索 / 健康检查 / 流式问答）
├── bench_retrieval.py       # 纯标准库并发压测脚本（零第三方依赖）
├── results/                 # 实际跑出来的结果（JSON）
│   ├── retrieval_c1_r20.json
│   ├── retrieval_c5_r50.json          # 首次冷启动
│   ├── retrieval_c5_r50_warm.json     # 热态
│   ├── retrieval_c10_r100.json
│   └── retrieval_c20_r200.json
└── README.md
```

## 环境要求

- Python 3.10+（实测 3.11.9）
- `bench_retrieval.py`：**零依赖**，只用标准库 `urllib` + `concurrent.futures`，无需 pip 安装。
- `locustfile.py`：需要 `pip install -r benchmark/requirements.txt`（仅含 `locust`）。
  > 说明：Locust 属可选依赖，本机未安装，因此 `results/` 下暂无 Locust 产物；检索 / 并发 / 配额三类结果均由零依赖脚本产出。

> 接口路径说明：FastAPI ai-service 的检索路由实际是 `POST /search`，请求体字段为 `query`（`POST /knowledge/search` 是 Spring Boot 网关的路径，直连 8001 会 404）。脚本默认打 `/search`，可用 `--path` / `--field` 适配其他网关。

## 快速开始

### 1. 纯 Python 压测（推荐，零依赖）

```bash
# 任务基准：并发 5 × 50 请求
python benchmark/bench_retrieval.py --concurrency 5 --requests 50

# 指定服务地址 / 结果落盘
python benchmark/bench_retrieval.py --concurrency 10 --requests 100 --url http://localhost:8001
python benchmark/bench_retrieval.py --concurrency 20 --requests 200 --json-out benchmark/results/run.json
```

参数：

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--concurrency` | 5 | 并发数 |
| `--requests` | 50 | 总请求数 |
| `--url` | http://localhost:8001 | 服务地址 |
| `--path` | /search | 检索路径 |
| `--field` | query | 问题字段名 |
| `--question` | DL/T 645 通信规约的帧格式与控制码 | 检索问题 |
| `--mode` | fast | fast / deep |
| `--timeout` | 60 | 单请求超时（秒） |
| `--json-out` | 无 | 结果写入 JSON 文件 |

输出：总请求数 / 成功数 / 失败数 / 总耗时 / RPS / 平均延迟 / P50 / P95 / P99 / 最小最大 / 状态码分布。

### 2. Locust 压测（分布式 / Web 面板）

```bash
pip install locust

# 启动 Web 面板（默认 http://localhost:8089）
locust -f benchmark/locustfile.py

# 指定目标服务
set LOCUST_HOST=http://localhost:8001        # Windows
export LOCUST_HOST=http://localhost:8001     # Linux/macOS

# 无头模式：20 用户，每秒起 5 个，跑 30 秒
locust -f benchmark/locustfile.py --headless -u 20 -r 5 --run-time 30s
```

场景：

| User 类 | 接口 | 说明 |
| --- | --- | --- |
| `RetrievalUser` | POST /search | 并发检索，统计 P50/P95/P99 与 RPS（不消耗 token） |
| `HealthUser` | GET /health | 高频健康检查，测基础承载 |
| `ChatUser` | POST /chat | 流式问答（SSE）。⚠️ **消耗 LLM token，默认权重 0 不参与**，需要时用 `--class-picker` 单独勾选 |

## 实测结果（本机，2026-12-24）

服务：FastAPI ai-service @ localhost:8001，检索模式 `fast`，问题固定为「DL/T 645 通信规约的帧格式与控制码」。

| 并发 | 请求数 | 成功 | 失败 | 总耗时(s) | RPS | 平均(ms) | P50(ms) | P95(ms) | P99(ms) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 20 | 20 | 0 | 2.7612 | 7.24 | 137.92 | 129.09 | 176.34 | 224.21 |
| 5 | 50 | 50 | 0 | 1.71 | 29.24 | 166.26 | 138.24 | 308.55 | 334.45 |
| 10 | 100 | 100 | 0 | 1.6297 | 61.36 | 156.57 | 142.39 | 263.08 | 277.40 |
| 20 | 200 | 200 | 0 | 1.7846 | 112.07 | 163.61 | 154.18 | 246.27 | 299.76 |

**带鉴权重跑（2026-12-26，服务开启 `X-Internal-Token`）**：

```bash
python benchmark/bench_retrieval.py --concurrency 2 --requests 20 \
  --token "$INTERNAL_TOKEN" --json-out benchmark/results/retrieval_c2_r20_after_wiring.json
```

| 并发 | 请求数 | 成功 | 失败 | RPS | 平均(ms) | P50(ms) | P95(ms) | P99(ms) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2 | 20 | 20 | 0 | 47.06 | 41.08 | 37.95 | 61.58 | 71.86 |

> 该轮使用缓存命中后的检索路径，延迟显著低于首次冷启动表，用于验证「鉴权 + 限流 + 语义缓存」链路下接口仍然健康。

原始数据见 `results/*.json`。

## 怎么把结果写进简历

挑 1~2 个最有说服力的数字，写成「动作 + 量化结果」：

- 检索接口：**20 并发下吞吐 112 QPS，P95 延迟 246ms、P99 299ms，零错误率**。
- 性能工程：**搭建 Locust + 纯标准库双轨压测体系，参数化并发/请求数/目标地址，量化检索接口性能拐点并定位冷启动抖动**。

示例句：

> 为 RAG 知识库 AI 服务设计可复现压测方案（Locust 场景 + 零依赖并发脚本），实测检索接口 20 并发下吞吐 112 QPS、P95 246ms、P99 299ms，错误率 0%，并定位 Milvus 连接冷启动导致的首次请求延迟抖动。

> 构建参数化性能压测工具，覆盖检索 / 健康检查 / 流式问答三类场景，输出 QPS 与 P50/P95/P99 分位延迟，为服务容量评估提供数据支撑。

## 观察到的性能瓶颈

1. **冷启动抖动**：服务空闲后首批请求延迟明显偏高（P95 375ms → 热态 308ms），根因是 Milvus 连接建立与嵌入模型首次加载。生产建议启动时预热。
2. **单请求基线 ~120ms**：主要花在向量 + BM25 混合检索（Milvus 网络往返 + 嵌入计算），`fast` 模式无精排，已是该链路的下界。
3. **并发扩展性良好**：1 → 20 并发，RPS 从 7.2 线性升至 112，P95 稳定在 250~310ms，说明 FastAPI 线程池（默认 40 线程）在 20 并发下未饱和，瓶颈更可能在下游 Milvus / 嵌入服务而非 Web 框架。
4. **尾延迟可控**：20 并发下 P99 仅 299ms，未出现长尾恶化。
5. **检索 vs 问答**：`/search` 不调用 LLM，RPS 与延迟由检索链路决定；`/chat` 受 LLM 生成速度主导，吞吐会低一个数量级（本次未压测，避免消耗 token）。