# 性能压测方案（benchmark/）

针对项目B 工业品 AI 销售平台（FastAPI，`http://localhost:8002`）的可复现压测工具与实测数据。

- 目标：产出可写进简历的量化性能数据（QPS / P50 / P95 / P99 / 并发承载）。
- 原则：**只做新增**，不改动 `service/`、`ecom_kb/`、`tests/`、`eval/`、`observability/`、`.github/`。
- 安全：仅压纯内存接口（商品查询、素材检索、健康检查）；`/api/chat/stream` 消耗 LLM token，默认不压。

## 目录

```
benchmark/
├── locustfile.py            # Locust 场景（可选，需 pip install locust）
├── bench_api.py             # 纯标准库并发压测脚本（零第三方依赖）
├── payloads/                # POST 请求体（Windows 下推荐用文件传参）
│   ├── product_dtz1352.json
│   └── material_dtz1352.json
├── results/                 # 实测结果（JSON + Markdown）
│   ├── RESULTS.md           # 人类可读报告
│   ├── summary.json         # 全部结果汇总
│   └── *.json               # 单次压测原始结果
└── README.md
```

## 接口契约（实测确认）

| 接口 | 实际方法 | 说明 |
|---|---|---|
| `/api/health` | GET | 健康检查，纯内存 |
| `/api/catalog/product` | **POST** | body `{"model":"DTZ1352"}`；**GET 返回 405** |
| `/api/catalog/materials` | GET / POST | GET 忽略 `keyword`（列出全部）；POST 支持 `{"keyword":...}` 过滤 |
| `/api/chat/stream` | POST (SSE) | 流式问答，消耗 LLM token，压测权重 0 / 跳过 |
| `/api/eval/run` | — | 评测接口，其他 agent 在写，**不要压** |

> 注意：任务原描述中的 `GET /api/catalog/product?model=...` 与真实实现不符（真实为 POST）。本方案按真实契约执行，避免压到 405。

## 一、bench_api.py（纯标准库，零依赖）

仅用标准库 `http.client`（keep-alive 长连接）+ `concurrent.futures.ThreadPoolExecutor`。
每个并发 worker 复用一条 TCP 连接，避免「每请求新建连接」导致的临时端口耗尽（Windows `WinError 10048`）与连接建立开销，从而更贴近服务端真实吞吐。

### 运行

```bash
# 商品查询（POST + JSON body；Windows 用 --json-file 避免引号被吞）
python benchmark/bench_api.py --concurrency 10 --requests 200 \
    --path /api/catalog/product --method POST \
    --json-file benchmark/payloads/product_dtz1352.json

# 素材检索（GET，可带查询串）
python benchmark/bench_api.py --concurrency 40 --requests 5000 \
    --path "/api/catalog/materials?keyword=DTZ1352"

# 健康检查
python benchmark/bench_api.py --concurrency 40 --requests 5000 --path /api/health

# 结果落盘
python benchmark/bench_api.py --concurrency 20 --requests 5000 \
    --path /api/catalog/product --method POST \
    --json-file benchmark/payloads/product_dtz1352.json \
    --output benchmark/results/product_c20_r5000.json
```

服务地址默认 `http://localhost:8002`，可用 `--url` 或环境变量 `BENCH_HOST` 覆盖。

### 参数表

| 参数 | 默认值 | 说明 |
|---|---|---|
| `--url` | `http://localhost:8002`（或 `BENCH_HOST`） | 服务根地址 |
| `--path` | `/api/health` | 请求路径（可含查询串） |
| `--method` | 有 body 时 `POST`，否则 `GET` | HTTP 方法 |
| `--json` | 无 | 内联 JSON 请求体（Windows PowerShell 会吞双引号，慎用） |
| `--json-file` | 无 | 从文件读取 JSON 请求体（**Windows 推荐**） |
| `--concurrency` | `10` | 并发连接数 |
| `--requests` | `200` | 总请求数 |
| `--timeout` | `10.0` | 单请求超时（秒） |
| `--warmup` | `0` | 预热请求数（不计入统计，建议 20~50） |
| `--header` | 无 | 附加请求头，可多次，如 `--header "X-Token: abc"` |
| `--output` | 无 | 结果写入的 JSON 文件路径 |

输出字段：总请求 / 成功 / 失败 / 成功率 / 总耗时 / RPS / 平均延迟 / P50 / P95 / P99 / min / max / 错误分布。
退出码：失败数为 0 → 0，否则 1（便于 CI 判定）。

## 二、locustfile.py（可选，分布式/图形化场景）

需先安装：`pip install locust`。

```bash
# headless：10 用户、每秒孵化 5、运行 60 秒
locust -f benchmark/locustfile.py --headless -u 10 -r 5 -t 60s

# 指定目标
set LOCUST_HOST=http://localhost:8002      # Windows
export LOCUST_HOST=http://localhost:8002   # Linux/macOS
```

