# rag-fast 项目规则（Trae 智能体必读）

> 本文件每次会话自动注入。规则冲突时，以本文件为准；本文件未覆盖的，参考 `README.md` 与 `docs/`。
> 项目根：`E:\韩锦超\工作任务\rag-fast`

---

## 一、强制约束（不可协商）

### 1.1 多 Agent：按任务分级、有界扇出

**数量由任务决定，不固定**。依据：AWS Agentic AI Lens 建议有界扇出 5–10；Anthropic 实测多 agent 比等价单 agent 多耗 3–10× token 且常更慢；Claude Code 默认并发 20 是上限而非目标。

- `n = clamp(ceil(独立文件数 ÷ 5), 1, CAP)`
- `CAP`：只读全仓分析 = **20**；写代码类改动 = **10**。
- 单模块且独立文件 **< 8** → `n = 1`：主 agent 直接做，回复首行写 `[偏离] 未跑多 agent：<原因>` 留痕。
- `n > 5` 时按波次执行（宿主单批并发上限 5）：`n ≤ 10` → 2 波 × 5；`n > 10` → 4 波 × 5。波内并行、波间顺序。

| 任务分级 | 独立文件数 | 独立模块数 | n | 波次 |
| --- | --- | --- | --- | --- |
| 单点修改（主 agent） | 1–4 | 1 | **1** | — |
| 小改 | 5–7 | 1 | 2 | 1 波 |
| 中改 | 8–24 | 1–3 | 3–5 | 1 波 |
| 大改（写代码） | 25–50 | 4–5 | 5–10 | 2 波 |
| 全仓只读分析 | ≥51 | ≥6 | ≤20 | 4 波 |

### 1.2 多 Agent 协作规范（orchestrator-subagent）

- **单一响应原则**：只有主 agent 与用户对话；子 agent 是研究员，不直接回复用户。
- **子 agent 契约**：派发时必须给「目标 + 输出格式 + 工具/来源指引 + 停止条件」；回收时必须含 `status`（done/partial/blocked）+ `result` + `证据（文件:行号）`。
- **模式选择**：短聚焦子任务 → orchestrator-subagent；质量关键 → generator-verifier；独立长切片 → 持久 worker。
- **切片规则**：按「目录 / 文件所有权」切分，禁止两个 agent 写同一文件；共享文件由主 agent 统一接线。
- **禁止凑数**：不得为凑数复制同一目录或补空切片。

### 1.3 其他硬约束

- 结论必须带证据：`文件:行号`。不确定的写"未验证"，不编造。
- 外部依赖不可用时，**显式声明降级口径**，不得把降级结果说成真实结果。
- 不打印、不回显密钥（`api_key` / `password` / `token`）。
- 不改 `e:\韩锦超\面试知识库`、`e:\韩锦超\工作记录`、`e:\韩锦超\简历` 下的事实源。

---

## 二、技能（Skills）规则

### 2.1 位置与结构

```
.agents/skills/<技能名>/
├── SKILL.md          # 唯一入口（frontmatter + 正文）
├── scripts/          # 可选：确定性逻辑
├── references/       # 可选：按需加载的细节
└── evals/evals.json  # 触发测试用例（≥8 条）
```

`.agents/skills/` 是 **Agent Skills 开放标准**目录，Trae / Cursor / Copilot / Codex 通用。`name` 必须与目录名一致，`description` ≤1024 字。

### 2.2 调用优先级

1. 用户显式点名 / 输入 `/<技能名>` → 直接用；
2. 任务命中描述里的「适用」→ 主动用；
3. 技能与用户指令冲突 → 以用户指令为准，并说明偏离。

### 2.3 执行回执

技能被调用时，回复第一行必须是 `[skill:<技能名> v<version>]`。

### 2.4 技能索引（27 个）

| 技能 | 什么时候用 | 入口 |
| --- | --- | --- |
| `方案规划` | 复杂改动前先出方案 | 纯文档 |
| `代码解释` | 看不懂代码 / 讲调用链 | 纯文档 |
| `代码评审` | 评审改动 / 提 PR 前 | 纯文档 |
| `代码优化` | 重构 / 性能 / 可读性建议 | 纯文档 |
| `单元测试` | 写 / 补 / 跑单测 | 纯文档 |
| `错误排查` | 报错 / stack trace / 日志 | 纯文档 |
| `安全审查` | 漏洞扫描 / 越权 / 密钥 | 纯文档 |
| `提交信息` | 生成 commit message | 纯文档 |
| `React 最佳实践` | React/Next.js 性能优化 | 纯文档 |
| `React 组合模式` | 组件 API / 布尔 prop 重构 | 纯文档 |
| `React Native 技能` | RN/Expo 性能与架构 | 纯文档 |
| `SEO 审计` | 网站 SEO 诊断 | 纯文档 |
| `移动端设计` | iOS/Android 屏幕设计 | 纯文档 |
| `Remotion 最佳实践` | React 程序化视频 | 纯文档 |
| `HyperFrames` | HTML 转 MP4 视频创作 | 纯文档 |
| `HyperFrames 命令行` | hyperframes lint/preview/render | 纯文档 |
| `HyperFrames 注册表` | 视频模板 / 预设检索 | 纯文档 |
| `媒体素材` | 配乐 / 配音 / 音效 / 素材 | 纯文档 |
| `拷问我` | 苏格拉底式压力测试方案 | 纯文档 |
| `文档拷问` | 带代码库的架构评审 | 纯文档 |
| `Reddit 自动化` | Reddit 找客户 / 写回复 | 纯文档 |
| `技能发现` | 查找 / 安装技能 | 纯文档 |
| `提交前自检` | 跑门禁 / 准备 commit | 纯文档 |
| `环境体检` | 起服务 / 连不上 | 纯文档 |
| `全仓扫描` | 影响面 / 多模块分析（多 agent） | 纯文档 |
| `评测执行` | RAG 评测 / 回归 / 质量门禁 | 纯文档 |
| `入库排障` | 入库失败 / 搜不到 | 纯文档 |

