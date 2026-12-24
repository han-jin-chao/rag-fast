# 工业品垂直 AI 销售服务平台（项目B）

面向工业品电商 / 售前咨询的 **多 Agent + MCP + 数据中台** 企业级平台：以电表垂直知识库为底层 RAG 底座之一，
向上提供 AI 客服、素材管理、销售考核、商品维护四类能力，并配套数据中台、MCP 注册中心与 Agent 集群治理。

> 与项目A（`meter_kb` 电表知识库）**代码独立、可分开描述**；技术同源（RAG / LangGraph / FastMCP），
> 底层能力复用，上层业务独立。简历可写成「垂直行业 AI 平台」或两个项目并列。

---

## 一、六大业务模块

| 模块 | 前端入口 | 后端包 | 核心能力 |
| --- | --- | --- | --- |
| **AI 客服** | `/customer-service` | `cs` | 人工接管（排队/接入/完成/放弃）、满意度评价、会话标签、关键词质检规则与扣分复核 |
| **数据中台** | `/data-platform` | `dw` | 指标口径管理、埋点采集与当日预聚合、日报补数、报表可视化、JSON 导出留痕 |
| **AI 素材管理** | `/material-center` | `mat` | 标签体系、资产打标签、按用户/部门/全员授权（带过期）、关键词检索、AI 文案生成 |
| **销售考核** | `/sales-assess` | `assess` | 考核周期、KPI 目标、规则引擎（阶梯提成）、多维评分加权、自动排名、红线判定、提成核算 |
| **MCP 注册中心** | `/mcp-registry` | `mcp.registry` | 多 Server 注册、协议版本与鉴权方式登记、调用日志、按服务/工具统计 |
| **Agent 集群** | `/agent-cluster` | `cluster` | 节点注册与心跳、轮询/加权随机/最少调用三种路由策略、故障回退、集群统计 |

### 多 Agent 角色

| 角色 | 说明 |
| --- | --- |
| `supervisor` | LangGraph 状态机解析任务、派发、判定返工 / 定稿（上限 3 轮强制定稿） |
| `service` | 查知识库 + 商品，回答产品 / 报价 / 交付 / 资质 |
| `material` | 生成 / 整理宣传文案、规格表、卖点 |
| `assess` | 读取销售对话，话术质检、意向打分 |
| `product` | 把技术文档参数同步进商品资料 |
| `review` | 对产出做事实 / 质量核查，未通过回炉 |

MCP 工具（`ecom_kb/mcp_server.py`，FastMCP，协议版本 `2025-06-18`）：

`query_product` · `search_material` · `list_sales_logs` · `get_sales_log` · `sync_product_spec` · `list_tools`

MCP 治理（`ecom_kb/registry.py` + `service/routers/registry.py`）：服务注册、心跳 TTL、节点注册、
路由规则、按策略派发、调用日志环形缓冲，注册表落盘 `data/registry.json`。HTTP 传输支持 Bearer 鉴权
（`MCP_AUTH_TOKEN`）。

## 二、目录结构

