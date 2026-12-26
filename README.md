# 智衡 KnowledgeCore · 企业级知识智能平台

面向企业核心知识资产的 **RAG + 多 Agent + 评测优化** 一体化平台：文档入库、向量检索、智能问答、
协议工具调用、对话记忆、投标文件审核、RAGAS 质量评测、Token 计量降本、运维监控全链路可视。

> 简历级亮点：LlamaIndex 检索框架 · LangChain Deep Agents（规划/文件/子代理）· LangGraph 多 Agent 编排 · FastMCP 工具协议 ·
> RAGAS 评测驱动自动优化 · Token 计量中台与配额治理 · 全链路健康监控。

---

## 〇、仓库分区：两个独立项目共存

本仓库同时承载**两个可独立描述的项目**，代码与部署互不影响，仅共用宿主中间件：

| 项目 | 目录 | 定位 | 端口 |
| --- | --- | --- | --- |
| **项目A 智衡 KnowledgeCore**（电表垂直知识库） | `meter_kb/` + `meter-kb-platform/` | 电表 / 通讯协议 / 故障 / 产线的垂直领域 RAG + Agent + 评测 | 前端 5173 · 后端 8080 · AI 8001 · MCP 8765 |
| **项目B 工业品垂直 AI 销售服务平台** | `ecommerce-ai/` | 工业品电商 / 售前：AI 客服 + 数据中台 + AI 素材管理 + 销售考核 + MCP 注册中心 + Agent 集群 | 前端 5174 · 后端 8081 · AI 8002 · MCP 8766 |

- **项目A** 是根基：电表行业知识库 RAG，主打工业文档 / 协议 / 故障问答。
- **项目B** 是上层业务应用：以「电表知识库」为底层能力底座之一，构建面向销售端的电商售前平台，
  六大模块：AI 客服（人工接管 / 满意度 / 质检）、数据中台（指标口径 / 埋点 / 报表 / 导出）、
  AI 素材管理（标签 / 授权 / 生成）、销售考核（KPI / 规则 / 评分 / 提成）、
  MCP 注册中心（多 Server 治理）、Agent 集群（心跳 / 路由 / 派发）。
- 两项目**代码独立成包**（`meter_kb` 与 `ecom_kb` 互不 import），可分别部署、分别写进简历；
  底层能力（RAG / 多 Agent / MCP）技术同源，便于合并表述为「垂直行业 AI 平台」。
- 详见 [项目B 说明](ecommerce-ai/README.md)。

---

## 一、技术栈

| 层 | 选型 |
| --- | --- |
| 前端 | React 18 + TypeScript + Ant Design 5 + ECharts 5 + Vite |
| 后端网关 | Spring Boot 3 + Spring Security + JWT + Redis + MyBatis-Plus + SQL Server |
| AI 内核 | Python 3.14 + FastAPI + LlamaIndex（VectorStoreIndex/Rerank） |
| 记忆 | LangGraph SqliteSaver 工作记忆 + 自研归档/摘要三层记忆 |
| Agent | LangChain Deep Agents 内核（规划待办 / 文件读写 / Shell / 子代理）+ LangGraph 状态图：调度 / 检索 / 撰写 / 评审 多角色协作 |
| 工具协议 | FastMCP（stdio / streamable_http 双模式；HTTP 强制 Bearer Token，工具级角色权限 + 二次确认 + 注入拦截 + 脱敏审计） |
| 评测 | RAGAS 0.4.x + BLEU/ROUGE/citation + 规则引擎优化建议 |
| 向量库 | Milvus 2.6（宿主机 `localhost:19530`，collection=`meter_docs`） |
| 知识库规模 | `data/docs/` 下 **300 篇 Markdown**（**745,888 字符**、**14 个业务目录**）；Milvus `meter_docs` **946 个子块** |
| 模型 | LLM：**LongCat-2.5**（`thinking=disabled`）；Embedding / Rerank：本地 `meter-local-embedding` 容器的 **BGE-small-zh-v1.5**（int8 ONNX、**512 维**、端口 8099，OpenAI 兼容 `/v1/embeddings` 与 `/rerank`） |
| 检索/联网 | SearXNG |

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
| 智能问答 | 前端「智能问答」 | auto（Agent）/ deep / fast 三模式流式输出，附来源引用；Agent 内核可选 Deep Agent / ReAct（配置中心） |
| 文件入库 | 文件管理 → 触发入库 | 解析→切块→向量化全链路进度可查（运维监控页） |
| 评测中心 | 评测中心 `/eval-dashboard` | RAGAS 指标仪表盘 + 规则化「一键优化」 |
| 多 Agent | 多 Agent `/agents` | 调度/检索/撰写/评审协作轨迹实时可视化 |
| 配置中心 | 配置中心 `/config`（ADMIN） | 模型 / Token / RAG / Agent 参数页面热更新 |
| Token 中台 | Token 中台 `/token` | 用量统计、配额分配、成本降档实测 |
| 运维监控 | 运维监控 `/ops` | 组件健康、告警、入库进度、总览 |