| 用户类 | 权重 | 行为 | 备注 |
|---|---:|---|---|
| `ProductUser` | 5 | POST `/api/catalog/product` | 纯内存，安全 |
| `MaterialUser` | 3 | GET `/api/catalog/materials?keyword=DTZ1352` | 纯内存，安全 |
| `HealthUser` | 1 | GET `/api/health` | 纯内存，安全 |
| `ChatUser` | **0** | POST `/api/chat/stream` (SSE) | **消耗 LLM token，默认不参与**；需压测时把 weight 改 >0 |

## 三、实测结果

完整数据见 [`results/RESULTS.md`](results/RESULTS.md) 与 [`results/summary.json`](results/summary.json)。
环境：容器 `ecom-ai-service`（`python -m uvicorn service.main:app`，**单 worker**，8 vCPU），同机 Windows 压测。

**要求验证命令**（`--concurrency 10 --requests 200`，商品查询，纯内存）：

| RPS | P50 | P95 | P99 | 成功率 |
|---:|---:|---:|---:|---:|
| **1163.31** | 8.08 ms | 10.62 ms | 11.84 ms | 100% |

**商品查询 POST 并发梯度**：

| 并发 | RPS | P50(ms) | P95(ms) | P99(ms) |
|---:|---:|---:|---:|---:|
| 1 | 780.82 | 1.25 | 1.55 | 1.87 |
| 10 | 1160.11 | 8.19 | 10.58 | 12.00 |
| **20** | **1246.72** | 15.79 | 19.46 | 21.30 |
| 40 | 1219.24 | 30.75 | 39.19 | 126.71 |
| 100 | 1197.25 | 75.53 | 182.02 | 220.65 |
| 200 | 1214.24 | 151.91 | 255.40 | 264.43 |

**素材检索 / 健康检查**：并发 40 时均约 **1340~1360 RPS**，P95 ≈ 35 ms，100% 成功。

## 四、简历写法（可直接引用）

> 为工业品 AI 销售平台搭建零依赖性能压测方案（Python 标准库 `http.client` 长连接 + 线程池），对商品查询 / 素材检索 / 健康检查接口做并发压测：单进程 FastAPI 服务在 8 vCPU 下测得**峰值约 1250 QPS（服务端上限约 1550 QPS）、100% 成功率**，10 并发下 **P95 10.6ms / P99 11.8ms**；通过多进程扩展实验定位瓶颈为单 worker + GIL（4 客户端进程聚合 QPS 不再增长），给出 `uvicorn --workers` 多进程扩展方案。

（数字以本机实测为准；换环境请重跑并替换。）

## 五、瓶颈分析

1. **吞吐天花板**：单进程压测下商品 / 素材 / 健康检查三接口均落在 **1200~1360 RPS**，表现一致 → 瓶颈在**框架/进程模型**，不是业务逻辑。
2. **服务端上限 ≈ 1550 RPS**：用 1/2/4 个客户端进程并行压测，聚合 RPS 分别为 1247 / 1527 / 1551——4 进程不再增长，说明服务端封顶约 1550 RPS。
3. **客户端也是共限因素**：单个 Python 客户端进程受 GIL 限制只能压到约 1250 RPS，需 2+ 进程才能逼近服务端上限。
4. **根因**：单 worker uvicorn（单进程、单 GIL），同步 `def` 处理器跑在 anyio 线程池。容器有 8 vCPU，但 Python 仅约 1 核有效并行。
5. **延迟随并发线性上升**（Little 定律 L=λW）：c10→8.6ms、c20→16ms、c40→33ms、c100→83ms、c200→162ms；吞吐在 c≈20 饱和，之后只增加排队延迟。
6. **最优并发区间 10~20**：RPS 接近峰值且 P95 < 20ms。
7. **扩展手段**：`uvicorn --workers N`（或 gunicorn + uvicorn worker）多进程横向扩展可近线性提升；或将同步处理器改为 `async def` 降低线程池调度开销。

## 六、注意事项

- **不要用 GET 打 `/api/catalog/product`**（返回 405）。请用 `--method POST --json-file ...`。
- Windows PowerShell 传内联 JSON 会吞双引号导致 422，**统一用 `--json-file`**。
- 压测前建议 `--warmup 20~50`，让连接与进程进入稳态。
- 压测前如刚跑过大量短连接测试，可能触发 Windows 临时端口 `TIME_WAIT` 耗尽（`WinError 10048`）；本脚本用长连接可规避，若仍遇到请等待约 1~4 分钟。
- 不要压 `/api/chat/stream`（烧 token）与 `/api/eval/run`（其他 agent 在写）。