```
ecommerce-ai/
├── ecom_kb/                  # 核心 Python 包
│   ├── config.py             #   唯一配置中心（LLM / Milvus / MCP / 集群治理）
│   ├── llm.py                #   LLM / Embedding / Rerank
│   ├── index.py              #   Milvus 索引与入库
│   ├── retriever.py          #   检索（fast / deep）
│   ├── products.py           #   商品 / 素材 / 销售记录领域数据
│   ├── tools.py              #   本地工具 + LangChain Tool
│   ├── mcp_server.py         #   MCP Server（stdio / streamable_http + Bearer 鉴权）
│   ├── mcp_client.py         #   MCP Client（连接 / 降级 / 指标）
│   ├── registry.py           #   MCP 注册中心 + Agent 集群路由（内存 + 落盘）
│   ├── agent.py              #   单 Agent / 多 Agent 组装
│   ├── multiagent/core.py    #   Supervisor + 四业务 Agent + 评审图
│   ├── memory/               #   对话归档记忆（SQLite）
│   └── cli.py                #   命令行入口
├── service/                  # FastAPI 服务
│   ├── main.py               #   入口（端口 8002）
│   ├── app_state.py          #   全局状态（索引 / Agent / MCP / 注册登记）
│   └── routers/              #   chat / catalog / ops / registry
├── backend/                  # Java 平台后端（Spring Boot 3.2 / 8081）
│   ├── src/main/java/com/ecomai/platform/
│   │   ├── config/ security/ #   WebClient / Security / JWT
│   │   ├── service/          #   AiClient（唯一对 AI 服务的出口）
│   │   ├── chat/ kb/ agent/  #   对话 / 知识库 / 多Agent 工作室
│   │   ├── catalog/ eval/    #   商品素材 / 评测中心
│   │   ├── cs/               #   AI 客服（接管 / 满意度 / 标签 / 质检）
│   │   ├── dw/               #   数据中台（指标 / 埋点 / 日报 / 报表 / 导出）
│   │   ├── mat/              #   素材管理（标签 / 授权 / 生成 / 检索）
│   │   ├── assess/           #   销售考核（周期 / 目标 / 规则 / 评分 / 提成）
│   │   ├── mcp/registry/     #   MCP 注册中心
│   │   ├── cluster/          #   Agent 集群（节点 / 路由 / 派发）
│   │   ├── token/ config/    #   运行参数 / 额度
│   │   ├── system/ ops/      #   用户审计 / 运维监控
│   │   └── aop/              #   操作日志切面
│   └── src/main/resources/schema.sql   # 40 张表，启动幂等建表
├── front/                    # React 前端（Vite / antd 5 / ECharts / 5174）
│   ├── src/api/              #   axios 封装 + SSE 流式读取
│   ├── src/components/       #   布局 / 路由守卫
│   └── src/pages/            #   19 个页面（含六大业务模块）
├── data/docs/                # 待入库文档目录
├── Dockerfile                # AI 服务镜像
└── docker-compose.yml        # AI 服务 + Java 后端 + 前端 三容器编排
```

## 三、快速开始

```bash
# 1) 安装依赖（与项目A 同版本）
pip install -r ecommerce-ai/requirements.txt

# 2) 启动宿主中间件（Milvus / SearXNG，与项目A 共用）
docker compose -f milvus/docker-compose.yml up -d
docker compose -f meter-kb-platform/searxng/docker-compose.yml up -d

# 3) 命令行自检与问答（在 ecommerce-ai 目录下）
python -X utf8 -m ecom_kb.cli --check-milvus
python -X utf8 -m ecom_kb.cli --ask "DTZ1352 的报价和交期？"
python -X utf8 -m ecom_kb.cli --multi --ask "为 DTZ1352 生成宣传文案"

# 4) 启动 API
python -m uvicorn service.main:app --host 0.0.0.0 --port 8002
# 接口文档 http://localhost:8002/docs

# 5) Docker 部署（三容器：AI 8002 / 后端 8081 / 前端 5174）
#    需先创建数据库 ecom_ai_platform（表由后端 schema.sql 自动创建）
docker compose -f ecommerce-ai/docker-compose.yml up -d --build
# 前端 http://localhost:5174   admin / admin123
# 后端接口文档 http://localhost:8081/swagger-ui.html
```

## 四、主要接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/chat/stream` | 流式问答（`multi=true` 走多 Agent） |
| POST | `/api/catalog/product` | 按型号查商品 |
| GET | `/api/catalog/materials` | 素材列表 / 关键词检索 |
| GET | `/api/catalog/sales-logs` | 销售对话记录 |
| GET | `/api/graph` | 多 Agent 图结构 |
| GET | `/api/health` · `/api/mcp/status` | 健康与 MCP 状态 |
| POST | `/api/ingest` | 增量入库 `data/docs` |
| GET/POST | `/api/mcp/registry` | MCP 服务注册清单 / 登记 |
| GET/POST | `/api/cluster/nodes` | 集群节点列表 / 注册 |
| POST | `/api/cluster/dispatch` | 按路由策略派发任务 |

## 五、平台后端与前端

