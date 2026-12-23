# 工业品垂直 AI 销售服务平台（项目B）

面向工业品电商 / 售前咨询的 **多 Agent + MCP** 平台：以电表垂直知识库为底层 RAG 底座之一，
向上提供 AI 客服、素材自动生成、销售对话质检考核、商品维护四类能力。

> 与项目A（`meter_kb` 电表知识库）**代码独立、可分开描述**；技术同源（RAG / LangGraph / FastMCP），
> 底层能力复用，上层业务独立。简历可写成「垂直行业 AI 平台」或两个项目并列。

---

## 一、能力与角色

| 模块 | 角色 | 说明 |
| --- | --- | --- |
| AI 客服 | `service` | 查知识库 + 商品，回答产品 / 报价 / 交付 / 资质 |
| 素材管理 | `material` | 生成 / 整理宣传文案、规格表、卖点 |
| 销售考核 | `assess` | 读取销售对话，话术质检、意向打分 |
| 商品维护 | `product` | 把技术文档参数同步进商品资料 |
| 调度 | `supervisor` | LangGraph 状态机解析任务、派发、判定返工 / 定稿 |
| 评审 | `review` | 对产出做事实 / 质量核查，未通过回炉 |

MCP 工具（`ecom_kb/mcp_server.py`，FastMCP）：

`query_product` · `search_material` · `list_sales_logs` · `get_sales_log` · `sync_product_spec`

## 二、目录结构

```
ecommerce-ai/
├── ecom_kb/                  # 核心 Python 包
│   ├── config.py             #   唯一配置中心（LLM / Milvus / MCP / Agent）
│   ├── llm.py                #   LLM / Embedding / Rerank
│   ├── index.py              #   Milvus 索引与入库
│   ├── retriever.py          #   检索（fast / deep）
│   ├── products.py           #   商品 / 素材 / 销售记录领域数据
│   ├── tools.py              #   本地工具 + LangChain Tool
│   ├── mcp_server.py         #   MCP Server（stdio / streamable_http）
│   ├── mcp_client.py         #   MCP Client（连接 / 降级 / 指标）
│   ├── agent.py              #   单 Agent / 多 Agent 组装
│   ├── multiagent/core.py    #   Supervisor + 四业务 Agent + 评审图
│   ├── memory/               #   对话归档记忆（SQLite）
│   └── cli.py                #   命令行入口
├── service/                  # FastAPI 服务
│   ├── main.py               #   入口（端口 8002）
│   ├── app_state.py          #   全局状态（索引 / Agent / MCP）
│   └── routers/              #   chat / catalog / ops
├── backend/                  # Java 平台后端（Spring Boot 3.2 / 8081）
│   ├── src/main/java/com/ecomai/platform/
│   │   ├── config/           #   WebClient / Security / 配置属性
│   │   ├── security/         #   JWT 过滤器 + 登录用户上下文
│   │   ├── service/          #   AiClient（唯一对 AI 服务的出口）+ 各业务服务
│   │   ├── chat/ kb/ agent/  #   对话 / 知识库 / 多Agent 工作室
│   │   ├── catalog/ eval/    #   商品素材 / 评测中心
│   │   ├── config/ token/    #   运行参数 / 额度
│   │   ├── system/ ops/      #   用户审计 / 运维监控
│   │   └── aop/              #   操作日志切面
│   └── src/main/resources/schema.sql   # 16 张表，启动幂等建表
├── front/                    # React 前端（Vite / antd 5 / ECharts / 5174）
│   ├── src/api/              #   axios 封装 + SSE 流式读取
│   ├── src/components/       #   布局 / 路由守卫
│   └── src/pages/            #   工作台 / 对话 / 知识库 / 多Agent / 商品 / 素材 /
│                             #   评测 / 额度 / 配置 / 审计 / 用户 / 运维 共 13 页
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

## 五、平台后端与前端

后端 `backend/`（Spring Boot 3.2.5 + Java 17 + MyBatis-Plus + SQL Server + Redis + JWT）：
- 端口 **8081**，数据库 **`ecom_ai_platform`**，表由 `schema.sql` 启动时幂等创建。
- 默认管理员 **admin / admin123**（首次启动自动创建）。
- 对 AI 服务的调用统一走 `service/AiClient`（WebClient），自动注入用户身份头；SSE 用
  `bodyToFlux(ServerSentEvent<String>)` 解析，单 Agent 与多 Agent 事件结构一致透传。
- 多 Agent 调度（`ecom_kb/multiagent/core.py`）：调度轮次上限 3 轮，达到后强制走 `finalize` 定稿；
  `finalize` 节点已连 `END`，评审—返工循环可正常终止。
- 接口：`/api/auth/*`、`/api/chat/stream`、`/api/agents/*`、`/api/catalog/*`、`/api/kb/*`、
  `/api/eval/*`、`/api/token/*`、`/api/config/*`、`/api/system/*`、`/api/ops/*`、`/api/stats`。
- 接口文档：`http://localhost:8081/swagger-ui.html`。

前端 `front/`（React 18 + TS + Vite + antd 5 + ECharts）：
- 端口 **5174**（nginx 容器内 80），生产镜像两阶段构建，`/api/` 反代到后端且关闭缓冲以支持 SSE。
- 13 个页面：工作台、AI 对话、知识库、多 Agent 工作室、商品 / 素材、评测中心、Token 额度、
  运行配置、操作审计、用户管理、运维监控。

## 六、端口与中间件

- AI 服务：**8002**（项目A 为 8001）；MCP 独立部署时 **8766**（项目A 为 8765）。
- Java 后端 **8081**（项目A 为 8080）；前端 **5174**（项目A 为 5173）。
- Milvus collection：**`ecom_docs`**（项目A 为 `meter_docs`），数据完全隔离。
- 记忆后端默认 SQLite（`data/memory`），`MEMORY_BACKEND=sqlserver` 可切 SQL Server（库名 `ecom_ai_platform`）。