**Agent 内核**：默认使用 LangChain **Deep Agents**——相比 ReAct 流程额外内置规划待办（write_todos）、文件读写/编辑、Shell、子代理（task）等工具，配合项目自研检索/知识/记忆/SQL 工具与技能注入，适合多步、长链路的企业任务；如需轻量快速，可在「配置中心 → Agent → Agent 内核」切回 ReAct（create_agent）。环境变量 `AGENT_BACKEND=react` 亦可。

## 四点五、工程化与质量保障（简历可写）

| 能力 | 项目A | 项目B | 入口 / 命令 |
| --- | --- | --- | --- |
| 评测 | RAGAS + 离线指标 + 质量门禁 + 报告 | LLM-as-judge + 检索指标 + 报告 | 评测中心 / `POST /eval/ragas/run` |
| 黄金数据集 | **1004 条 / 10 个分组**（`meter_golden_v2` v1.0；旧 24 条 v1 仅作历史对照） | 20 条（7 分组） | `data/eval/datasets/` |
| 单元测试 | **589 passed, 3 skipped** | **189 passed** | `python -m pytest tests/ -q` |
| 可观测 | 9 类 Prometheus 指标 + OpenTelemetry | 11 类指标 + OpenTelemetry | `/metrics`、`/api/metrics` |
| 压测 | 112 QPS @20 模拟并发，P99 299ms | 1163 RPS，P99 11.8ms | `benchmark/` |
| CI | 3 条流水线（Python/前端/Java） | 3 条流水线 | `.github/workflows/` |

> 压测为**模拟并发**（本地压测客户端，不含真实 LongCat 调用），不用于衡量 LLM 吞吐。

**实测评测结果**（真实 Milvus 检索 + 真实 LongCat-2.5 生成，`degraded=false`、`llm=true`、`extractive=false`，指标口径见报告）：

- 项目A（Harness 真实批次，24 条 v2 黄金子集，`data/harness/runs/`）：
  - retrieval fast k=5：**recall@5=0.3333、MRR=0.2396**（nDCG@5=0.2635、Precision@5=0.0667，45.8 ms）；
  - retrieval deep k=15：**recall@15=0.5833、MRR=0.2259**（nDCG@15=0.3060，含本地 rerank，2035.2 ms）；
  - rag deep k=15：**citationAccuracy=0.9053、hallucinationRate=0.0947、ROUGE-L=0.1492、BLEU=0.0504**，端到端延迟 **≈6.4 s**。
- 项目A（后端评测中心真实批次，10 个分组各 8 条，共 88 条）：整体通过率 **77.27%**（68/88）；计量检定/培训与售后/数据与行业应用/通信与采集 100%，标准与合规 87.5%，产品与硬件/故障运维/选型参数 75%，质量与供应链 25%，项目管理 12.5%（低分主要是 expectedDocs 未进 top-k 的召回问题）。
- 项目A（RAGAS 分层抽样 24 条，runId `1292ca66542f4c8798523b8f4f38c284`）：通过率 **75.0%**，faithfulness **0.9025**、answer_relevancy **0.8282**、context_precision **0.6097**、context_recall **0.9495**、answer_correctness **0.6791**、引用准确率 **0.958**、幻觉率 **0.042**，门禁 **通过**（score=1.0）。
- 项目B：Recall@5=0.975、Hit@5=1.0、MRR=0.892、Precision@5=0.52、ROUGE-L=0.346。