> 本表是**路由索引**；各技能的适用 / 不适用 / 触发词以对应 `SKILL.md` frontmatter 的 `description` 为准（**单一事实源**）。

### 2.5 维护

```bash
python .agents/skills/_doctor/skill_doctor.py     # 结构体检：命名/描述/章节/evals
python .agents/skills/_doctor/trigger_probe.py    # 触发召回与误触发（静态近似）
```

改完技能必须跑前两条，`skill_doctor` 必须 0 error。

### 2.6 技能编写检查清单

- **描述**：第三人称、≤1024 字，含「做什么」+「何时用」+ 触发词 + 负向边界。
- **口语变体**：触发词必须覆盖口语 / 简写说法（传 / 弄 / 搞 / 整 / 看下 / 有没有 / 是不是 / 咋 / 啥 / 跑下 / 查下），不能只写标准说法——用户不会按文档措辞提问。
- **意图同义词**：触发词必须覆盖用户真实意图的同义词（审计 / 诊断 / 改进 / 优化点 / 短板 / 不足 / 哪里不好 / 体检），不能只写技能名本身。
- **单一职责**：一个技能只做一件事。
- **结构**：`SKILL.md` ≤500 行；细节拆 `references/`；`scripts/` 放确定性逻辑。
- **步骤**：指令式、可执行。
- **失败策略**：每个技能有「失败处理」表。
- **Gotchas**：踩过的坑写进「已知坑」。
- **评测驱动**：新增规则对应 `evals` 正 / 负例。
- **少而精**：低调用率的技能应删除。

---

## 三、工程约定

### 3.1 双项目边界

| 项目 | 目录 | 端口 | 容器前缀 | 库 / collection |
| --- | --- | --- | --- | --- |
| A 智衡 KnowledgeCore | `meter_kb/` + `meter-kb-platform/` | 5173 / 8080 / 8001 / 8765 | `meter-*`（SQL Server 例外 `ragfast-sqlserver`） | `meter_kb_platform` / `meter_docs` |
| B 工业品 AI 销售 | `ecommerce-ai/` | 5174 / 8081 / 8002 / 8766 | `ecom-*` | `ecom_ai_platform` / `ecom_docs` |

两项目代码互不 import。

### 3.2 后端（Spring Boot）

- 实体继承 `BaseEntity`；返回体统一 `Result<T>`；写操作加 `@OperationLog`；权限用 `LoginUser.requireAdmin()`。
- Mapper 无 XML；分页用 `Page<>` + `selectPage`；**MSSQL 禁 `LIMIT`**。
- `toVo` 用 `HashMap`（`Map.of` 不允许 null）。
- `schema.sql` 三段幂等：`IF OBJECT_ID` / `IF COL_LENGTH` / `IF NOT EXISTS`。
- 文本列显式长度：`NVARCHAR(n)` / `NVARCHAR(MAX)`。

### 3.3 前端（React + antd 5）

- 新增页面 4 处接线：`api/index.ts` → `pages/Xxx.tsx` → `App.tsx` → `AppLayout.tsx`。
- 走 `/api`（8080）用 `request.ts` 的 `http`；走 `/ai`（8001）用独立 axios 实例。
- 硬门禁 `tsc --noEmit`（strict）：回调参数显式类型、不用 `any`、antd v5 用 `open` 不用 `visible`。
- ECharts 统一 `echarts-for-react` + `import type { EChartsOption }` + `notMerge`。

### 3.4 Python（AI 内核）