后端 `backend/`（Spring Boot 3.2.5 + Java 17 + MyBatis-Plus + SQL Server + Redis + JWT）：
- 端口 **8081**，数据库 **`ecom_ai_platform`**，40 张表由 `schema.sql` 启动时幂等创建。
- 默认管理员 **admin / admin123**（首次启动自动创建）。
- 对 AI 服务的调用统一走 `service/AiClient`（WebClient），自动注入用户身份头；SSE 用
  `bodyToFlux(ServerSentEvent<String>)` 解析，单 Agent 与多 Agent 事件结构一致透传。
- 多 Agent 调度（`ecom_kb/multiagent/core.py`）：调度轮次上限 3 轮，达到后强制走 `finalize` 定稿；
  `finalize` 节点已连 `END`，评审—返工循环可正常终止。
- 接口：`/api/auth/*`、`/api/chat/stream`、`/api/agents/*`、`/api/catalog/*`、`/api/kb/*`、
  `/api/cs/*`、`/api/dw/*`、`/api/mat/*`、`/api/assess/*`、`/api/mcp/registry/*`、
  `/api/cluster/*`、`/api/eval/*`、`/api/token/*`、`/api/config/*`、`/api/system/*`、`/api/ops/*`、`/api/stats`。
- 接口文档：`http://localhost:8081/swagger-ui.html`。

前端 `front/`（React 18 + TS + Vite + antd 5 + ECharts）：
- 端口 **5174**（nginx 容器内 80），生产镜像两阶段构建，`/api/` 反代到后端且关闭缓冲以支持 SSE。
- 19 个页面：工作台、AI 对话、AI 客服、Agent 协作、商品中心、知识库、检索、素材库、AI 素材管理、
  数据中台、销售考核、MCP 注册中心、Agent 集群、评测中心、Token 额度、运行配置、操作审计、用户管理、运维监控。

## 六、端口与中间件

- AI 服务：**8002**（项目A 为 8001）；MCP 独立部署时 **8766**（项目A 为 8765）。
- Java 后端 **8081**（项目A 为 8080）；前端 **5174**（项目A 为 5173）。
- Milvus collection：**`ecom_docs`**（项目A 为 `meter_docs`），数据完全隔离。
- 记忆后端默认 SQLite（`data/memory`），`MEMORY_BACKEND=sqlserver` 可切 SQL Server（库名 `ecom_ai_platform`）。

## 七、工程化与质量保障（简历可写）

| 能力 | 说明 | 入口 / 命令 |
| --- | --- | --- |
| 评测 | 检索指标（Recall@k/Hit@k/MRR/Precision@k）+ LLM-as-judge（正确性/忠实度/相关性）+ BLEU/ROUGE 兜底 + 报告 | `POST /api/eval/run`、`data/eval/reports/` |
| 黄金数据集 | 20 条，覆盖商品参数/价格/交期/资质/售后/素材/话术 7 组 | `data/eval/datasets/ecom_golden_v1.v1.0.json` |
| 单元测试 | **189 passed**（2026-12-24 复跑；含 products/registry/multiagent/config/retriever/catalog/eval/mcp/memory/observability/usage） | `pytest tests/` |
| 可观测 | 11 类 Prometheus 指标 + OpenTelemetry 追踪 | `GET /api/metrics`、`/api/metrics/summary` |
| 压测 | 商品查询 **1163 RPS，P95 10.6ms，P99 11.8ms**；服务端上限约 1550 RPS | `benchmark/` |
| CI | 3 条流水线（Python / 前端 / Java） | `.github/workflows/` |

**实测评测结果**（外部 LLM 额度耗尽时自动降级本地 BM25 + 抽取式回答）：

- Recall@5=0.975、Hit@5=1.0、MRR=0.892、Precision@5=0.52、ROUGE-L=0.346、BLEU-4=0.215。
- 接入可用 LLM Key 后自动切回 bge-m3 稠密检索 + LLM-as-judge。

> 已知边界：多 Agent 接口已支持 `stream=true` 事件级边产生边推（默认 `false` 与当前前端仍是回放模式，不是 token 级流式）；领域数据（商品/素材/销售）已落 SQLite `data/products.db`（启动播种 + 内存缓存 + DB 失败兜底），不是内存静态数据，但仍非真实企业数据、未与 SQL Server 业务库打通；商品查询压测采于 SQLite 落库提交之前，未重跑。