口径说明：检索指标低于旧版 7 篇语料的 recall@5=1.0 属正常——语料从 7 篇扩到 300 篇、评测集从 24 条扩到 1004 条，且 Embedding 为本地 512 维 int8 ONNX 模型（精度低于 bge-m3）；**本次未触发降级路径**，本地 BM25 + 抽取式回答仅作为外部 API 不可用时的设计特性保留，不参与本次指标。RAGAS 指标（忠实度 / 答案相关性 / 上下文精确率 / 召回率 / 答案正确性）使用 LongCat-2.5 作 judge，全量结果以 `data/eval/reports/` 最新 run 为准。

**可视化看板**（两项目均已上线，登录后左侧「评测与质控」分组）：

- **评测指标看板**：雷达图（Recall / MRR / Precision / ROUGE / nDCG）、分组柱状图、最近 10 次趋势、逐用例明细。
- **压测看板**：QPS 随并发、P50/P95/P99、成功率、客户端进程扩展性。
- **质量门禁**：测试通过率、CI 流水线状态、评测门禁得分、失败分类。
- **Agent 轨迹**：supervisor → service / review / finalize 调用树 + 耗时 / token / 成功率。
- **可观测**：检索延迟、LLM 调用、Token、工具调用、TTFT、错误率实时看板（5 秒轮询）。
- **越权防护**：12 个工具的三级风险策略矩阵、在线校验、审批单、审计日志（`/guard`）。
- **循环防护**：六类死循环检测阈值、步骤模拟、最近告警（`/loop-guard`）。
- **RAG 质检**：意图识别 / 术语识别+人工确认 / 四层防幻觉校验 / 语料审核（`/rag-guard`）。

**Agent 安全护栏**（`meter_kb/guardrails/`、`meter_kb/loop_guard.py`、`meter_kb/rag_guard/`）：

- 越权防护：白名单 → 角色/部门 → 作用域（文件/技能/联网）→ 二次确认（审批单 10 分钟过期）→ 参数范围，五级串联；全部落审计 JSONL。
- 死循环防护：`too_many_steps / repeat_tool / repeated_args / no_progress / timeout / context_overflow` 六类信号，critical 中断并按策略 `finalize / reset_context / abort`，告警落盘 + 指标上报。
- RAG 质检：规则优先 + LLM 兜底的意图识别与改写、术语识别与人工确认、四层防幻觉（引用/句子支撑/数字/拒答）、语料质量审核。

**评测 Harness**（`meter_kb/harness/`，声明式实验配置 `harness.example.yaml`，前端页面 `/harness`）：

- 把「数据集 → 目标 → 指标 → 结果 → 报告 / 门禁」收敛为一条可复现流水线，替代一次性评测脚本。
- 插件注册中心：`metric`（Recall@K / MRR / nDCG@K / Hit@K / BLEU / ROUGE-L / 引用准确率 / 幻觉率 + Agent 的 toolCallAccuracy / toolSuccessRate / trajectorySuccess）、`target`（retrieval / rag / agent / agent-scripted，外部 API 不可用自动降级本地 BM25）、`dataset`（`meter_golden_v2` 1004 条 / 10 个分组，平台用例表 `eval_case` 已写入 1004 条；旧 `meter_golden_v1` 24 条仅作历史对照、`agent_golden_v1` 12~16 条）。
- 并发执行结果落盘 `data/harness/runs/`，支持 `compare` 对比、`gate` 回归门禁（`min / max_drop` 规则）、Markdown / JSON 报告；API `/harness/*`（写接口需 `X-Internal-Token`），CI 含 harness 冒烟步骤。
- 详见 [评测体系与报告](docs/04-评测与微调/评测体系与报告.md)（架构、内置指标/目标/数据集、CLI、扩展方式、门禁与面试可讲点）。