- 新增 Agent 工具同步 6 处：`tools.py` 白名单 + `_check_params` + `@tool`、`guardrails/policy.py`、`guardrails/scope.py`、`mcp_server.py`、`mcp_client.py`。
- **MCP 工具必须过鉴权闸门**：`mcp_server.py` 每个 `@mcp.tool()` 开头调 `_authorize(tool, args)`。
- FastMCP 参数名不能以 `_` 开头。
- 配置段新增同步：`config.py` + `CONFIG_SCHEMA` + `_RUNTIME_SECTIONS` + `apply_runtime_config` + `effective_config` + `routers/config.py` PUT 模型。
- 脚本统一：argparse、退出码 0/1/2、stdout 末行给产物绝对路径。

### 3.5 构建与运行（本机无 mvn / node）

```bash
docker compose build backend      # 后端（容器内 mvn）
docker compose build front        # 前端（容器内 npm ci + tsc + vite）
docker compose up -d              # 平台 A
docker compose -f ecommerce-ai/docker-compose.yml up -d   # 平台 B
```

质量门禁：`python -m ruff check --no-cache --select E9,F63,F7,F82 .` / `python -m pytest tests/ -q` / `cd meter-kb-platform/front && npm run build`。

---

## 四、Docker / 环境已知坑

1. bind mount 前目录必须在 Docker 共享白名单，否则卡死 `Container Creating`。
2. SA 密码以 compose 为准：`Sa_12345`。
3. `ai-service` 要求 `data/docs` 非空。
4. Docker Desktop 用计划任务启动：`schtasks /run /tn DockerDesktopStart`。
5. 镜像拉取加 `docker.m.daocloud.io/` 前缀后 retag。
6. Milvus 启动顺序：etcd → minio → standalone；等 `9091/healthz` 返 200。
7. 可选服务：`meter-local-embedding`(8099)、`meter-webhook-echo`(8899)。
8. 改 `meter_kb/` 下非 config 的 .py 必须 `docker compose build ai-service mcp-server` 再 `up -d`；只 `up -d` 不会因源码变化重建，要加 `--force-recreate`。
9. `docker compose exec` 进 `ai-service` 后先 `sys.path.insert(0, "/app")`。
10. `data/` 在 `.gitignore` 内（第 13 行）：评测集修正产物（`meter_golden_v2_clean`）、`data/harness/runs/*`、门禁 JSON 都不入库；换机器先跑 `python scripts/fix_eval_labels.py` 重建数据集，评测结果需重跑。
11. 容器内批量跑检索：单进程建多个 `as_retriever` 或一次循环 200+ 条会被 OOM kill（exec 退出码 137，容器状态仍 `Up`、`OOMKilled=false`）；每批 ≤100 条、单进程单 retriever，样本 id 先落盘再分批。
12. Git Bash 下 `docker exec <c> ls /app` 会被 MSYS 改写成 `C:/Program Files/Git/app`；用 `docker exec <c> sh -c 'ls /app'`。
13. **PDF 版面解析依赖系统图形库**：`opencv-python`（RapidOCR / pymupdf4llm 的导入链都要 `cv2`）需要 `libgl1 libglib2.0-0 libsm6 libxext6 libxrender1 libxcb1`，已在 `ai-service/Dockerfile` 装好。缺 `libxcb.so.1` 时 `import cv2` 抛 ImportError，表现为「扫描页 OCR 为空、PDF 表格降级成纯文本」，**且不报错**。自检：`docker exec meter-ai-service python -c "import cv2"`。
14. 容器内跑 pytest 全量会被 OOM kill（宿主内存紧张时 exec 退出码 137，`OOMKilled=false`）；单测在宿主机跑，容器内只做定向端到端验证。
15. `pymupdf4llm` 在 RapidOCR 可用时**会自己 OCR** 无文字层的页（日志 `Using RapidOCR for OCR processing`），扫描页文字因此已进正文；自有 OCR 附录靠二元组覆盖率去重，避免同一段文字进两次索引。

---

## 五、当前已知问题

- 工作区长期有其他会话的未提交改动；提交时只 `git add` 自己的文件，禁止 `git add -A`。
- 单测基线：`python -m pytest tests/ -q` → **888 passed, 3 skipped**（2026-12-27，宿主机；容器内跑全量会被 OOM kill，见四.11）。
- MCP 鉴权默认值仅供开发；生产必须用环境变量覆盖。
- QUOTA 是死配置：`CONFIG_SCHEMA` 漏 `redis_url`，PUT 白名单只收 7 段。
- 文档数字漂移：硬编码 `文件:行号` 需按实测校验（`meter_kb/memory.py`、`meter_kb/constants.py` 已不存在）。
- ~~`meter_kb/agent.py:172` 有 `F821 Undefined name Any`。~~ 已不复现（2026-12-27 `ruff --select F821 meter_kb/agent.py` 通过）。
- 明文密钥 10 处；`effective_config()` 会把 `api_key` 回传管理员。

---

## 六、沟通偏好

- **量化**：结论带真实可复现数字，注明来源文件。
- **可视化**：评测 / 压测 / 监控结果要有看板。
- **诚实标注**：降级路径、未完成项、外部依赖阻塞如实说明。
- **简洁**：先说结论，再说证据。
