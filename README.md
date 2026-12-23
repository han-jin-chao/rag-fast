# 智衡 KnowledgeCore · 企业级知识智能平台

面向企业核心知识资产的 **RAG + 多 Agent + 评测优化** 一体化平台：文档入库、向量检索、智能问答、
协议工具调用、对话记忆、投标文件审核、RAGAS 质量评测、Token 计量降本、运维监控全链路可视。

> 简历级亮点：LlamaIndex 检索框架 · LangGraph 多 Agent 编排 · FastMCP 工具协议 ·
> RAGAS 评测驱动自动优化 · Token 计量中台与配额治理 · 全链路健康监控。

---

## 一、技术栈

| 层 | 选型 |
| --- | --- |
| 前端 | React 18 + TypeScript + Ant Design 5 + ECharts 5 + Vite |
| 后端网关 | Spring Boot 3 + Spring Security + JWT + Redis + MyBatis-Plus + SQL Server |
| AI 内核 | Python 3.14 + FastAPI + LlamaIndex（VectorStoreIndex/Rerank） |
| 记忆 | LangGraph SqliteSaver 工作记忆 + 自研归档/摘要三层记忆 |
| Agent | LangGraph 状态图：调度 / 检索 / 撰写 / 评审 多角色协作 |
| 工具协议 | FastMCP（stdio / streamable_http 双模式） |
| 评测 | RAGAS 0.4.x + BLEU/ROUGE/citation + 规则引擎优化建议 |
| 向量库 | Milvus 2.6（宿主机 `localhost:19530`，collection=`meter_docs`） |
| 检索/联网 | bge-m3 Embedding、bge-reranker-v2-m3、SearXNG |

## 二、快速开始（Docker Compose）

前置：Docker Desktop。SQL Server / Milvus / SearXNG 若本机未安装，可用 Docker 快速启动（见下）。
后端 / 前端镜像在容器内完成 Maven / npm 构建（多阶段构建），**无需本地安装 JDK、Maven、Node，也无需先执行 `mvn package` / `npm run build`**。

```bash
git clone <repo-url> rag-fast
cd rag-fast

# 0) 本机没有 SQL Server 时，先用 Docker 起一个（已安装则跳过）
docker run -d --name meter-sqlserver \
  -e ACCEPT_EULA=Y -e "MSSQL_SA_PASSWORD=sa_123" \
  -p 1433:1433 hub.rat.dev/mcr.microsoft.com/mssql/server:2022-latest

# 1) 建库（只需执行一次；有 sqlcmd 用它，否则用 SSMS 执行同样 SQL）
sqlcmd -S localhost -U sa -P "sa_123" -C \
  -Q "IF DB_ID('meter_kb_platform') IS NULL CREATE DATABASE meter_kb_platform"

# 1.5) 本机没有 Milvus / SearXNG 时，用仓库内 compose 启动
docker compose -f milvus/docker-compose.yml up -d
docker compose -f meter-kb-platform/searxng/docker-compose.yml up -d

# 2) 启动 Redis（后端与 AI 服务共用）
docker compose up -d redis

# 3) 构建并启动全部服务（redis / ai-service / mcp-server / backend / front）
docker compose build
docker compose up -d

# 4) 打开页面
#    前端 http://localhost:5173   管理员 admin / admin123（登录后请立即改密）
#    后端接口文档 http://localhost:8080/swagger-ui.html
```

服务端口：前端 5173 · 后端 8080 · AI 服务 8001 · MCP 8765（均映射到宿主机）。

## 三、本地开发（可选）

```bash
# AI 内核：用 uv 管理 Python 环境（隔离 venv、并行下载、全局缓存复用，轻量快速）
uv venv --python 3.12
uv pip install -r meter-kb-platform/ai-service/requirements.txt
# 国内网络可加镜像加速：
# uv pip install --default-index https://mirrors.cloud.tencent.com/pypi/simple/ --allow-insecure-host mirrors.cloud.tencent.com -r meter-kb-platform/ai-service/requirements.txt

# 运行（Windows 用 .venv\Scripts\python，macOS/Linux 用 .venv/bin/python）
.venv\Scripts\python -X utf8 meter_kb/cli.py            # 交互式问答
.venv\Scripts\python -X utf8 -m meter_kb.token_meter.benchmark   # Token 降本基准

# 前端
cd meter-kb-platform/front && npm install && npm run dev
```

## 四、核心能力地图

| 模块 | 入口 | 说明 |
| --- | --- | --- |
| 智能问答 | 前端「智能问答」 | auto（Agent）/ deep / fast 三模式流式输出，附来源引用 |
| 文件入库 | 文件管理 → 触发入库 | 解析→切块→向量化全链路进度可查（运维监控页） |
| 评测中心 | 评测中心 `/eval-dashboard` | RAGAS 指标仪表盘 + 规则化「一键优化」 |
| 多 Agent | 多 Agent `/agents` | 调度/检索/撰写/评审协作轨迹实时可视化 |
| 配置中心 | 配置中心 `/config`（ADMIN） | 模型 / Token / RAG / Agent 参数页面热更新 |
| Token 中台 | Token 中台 `/token` | 用量统计、配额分配、成本降档实测 |
| 运维监控 | 运维监控 `/ops` | 组件健康、告警、入库进度、总览 |

## 五、安全与密钥

- 所有模型密钥集中在 [`meter_kb/config.py`](meter_kb/config.py)，并在「配置中心」页面可改（仅 ADMIN）。
- 本仓库为公开仓库，`config.py` 中的 API Key 属于示例值，**请替换为你自己的 Key 后再使用**；若沿用已推送的 Key，建议立即到服务商控制台轮换。
- `data/`、`target/`、`node_modules/` 等运行产物已在 `.gitignore` 排除，仓库不含运行数据与构建产物。
- 生产部署请务必修改：JWT 密钥、SQL Server sa 密码、管理员默认密码、config.py 中的 API Key。

## 六、测试账号

| 账号 | 密码 | 角色 |
| --- | --- | --- |
| admin | admin123 | ADMIN |
| reviewer | reviewer123 | REVIEWER（待审核文件可见） |
| user | user123 | USER（只能看已通过文件） |

## 七、目录结构

```
rag-fast/
├── meter_kb/                 # AI 内核（RAG / Agent / 记忆 / Token / 评测 / 多Agent）
│   ├── multiagent/           # LangGraph 多角色协作图
│   ├── token_meter/          # Token 计量、裁剪、语义缓存、配额
│   └── ragas_eval/           # RAGAS 评测 + 结果驱动优化引擎
├── meter-kb-platform/
│   ├── ai-service/           # FastAPI（路由 + Docker）
│   ├── backend/              # Spring Boot 平台后端
│   └── front/                # React 前端（多阶段构建，产物进 Nginx）
├── docker-compose.yml        # 平台编排
├── milvus/docker-compose.yml # 向量库
└── docs/                     # 方案与设计文档
```

## 八、文档

- [Token 计量与降本增效方案](docs/Token计量与降本增效方案.md)
- [企业级重构与升级方案](docs/企业级重构与升级方案.md)
- [项目落地经验](项目落地经验-智衡企业知识中枢.md)
- [项目亮点与待补亮点](项目亮点与待补亮点.md)
- [代码的不足](代码的不足.md)
- [开发问题与解决总结](开发问题与解决总结.md)