**文档中心**：[docs/README.md](docs/README.md) —— 全部技术文档按 5 类归档（项目概览 / 架构与设计 / RAG 与检索 / 评测与微调 / 工程与面试），含阅读路径与合并记录。

常用入口：

| 想知道 | 看哪篇 |
| --- | --- |
| 简历怎么写、还差什么 | [项目亮点与差距分析](docs/01-项目概览/项目亮点与差距分析.md) |
| 系统怎么分层、为什么选双内核 | [系统架构](docs/02-架构与设计/系统架构.md) |
| Agent 失败了 / 死循环怎么办 | [多Agent协作与容错](docs/02-架构与设计/多Agent协作与容错.md) |
| 上下文怎么压、成本怎么控 | [上下文与成本治理](docs/02-架构与设计/上下文与成本治理.md) |
| 多人同时访问会不会崩 | [并发与稳定性](docs/02-架构与设计/并发与稳定性.md) |
| 限流和配额怎么设计 | [限流与配额](docs/02-架构与设计/限流与配额.md) |
| LangGraph 的 Node/Edge 是什么 | [LangGraph节点与边](docs/02-架构与设计/LangGraph节点与边.md) |
| MCP 有没有做鉴权和权限控制 | [MCP鉴权与权限控制](docs/02-架构与设计/MCP鉴权与权限控制.md) |
| 检索参数为什么这么设 | [RAG深度解析与调优](docs/03-RAG与检索/RAG深度解析与调优.md) |
| 评测集与实测指标 | [评测体系与报告](docs/04-评测与微调/评测体系与报告.md) |
| 有没有微调过 Agent | [Agent微调落地](docs/04-评测与微调/Agent微调落地.md) |
| 线上出问题怎么查 | [问题排查手册](docs/05-工程与面试/问题排查手册.md) |
| 面经逐条对照 | [面试对照表与答案库](docs/05-工程与面试/面试对照表与答案库.md) |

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
├── meter_kb/                 # 【项目A】AI 内核（RAG / Agent / 记忆 / Token / 评测 / 多Agent）
│   ├── multiagent/           # LangGraph 多角色协作图
│   ├── token_meter/          # Token 计量、裁剪、语义缓存、配额
│   └── ragas_eval/           # RAGAS 评测 + 结果驱动优化引擎
├── meter-kb-platform/        # 【项目A】平台前后端
│   ├── ai-service/           # FastAPI（路由 + Docker）
│   ├── backend/              # Spring Boot 平台后端
│   └── front/                # React 前端（多阶段构建，产物进 Nginx）
├── ecommerce-ai/             # 【项目B】工业品垂直 AI 销售服务平台
│   ├── ecom_kb/              #   Python 包（config / agent / 多Agent / MCP / 注册中心 / 记忆）
│   ├── service/              #   FastAPI 入口与路由（端口 8002，含 MCP 治理与集群路由）
│   ├── backend/              #   Spring Boot 平台后端（端口 8081，库 ecom_ai_platform，40 张表）
│   │   └── .../platform/     #     cs / dw / mat / assess / mcp.registry / cluster 六大业务包
│   ├── front/                #   React 前端（端口 5174，nginx 反代 + SSE，19 个页面）
│   ├── data/docs/            #   商品 / 规格书文档目录
│   ├── Dockerfile
│   └── docker-compose.yml    # 独立编排，共用宿主 Milvus / SearXNG
├── docker-compose.yml        # 项目A 平台编排
├── milvus/docker-compose.yml # 向量库
└── docs/                     # 方案与设计文档
```

## 八、文档

- [评测 Harness 技术文档](《评测体系与报告》第 1 篇)
- [Token 计量与降本增效方案](docs/《上下文与成本治理》第 2 篇)
- [企业级重构与升级方案](docs/《开发问题与解决总结》第 3 篇)
- [项目落地经验](《开发问题与解决总结》第 2 篇)
- [项目亮点与待补亮点](《项目亮点与差距分析》第 2 篇)
- [代码的不足](《项目亮点与差距分析》第 3 篇)
- [开发问题与解决总结](《开发问题与解决总结》第 1 篇)
