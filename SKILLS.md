# SKILLS.md · 电表知识库企业技能清单与治理手册

> 适用项目：项目 A「智衡 KnowledgeCore」电表垂直知识库 RAG 平台
> 代码根目录：`meter_kb/skills/`
> 事实边界：本文所有字段名、路径、接口均来自当前代码；如与实现不一致，**以代码为准**，并在文中标注对应文件。

---

## 一、技能体系总览

### 1.1 为什么在「工具」之外还要有「技能」

平台已经有 12 个 Agent 工具（检索、协议校验、误差计算、联网等），为什么还要单独做一层 Skill？

因为工具解决的是**能力原子**问题，技能解决的是**专家作业流程**问题：

| 层次 | 回答的问题 | 例子 | 维护者 |
| --- | --- | --- | --- |
| 工具（Tool） | 「能不能做这件事」 | `calc_meter_error` 算相对误差、`check_protocol_frame` 校验报文 | 研发 |
| 技能（Skill） | 「这件事应该怎么做、先做什么后做什么、输出成什么样、谁有权做」 | 检定分析：先复核数据 → 算误差 → 按准确度等级判定 → 分析超差原因 → 给复检建议 | 业务专家 + 研发 |
| 路由（Routing） | 「什么时候该用它」 | 用户说「Err-52 怎么排查」→ 命中 `fault_diagnosis` | 研发 |

一个技能本质上是**一份可版本化、可校验、可治理、可审计的 Markdown 制品**：

```
SKILL.md = YAML frontmatter（契约与治理）
         + Markdown 正文（提示词 SOP）
```

这样做的直接收益：

1. **业务专家可维护**：改判断口径、改输出模板，只改 Markdown，不动 Python。
2. **契约可校验**：`schema.py` 在加载时校验必填字段、版本号、日期、权限结构，非法技能不会污染注册表。
3. **运行时可治理**：权限、有效期、人工确认、工具白名单、降级策略都写在清单里，而不是散落在代码 if 中。
4. **可灰度、可回滚**：`registry.set_status()` 支持 `active/draft/deprecated/disabled`，状态覆盖落盘，热加载生效。
5. **可追溯**：每次授权、确认、运行、降级都写 `data/skills/skill_audit.jsonl`。

### 1.2 目录结构与职责

```text
meter_kb/skills/
├── __init__.py          # 对外导出 Principal / registry / 异常等
├── access.py            # Principal(actor, role, department, is_admin) 与身份透传
├── schema.py            # Skill dataclass、YAML frontmatter 解析与清单校验
├── registry.py          # 目录扫描、热加载、启停、触发词匹配、审计日志
├── runtime.py           # 输入校验、知识库上下文、消息构建、鉴权/确认、流式执行
├── governance.py        # 权限 / 有效期 / 人工确认 / 降级策略
├── bid_review/          # 投标文件合规审核
│   └── SKILL.md
├── calibration_analysis/# 电表检定与误差分析
│   └── SKILL.md
├── fault_diagnosis/     # 电表故障排查
│   └── SKILL.md
└── meter_selection/     # 电表选型推荐
    └── SKILL.md
```

运行时落盘（相对仓库根目录）：

| 文件 | 作用 | 写入方 |
| --- | --- | --- |
| `data/skills/skill_state.json` | 技能状态覆盖（管理员启停后的状态） | `registry.set_status()` |
| `data/skills/skill_audit.jsonl` | 技能审计（append-only JSONL） | `registry.audit()` |

> `SKILL.md` 是技能定义的**唯一事实来源**；`skill_state.json` 只覆盖状态，不复制正文。

### 1.3 技能概览表

| 技能 ID | 名称 | 分类 | 状态 | 需人工确认 | 允许角色 | 核心用途 |
| --- | --- | --- | --- | --- | --- | --- |
| `bid_review` | 投标文件合规审核 | `bidding` | active | **是**（REVIEWER / ADMIN） | 登录用户（`roles: []`） | 审核招标/投标/技术规范书，输出逐条合规核查、偏离风险与补充材料清单 |
| `calibration_analysis` | 电表检定与误差分析 | `metrology` | active | **是**（REVIEWER / ADMIN） | USER / REVIEWER / ADMIN | 检定数据误差计算、合格判定、超差原因分析与整改建议 |
| `fault_diagnosis` | 电表故障排查 | `ops` | active | 否 | 登录用户（`roles: []`） | 针对报警、Err-xx、黑屏、不计量、抄表失败等给出排查步骤与处理建议 |
| `meter_selection` | 电表选型推荐 | `presales` | active | 否 | 登录用户（`roles: []`） | 按场景、电压电流、精度、通信与费控需求筛选对比型号并给出建议 |

> `permissions.roles: []` 且 `permissions.departments: []` 表示**所有登录用户可用**，不是「无人可用」；`can_use()` 中对空列表显式放行。详见 `governance.py`。

### 1.4 状态与生命周期

合法状态定义在 `schema.py`：

```python
VALID_STATUS = ("active", "draft", "deprecated", "disabled")
```

```text
        ┌─────────┐   管理员激活    ┌────────┐
        │  draft  │ ─────────────▶ │ active │
        └─────────┘                └────────┘
             │                          │
             │ 直接停用                  │ 下线 / 换版
             ▼                          ▼
        ┌────────────┐            ┌────────────┐
        │  disabled  │            │ deprecated │
        └────────────┘            └────────────┘
```

- **active**：可被路由命中、可被技能中心运行。
- **draft**：仅登记，不参与匹配与运行（`run_skill_stream` 会拒绝非 active）。
- **deprecated**：保留定义与审计，不参与匹配；用于「新版本已上线、旧版本仅留档」。
- **disabled**：临时停用（如知识库变更导致结论不可靠），随时可恢复。

状态覆盖持久化在 `data/skills/skill_state.json`，`registry.reload()` 时重新套用；因此**改 SKILL.md 的 status 字段不足以覆盖运维启停**，生产应以 `/skills/{id}/status` 为准。

---

## 二、四个技能详述

> 调用方式统一说明：
>
> 1. **前端「技能中心」**：选择技能 → 填写输入 →（高风险技能需勾选确认）→ 浏览器消费 SSE 流。
> 2. **Agent 工具**：`list_skills` 列出可用技能，`load_skill(skill_id=...)` 读取完整操作规范；需人工确认的技能只会返回「请前往技能中心」的提示，不会自动执行。
> 3. **HTTP API**：`POST /skills/{skill_id}/run`，SSE 返回；高风险技能需 `confirmed=true`。
>
> 三个入口最终都收敛到 `runtime.run_skill_stream()`，保证鉴权、确认、审计、降级行为一致。

### 2.1 `bid_review` · 投标文件合规审核

#### 功能说明

面向电表行业投标场景，审核招标文件、投标文件、技术规范书，输出：

- 整体合规结论与是否建议投标；
- 关键技术要求提取；
- 逐条合规核查（满足 / 部分满足 / 不满足 / 需澄清 / 资料缺失）；
- 高风险与缺失项清单；
- 需补充或人工确认的材料。

提示词内置电表行业标准语境：`GB/T 17215` 系列、`JJG 596`、`DL/T 645`、`DL/T 698.45`。

#### 调用方式

| 入口 | 路径 |
| --- | --- |
| 前端 | 「投标合规审核」菜单上传文件 → 勾选确认 → 运行 |
| Agent 工具 | `load_skill(skill_id="bid_review")`；普通对话命中投标意图时，路由层会因「需人工确认」直接引导到该菜单，不会自动跑 |
| API | `POST /skills/bid_review/run`，body 含 `inputs.document_text` 与 `confirmed=true` |

> 投标审核还有一条**独立的结构化流程**（`meter-kb-platform/ai-service/routers/bid_review.py` 的 `POST /review/bid`，以及 `services/routing.py` 中的 `review_stream`）。技能清单是它的规范与治理壳；两条路径的提示词口径需保持一致，改口径时两处都要看。

#### 使用场景

- 投标前技术偏离自查，避免「废标项」漏看；
- 技术规范书响应性核查，逐条标注「满足 / 需澄清 / 资料缺失」；
- 报价前风险清单，把「不确定项」显式留给人工确认。

#### 输入参数表

| 参数名 | 标签 | 必填 | max_chars | 说明 |
| --- | --- | --- | --- | --- |
| `document_text` | 待审核文件正文 | 是 | 24000（`limits.max_input_chars`） | 招标/投标/技术规范书正文；超长会截断并追加提示 |
| `requirements` | 补充审核要求 | 否 | 24000 | 例如「重点看计量精度与通信协议」 |

#### 输出说明

固定五段式 Markdown：

1. **审核结论**（2~4 句：整体合规性、主要风险、是否建议投标/修改后投标）
2. **关键技术要求提取**（表格：序号 | 条款/要求 | 类别）
3. **逐条合规核查**（表格：序号 | 要求 | 核查结果 | 依据或说明 | 风险等级 | 修改/澄清建议）
4. **高风险与缺失项清单**（按风险从高到低）
5. **需补充或人工确认的材料**

#### 治理约束

| 维度 | 配置 | 运行时效果 |
| --- | --- | --- |
| 角色 | `roles: []` / `departments: []` | 所有登录用户可用 |
| 有效期 | `valid_from: 2026-01-01`，`valid_until: ""` | 长期有效 |
| 人工确认 | `required: true`，`approver_roles: [REVIEWER, ADMIN]` | 必须 `confirmed=true` 且确认人角色匹配 |
| 工具白名单 | `search_meter_kb`、`list_related_files`、`compare_documents` | 只绑定这 3 个工具 |
| 检索 | `enabled: true`，`mode: fast`，`max_context_chars: 6000` | 先查知识库，片段截断到 6000 字 |
| 模型 | `temperature: 0.1` | 低随机性，利于稳定模板输出 |
| 降级 | `strategy: message` | 失败时返回预设话术，不伪造报告 |

#### 实现要点

- **不允许编造条款号/限值**：提示词明确要求「无法确认时标注『需核对标准原文 / 人工确认』」。
- **引用可溯源**：知识库有依据时用 `[来源:文件名]` 标注。
- **输入契约**：`validate_inputs()` 做必填校验与长度截断，截断会追加「原长 N 字」提示，便于用户判断是否被截。
- **强制人工确认**：`require_confirmation()` 在运行时校验 `confirmed` 与 `can_approve()`；路由层 `registry.match(..., for_route=True)` 也会跳过需确认的技能，避免普通聊天里被自动触发。

---

### 2.2 `calibration_analysis` · 电表检定与误差分析

#### 功能说明

对检定数据做：

1. 数据复核与误差计算（给出公式与计算过程）；
2. 合格判定（依据准确度等级基本误差限，S 级提示不同负载点限值不同）；
3. 超差/偏差原因分析（按可能性排序：采样、计量芯片、分流器、互感器、校准系数、温度、接线）；
4. 处理与复检建议；
5. 依据来源（知识库文件；无依据的标准限值标注「需核对规程原文」）。

#### 调用方式

| 入口 | 路径 |
| --- | --- |
| 前端 | 「技能中心」→ 选择「电表检定与误差分析」→ 填数据 → 勾选确认 → 运行 |
| Agent 工具 | `load_skill(skill_id="calibration_analysis")` 返回「需人工确认，请前往技能中心」提示 |
| API | `POST /skills/calibration_analysis/run`，`inputs.data` 必填，`confirmed=true` |

#### 使用场景

- 检定员日常批量判定（标准表值 / 被检表值 / 负载点）；
- 超差复盘：从「数值超差」追到「可能原因」；
- 新员工培训：把老师的判定思路固化为可执行模板；
- 检定规程口径沉淀：让「怎么算、怎么判、怎么复检」在一处可维护。

#### 输入参数表

| 参数名 | 标签 | 必填 | max_chars | 说明 |
| --- | --- | --- | --- | --- |
| `data` | 检定数据（标准表值/被检表值/误差/负载点等） | 是 | 12000（`limits.max_input_chars`） | 建议按「负载点 / 标准值 / 被检值 / 准确度等级」分行粘贴 |
| `accuracy_class` | 准确度等级 | 否 | 12000 | 如 `0.5S`、`1.0`；不填时由提示词按数据推断，规则工具默认 `1.0` |

#### 输出说明

固定五段式 Markdown：

1. **数据复核与误差计算**（相对误差 `γ = (被检值 − 标准值) / 标准值 × 100%`，列公式与过程）
2. **合格判定**（按准确度等级基本误差限；S 级提示不同负载点限值不同）
3. **超差/偏差原因分析**（按可能性排序）
4. **处理与复检建议**
5. **依据来源**（`[来源:文件名]`；无依据标「需核对规程原文」）

#### 治理约束

| 维度 | 配置 | 运行时效果 |
| --- | --- | --- |
| 角色 | `roles: [USER, REVIEWER, ADMIN]` | 仅这三类角色可用 |
| 有效期 | `valid_from: 2026-01-01`，`valid_until: ""` | 长期有效 |
| 人工确认 | `required: true`，`approver_roles: [REVIEWER, ADMIN]` | 检定结论必须由复核人确认 |
| 工具白名单 | `search_meter_kb`、`list_related_files`、`compare_documents`、`calc_meter_error` | 计算走规则工具，不走模型心算 |
| 检索 | `enabled: true`，`mode: fast`，`max_context_chars: 6000` | 规程/限值片段参与生成 |
| 模型 | `temperature: 0.1` | 降低表述漂移 |
| 降级 | `strategy: message` | 失败时提示核对数据或转人工计算 |

#### 实现要点

- **数值确定性**：误差计算由 `calc_meter_error` 规则引擎完成（`meter_kb/calc.py` 的 `ACCURACY_LIMITS`），LLM 只负责组织计算过程与原因分析。这样避免「模型算错数」。
- **等级校验**：`validate_action()` 会校验 `accuracy_class` 是否在 `0.2S / 0.5S / 0.2 / 0.5 / 1.0 / 2.0` 内。
- **合规边界**：提示词明确「不编造检定规程条款号」，无法确认的限值标注「需核对规程原文」。
- **责任闭环**：`require_confirmation()` 记录确认人；`skill_audit.jsonl` 可追溯「谁在什么时候确认了哪次运行」。

---

### 2.3 `fault_diagnosis` · 电表故障排查

#### 功能说明

针对现场高频故障现象给出可执行排查报告：

- 报警、`Err-xx` 故障码；
- 黑屏、不计量、抄表失败、烧表；
- 需要现场确认的关键信息、按类别排序的可能原因、分步排查步骤与安全注意事项。

#### 调用方式

| 入口 | 路径 |
| --- | --- |
| 普通对话 | 命中触发词（`故障`、`Err-`、`报警`、`黑屏`、`不计量`、`抄表失败`、`烧表`、`故障码`）后，路由层自动加载技能并隔离工具白名单 |
| 前端 | 「技能中心」→ 电表故障排查 → 填现象 → 运行（无需确认） |
| Agent 工具 | `load_skill(skill_id="fault_diagnosis")` 可直接读取完整规范 |
| API | `POST /skills/fault_diagnosis/run`，`inputs.symptom` 必填 |

> 这是四个技能中**唯一不需要人工确认**的高频技能，因此可以在普通对话里自动闭环，用户路径最短。

#### 使用场景

- 现场运维：接到「Err-52 报警」「三相表不计量」时，先拿一份分步排查清单；
- 客服一线：把用户描述的模糊现象结构化为「需要确认的信息」；
- 远程诊断：结合型号与通信方式缩小范围；
- 培训：把老师傅的排查顺序固化为 SOP。

#### 输入参数表

| 参数名 | 标签 | 必填 | max_chars | 说明 |
| --- | --- | --- | --- | --- |
| `symptom` | 故障现象与故障码 | 是 | 12000（`limits.max_input_chars`） | 如「Err-52 报警」「三相表不计量，抄表失败」 |
| `meter_model` | 电表型号/版本 | 否 | 12000 | 型号不同，菜单/故障码定义可能不同 |
| `context` | 现场补充信息 | 否 | 12000 | 接线方式、负载情况、通信方式、是否批次性问题 |

#### 输出说明

固定五段式中文排查报告：

1. **现象确认**（需要先确认的关键信息）
2. **可能原因**（按可能性从高到低，标注故障类别：电源/时钟/计量/通信/费控/硬件）
3. **分步排查步骤**（每步含操作方法、判断标准、安全注意事项）
4. **处理与更换建议**
5. **依据来源**（知识库来源文件；无依据标「需现场确认」）

#### 治理约束

| 维度 | 配置 | 运行时效果 |
| --- | --- | --- |
| 角色 | `roles: []` / `departments: []` | 所有登录用户可用 |
| 有效期 | `valid_from: 2026-01-01`，`valid_until: ""` | 长期有效 |
| 人工确认 | `required: false` | 普通对话可自动执行 |
| 工具白名单 | `search_fault_cases`、`search_meter_kb`、`list_related_files` | 案例检索优先 |
| 检索 | `enabled: true`，`mode: fast`，`max_context_chars: 6000` | 故障案例 + 规程片段 |
| 模型 | `temperature: 0.1` | 步骤表述稳定 |
| 降级 | `strategy: rag` | 技能异常时降级为知识库直答 |

#### 实现要点

- **案例聚类**：`search_fault_cases` 按文件聚合，每个文件最多取 3 段、每段 200 字，避免同一份文档刷屏。
- **安全优先**：提示词要求涉及带电操作、通讯地址修改、参数清零等高风险动作必须给出安全提醒。
- **不编造故障码**：只依据知识库片段与领域常识；无依据时标「需现场确认」。
- **自动路由**：`registry.match(question, principal, for_route=False)` 按触发词命中数排序；命中后 `routing.py` 用 `agent_events(..., skill=skill)` 强制加载技能并做工具隔离。

---

### 2.4 `meter_selection` · 电表选型推荐

#### 功能说明

根据用电场景、电压电流规格、精度等级、通信与费控需求，筛选并对比电表型号，给出推荐排序与风险确认事项。

#### 调用方式

| 入口 | 路径 |
| --- | --- |
| 普通对话 | 命中触发词（`选型`、`选表`、`推荐型号`、`型号推荐`、`规格匹配`、`选型建议`）后自动加载 |
| 前端 | 「技能中心」→ 电表选型推荐 → 填需求 → 运行（无需确认） |
| Agent 工具 | `load_skill(skill_id="meter_selection")` |
| API | `POST /skills/meter_selection/run`，`inputs.requirements` 必填 |

#### 使用场景

- 售前技术支持：客户给场景与参数，快速出候选型号对比；
- 投标技术方案：按招标要求匹配型号与协议；
- 内部报价准备：先明确「哪些参数资料未载明」，避免报价漏项。

#### 输入参数表

| 参数名 | 标签 | 必填 | max_chars | 说明 |
| --- | --- | --- | --- | --- |
| `requirements` | 选型需求 | 是 | 4000（`limits.max_input_chars`） | 电压/电流规格、精度等级、通信协议、费控/预付费、安装环境 |
| `scene` | 使用场景 | 否 | 4000 | 如「居民小区」「工业高压计量」「光伏并网」 |

#### 输出说明

固定四段式 Markdown：

1. **需求参数拆解**（表格：参数 | 需求值 | 优先级）
2. **候选型号对比**（表格：型号 | 规格 | 精度等级 | 通信协议 | 功能特点 | 来源文件）
3. **推荐结论与排序**（推荐理由与不满足项）
4. **风险与确认事项**（价格、认证、供货周期需人工确认）

#### 治理约束

| 维度 | 配置 | 运行时效果 |
| --- | --- | --- |
| 角色 | `roles: []` / `departments: []` | 所有登录用户可用 |
| 有效期 | `valid_from: 2026-01-01`，`valid_until: ""` | 长期有效 |
| 人工确认 | `required: false` | 普通对话可自动执行 |
| 工具白名单 | `search_meter_kb`、`list_related_files`、`compare_documents`、`recommend_meter_model` | 候选型号只来自知识库 |
| 检索 | `enabled: true`，`mode: fast`，`max_context_chars: 6000` | 型号资料片段 |
| 模型 | `temperature: 0.1` | 对比表稳定 |
| 降级 | `strategy: rag` | 技能异常时降级为知识库直答 |

#### 实现要点

- **候选不编造**：`recommend_meter_model` 用「需求 + 电表 型号 选型 技术参数」检索，提示词要求「没有依据的型号不得编造」。
- **缺口显式化**：无法从资料确认的参数写「资料未载明 / 需确认」，而不是猜一个值。
- **输入预算更紧**：`max_input_chars=4000`，比检定/故障更小，因为选型需求本身是短结构化描述，防止无关长文稀释检索。

---

### 2.5 四技能横向对比

| 维度 | `bid_review` | `calibration_analysis` | `fault_diagnosis` | `meter_selection` |
| --- | --- | --- | --- | --- |
| 任务类型 | 文档合规审查 | 数值计算 + 判定 | 现象 → 排查步骤 | 需求 → 型号匹配 |
| 风险等级 | 高（投标决策） | 高（计量结论） | 中（现场安全） | 中低（售前建议） |
| 需人工确认 | 是 | 是 | 否 | 否 |
| 关键工具 | `compare_documents` | `calc_meter_error` | `search_fault_cases` | `recommend_meter_model` |
| 降级策略 | `message` | `message` | `rag` | `rag` |
| 输入上限 | 24000 | 12000 | 12000 | 4000 |
| 典型调用方 | 投标/市场 | 计量/检定 | 运维/客服 | 售前/技术 |
| 是否走普通对话自动路由 | 否（转独立菜单） | 否（需确认） | 是 | 是 |

---

## 三、最实用技能专章

> 结论先行：**第一实用是 `fault_diagnosis`，第二实用是 `calibration_analysis`**。
> 判据不是「技术难度」，而是「使用频次 × 单次价值 × 可自动化程度 × 合规阻力」的乘积。

### 3.1 为什么把「实用」作为独立章节

技能做得再多，如果用户不用，就是文档工程。判断一个技能是否实用，建议用下面五个维度打分：

| 维度 | 问题 | 权重倾向 |
| --- | --- | --- |
| 频次 | 每周/每月会被问多少次？ | 高 |
| 单次价值 | 一次回答能省多少工时/避免多少损失？ | 高 |
| 可自动化 | 能否在普通对话里闭环，而不是每次都要上传文件 + 人工确认？ | 高 |
| 合规阻力 | 是否需要资质、复核、留痕？阻力越大，普及越慢 | 中 |
| 知识沉淀 | 是否把「只有老师傅知道」的经验变成可复用资产？ | 中高 |

### 3.2 第一实用：`fault_diagnosis`（电表故障排查）

#### 核心优势

1. **高频且痛点真实**
   电表运维的日常就是「报警 / Err-xx / 黑屏 / 不计量 / 抄表失败」。这类问题重复度高、答案结构化（现象 → 原因 → 步骤 → 安全），非常适合 Skill 化。
2. **用户路径最短**
   四个技能里唯一 `human_review.required=false` 的高频技能。用户说一句「Err-52 怎么排查」，路由层直接加载技能并隔离工具白名单，不需要上传文件、不需要勾选确认。
3. **检索即证据**
   `search_fault_cases` 按文件聚类案例，返回 `[来源:文件名]`，排查建议不是模型自由发挥，而是「知识库案例 + 领域常识」的组合。
4. **安全约束内置**
   提示词强制要求对带电操作、通讯地址修改、参数清零给出安全提醒，降低「AI 让现场人员做危险动作」的风险。

#### 为什么实用（业务价值论证）

- **减少现场排查时间**：现场排查通常要「复现现象 → 查手册 → 打电话问厂家 → 再上门」。技能把「可能原因排序 + 分步判断标准」前置，现场人员可以按清单逐项排除，减少无效往返。
- **降低重复上门率**：很多故障是接线、通信参数、电池/时钟类问题，一次电话/远程指导即可解决；技能给出「先远程可判断的项，再现场必须处理的项」，能把一部分工单挡在现场之前。
- **把老师傅经验变成资产**：排查顺序、判断阈值、安全注意事项分散在老员工脑子里；Skill 把这些固化成 Markdown，新员工按步骤执行即可达到「及格线以上」的排查质量。
- **可度量**：`skill_audit.jsonl` 记录每次 `run` 的 `ok / latency_ms / output_chars`；配合 `harness` 的 `citationAccuracy`、`hallucinationRate` 可衡量「排查建议是否有依据」；业务侧可对照「平均排查时长 / 首次修复率 / 重复上门率」（需线下采集）。

#### 适用场景

- 运维班组日常工单；
- 客服一线远程初判；
- 新员工培训与考核；
- 区域服务商的知识传递。

#### 边界（必须说清）

- 涉及带电作业、通讯地址修改、参数清零，只给安全提醒与操作边界，**不替代现场安全规程**；
- 新型故障码、批次性硬件缺陷，知识库未覆盖时应明确说「需现场确认」，而不是硬编原因；
- 现场信息不全（型号、接线、负载未知）时，输出应先列「需要确认的信息」，而不是直接下结论。

### 3.3 第二实用：`calibration_analysis`（电表检定与误差分析）

#### 核心优势

1. **数值必须可复核**
   检定结论不能靠模型「心算」。技能把 `calc_meter_error` 规则引擎放在工具白名单里，误差与合格判定由确定性代码完成，LLM 只负责组织公式、过程和原因分析。
2. **合规闭环完整**
   `roles: [USER, REVIEWER, ADMIN]` + `human_review.required=true` + `approver_roles: [REVIEWER, ADMIN]`，形成「计算 → 复核 → 确认 → 审计」的闭环，符合计量工作的资质要求。
3. **知识沉淀价值高**
   检定规程（`JJG 596`、`GB/T 17215`）的判定口径、S 级不同负载点限值、超差原因排序，都可以写进提示词与知识库；新人不必从零翻规程。
4. **复核效率提升**
   复核人从「自己重算一遍」变成「检查计算过程与结论是否合理」，把精力放在异常判断而不是重复计算上。

#### 为什么实用（业务价值论证）

- **减少人为漏判/错判**：人工计算最容易错在「等级限值记错」「负载点漏算」「正负号搞反」；规则引擎 + 固定模板能显著降低这类错误。
- **沉淀检定规程**：把「怎么算、怎么判、什么情况要复检」写成技能，等于把规程的**操作口径**产品化；规程换版时只改 SKILL.md 与知识库，不动代码。
- **审计可追溯**：谁算的、谁确认的、用的哪版技能，`skill_audit.jsonl` 都有记录，满足计量工作的留痕要求。
- **可度量**：除审计指标外，可用「复核一次通过率」「超差复检率」「平均单批判定耗时」做业务侧对照。

#### 适用场景

- 检定班组日常批量判定；
- 超差原因复盘；
- 新员工培训；
- 规程换版后的口径统一。

#### 边界

- 不同负载点、接线方式、标准器等级会影响限值，技能要求标注「需核对规程原文」；
- 复杂接线错误、标准器故障等，需要现场计量人员判断，技能只给「可能原因排序」；
- 结论必须由有资质的复核人确认，AI 不拥有最终判定权。

### 3.4 为什么 `bid_review` 不排第一

`bid_review` 的单次价值很高（可能影响是否投标、报价多少），但它有两个限制：

1. **低频**：投标不是每周发生，使用频次远低于故障排查；
2. **路径长**：必须上传整份标书 + 人工确认，无法在普通对话里一句话闭环。

因此它更适合作为「高风险决策辅助工具」，而不是「日常效率工具」。实用性的排序不等于价值排序。

### 3.5 实用性判据汇总

| 技能 | 频次 | 单次价值 | 可自动化 | 合规阻力 | 知识沉淀 | 综合 |
| --- | --- | --- | --- | --- | --- | --- |
| `fault_diagnosis` | 高 | 高 | 高（免确认） | 低 | 高 | **1** |
| `calibration_analysis` | 中高 | 高 | 中（需确认） | 高 | 高 | **2** |
| `meter_selection` | 中 | 中高 | 高（免确认） | 低 | 中 | 3 |
| `bid_review` | 低 | 很高 | 低（上传+确认） | 高 | 中高 | 4 |

---

## 四、技能开发指南

### 4.1 新增一个技能的标准步骤

```text
1. 建目录      meter_kb/skills/<skill_id>/SKILL.md
2. 写清单      YAML frontmatter（契约 + 治理）+ Markdown 正文（SOP）
3. 本地校验    python -c "from meter_kb.skills.schema import parse_skill_file; ..."
4. 热加载      POST /skills/reload（ADMIN）或重启 ai-service
5. 测试        离线单测 + 技能中心试跑 + 审计检查
6. 灰度        先 draft，再 active；观察 audit.jsonl 与用户反馈
7. 全量        更新 changelog，必要时补评测用例
```

### 4.2 字段说明

| 字段 | 必填 | 类型 | 说明 |
| --- | --- | --- | --- |
| `id` | 是 | string | 2~50 位小写字母/数字/下划线，字母开头；全局唯一 |
| `name` | 是 | string | 展示名，如「电表故障排查」 |
| `version` | 是 | string | 语义化版本 `x.y.z` |
| `status` | 是 | string | `active` / `draft` / `deprecated` / `disabled` |
| `category` | 是 | string | 分类，如 `ops` / `metrology` / `bidding` / `presales` |
| `description` | 是 | string | 一句话说明，会进入 `list_skills` 目录文本 |
| `owner` | 否 | string | 负责人/团队 |
| `triggers` | 是 | string[] | 触发词；`registry.match()` 按命中数排序，非空 |
| `allowed_tools` | 否 | string[] | 工具白名单；为空表示不绑定工具（纯提示词技能） |
| `inputs` | 否 | object[] | 输入契约：`name` / `label` / `type` / `required` / `max_chars` |
| `retrieval` | 否 | object | `enabled` / `mode(fast|deep)` / `query` / `max_context_chars` |
| `limits` | 否 | object | `max_input_chars`，输入截断兜底（默认 24000） |
| `llm` | 否 | object | `temperature` 等生成参数 |
| `permissions` | 否 | object | `roles` / `departments`；两者皆空表示登录用户可用 |
| `valid_from` | 否 | date | `YYYY-MM-DD`，生效日 |
| `valid_until` | 否 | date | `YYYY-MM-DD`，失效日；空表示长期 |
| `human_review` | 否 | object | `required` / `approver_roles` / `note` |
| `fallback` | 否 | object | `strategy(message|rag|agent)` / `message` / `show_error` |
| `examples` | 否 | string[] | 示例问法，供前端与文档展示 |
| `changelog` | 否 | object[] | `{version, date, changes}` |
| 正文 | 是 | Markdown | 提示词 SOP，不能为空 |

### 4.3 最小示例

> 以下仅为格式示例，`id` 请替换为真实业务 id，正文请替换为真实 SOP。

```markdown
---
id: demo_skill
name: 示例技能
version: 0.1.0
status: draft
category: ops
owner: 研发中心
description: 一句话说明这个技能解决什么问题
triggers: [示例, 触发词]
allowed_tools: [search_meter_kb]
inputs:
  - name: question
    label: 问题描述
    type: string
    required: true
    max_chars: 4000
retrieval:
  enabled: true
  mode: fast
  max_context_chars: 6000
limits:
  max_input_chars: 4000
llm:
  temperature: 0.1
permissions:
  roles: []
  departments: []
valid_from: "2026-01-01"
valid_until: ""
human_review:
  required: false
  approver_roles: [REVIEWER, ADMIN]
fallback:
  strategy: message
  message: 示例技能暂时不可用，请稍后重试。
examples:
  - 这是一个示例问题
changelog:
  - version: 0.1.0
    date: 2026-01-01
    changes: 初始版本
---

你是……领域的助手。请严格按以下结构输出：

一、……
二、……
三、……

要求：
1. 只依据知识库片段，不编造；
2. 无法确认时标注「需人工确认」。
```

### 4.4 清单校验规则（`schema.validate_manifest`）

加载时逐项校验，任一失败则该技能**不进入注册表**（错误记录到 `registry.errors`，不影响其他技能）：

- 必填：`id` / `name` / `version` / `status` / `category` / `description` / `triggers`；
- `id` 必须匹配 `^[a-z][a-z0-9_]{1,49}$`；
- `version` 必须匹配 `^\d+\.\d+\.\d+$`；
- `status` 必须在 `VALID_STATUS` 内；
- `triggers` 必须是非空字符串列表；
- `inputs` 必须是列表，每项含 `name`，且 `name` 不重复；
- `retrieval.mode` 只能是 `fast` / `deep`；
- `permissions.roles` / `permissions.departments` 必须是字符串列表；
- `valid_from` / `valid_until` 必须是 `YYYY-MM-DD`，且起始不晚于结束；
- `human_review.approver_roles` 必须是字符串列表；
- `fallback.strategy` 只能是 `message` / `rag` / `agent`；
- Markdown 正文不能为空。

### 4.5 如何测试

**离线单测（推荐，先写）**

```bash
# 校验单个 SKILL.md
python -X utf8 -c "from pathlib import Path; from meter_kb.skills.schema import parse_skill_file; s=parse_skill_file(Path('meter_kb/skills/fault_diagnosis/SKILL.md')); print(s.id, s.version, s.status)"
```

建议覆盖：

| 测试点 | 断言 |
| --- | --- |
| `split_frontmatter` | 缺 `---`、YAML 语法错误、正文为空都抛 `ValueError` |
| `validate_manifest` | 缺必填、非法 id/版本/状态、日期倒挂、重复 inputs 都返回错误 |
| `registry` | 临时目录放 2 个技能，1 个非法 → `total=1` 且 `errors` 非空 |
| `registry.match` | 触发词命中数排序；`for_route=True` 跳过需确认技能 |
| `validate_inputs` | 缺必填抛 `SkillInputError`；超长截断并带提示 |
| `governance.can_use` | 空 roles 放行；角色不匹配拒绝；admin 直通；过期拒绝 |
| `require_confirmation` | 未确认抛 `SkillConfirmationRequired`；角色不在 approver 内抛 `SkillAccessError` |

> 说明：当前 `tests/` 目录中未见 skills 专项用例（以代码为准）；新增技能时建议同步补 `tests/test_skills.py`，用临时目录构造技能，避免依赖真实 `data/`。

**集成试跑**

```bash
# 1) 热加载
curl -X POST http://localhost:8001/skills/reload -H "Authorization: Bearer <token>"

# 2) 查看技能详情（含 prompt）
curl http://localhost:8001/skills/fault_diagnosis -H "Authorization: Bearer <token>"

# 3) 运行（SSE）
curl -N -X POST http://localhost:8001/skills/fault_diagnosis/run \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer <token>" \
  -d '{"inputs":{"symptom":"Err-52 报警","meter_model":"DTZY341"},"confirmed":false}'
```

**审计检查**

```bash
# 最近 20 条技能审计
curl "http://localhost:8001/skills/audit?limit=20" -H "Authorization: Bearer <token>"
# 或直接看文件
tail -n 20 data/skills/skill_audit.jsonl
```

### 4.6 上线与状态流转

| 阶段 | 操作 | 入口 | 谁做 |
| --- | --- | --- | --- |
| 开发 | `status: draft`，本地校验通过 | 文件 | 研发 |
| 联调 | `POST /skills/reload` 加载 | API（ADMIN） | 研发/运维 |
| 试跑 | 技能中心运行，检查输出与审计 | 前端 | 业务 + 研发 |
| 灰度 | `POST /skills/{id}/status` → `active` | API（ADMIN） | 管理员 |
| 观察 | 看 `skill_audit.jsonl` 的 `ok/latency_ms`，收集反馈 | 文件/API | 运维 |
| 下线 | → `deprecated`（留档）或 `disabled`（临时停用） | API（ADMIN） | 管理员 |
| 换版 | 升 `version` + 更新 `changelog`，重新走灰度 | 文件 + API | 研发 |

> 状态变更会写入 `skill_audit.jsonl`（`action=set_status`），审计失败不影响主流程。

### 4.7 常见反模式

| 反模式 | 后果 | 正确做法 |
| --- | --- | --- |
| 把技能当工具用（一个技能只包一个工具） | 契约与治理收益被抵消 | 技能应描述多步 SOP 与输出结构 |
| 触发词过宽（如只写「表」） | 大量误命中，抢走正常问答 | 触发词用领域短语，如 `Err-`、`超差`、`选型` |
| 不写 `inputs` 契约 | 输入靠模型猜，无法校验/截断 | 明确 `name/label/required/max_chars` |
| 高风险技能不设 `human_review` | 合规风险 | 投标/检定类必须 `required=true` + `approver_roles` |
| 输出结构不固定 | 前端无法稳定渲染、难评测 | 正文用「一、二、三」固定段落 |
| 把标准限值写死在提示词 | 规程换版后静默过期 | 限值进知识库，提示词只写「依据规程」 |

---

## 五、治理机制说明

### 5.1 权限（roles / departments）

`governance.can_use(skill, principal)` 的判定顺序：

```text
1. 是否在有效期？          否 → 拒绝（validity_reason）
2. principal 是否为 None？  是 → 放行（内网直连 / CLI 调试）
3. roles 与 departments 都为空？ 是 → 放行（登录用户可用）
4. principal.is_admin？     是 → 放行（ADMIN 直通）
5. role 不在 roles 中？      是 → 拒绝
6. department 不在 departments 中？ 是 → 拒绝
7. 放行
```

关键点：

- **角色大小写归一**：`role.upper()` 后再比较，`[USER, REVIEWER, ADMIN]` 与前端传 `user` 也能匹配。
- **ADMIN 直通**：`is_admin` 为真时跳过角色/部门限制，但仍受有效期约束（有效期检查在最前面）。
- **身份不自行解析**：AI 服务不解析 JWT；`Principal` 由后端鉴权后透传（`access.py` 的 `principal_from_config` / `identity_config`）。生产环境由后端强制传用户身份。

### 5.2 有效期

- `valid_from` / `valid_until` 均为 `YYYY-MM-DD`；
- `is_within_validity()` 用 `date.today()` 比较，起始日之前、失效日之后都拒绝；
- 只填 `valid_from` 表示「从某日起长期有效」；只填 `valid_until` 表示「当前已生效、某日失效」；
- `valid_from > valid_until` 在清单校验阶段就会报错。

### 5.3 人工确认（approver_roles）

```text
needs_human_confirmation(skill) = bool(skill.human_review.required)

require_confirmation(skill, principal, confirmed):
  - 不需要确认 → 直接返回
  - confirmed=False → 抛 SkillConfirmationRequired（前端应弹确认框）
  - confirmed=True 但 can_approve 为 False → 抛 SkillAccessError
  - 通过 → 写 audit(action="confirm", ok=True, detail=confirmer=...)
```

两个容易混淆的点：

1. **路由层也会跳过需确认技能**：`registry.match(question, principal, for_route=True)` 会过滤掉 `needs_human_confirmation` 为真的技能，避免普通聊天自动执行高风险流程。
2. **确认人角色 ≠ 使用人角色**：`permissions.roles` 决定「谁能用」，`human_review.approver_roles` 决定「谁能确认」。`can_approve()` 默认取 `["ADMIN"]`（清单未配置时），当前四个技能都显式配了 `[REVIEWER, ADMIN]`。

### 5.4 审计（skill_audit.jsonl）

`registry.audit()` 写入一行 JSON：

```json
{
  "time": "2026-12-26T10:00:00",
  "skill_id": "fault_diagnosis",
  "action": "run",
  "ok": true,
  "latency_ms": 3210,
  "detail": "actor=zhangsan confirmed=false output_chars=1842"
}
```

| 字段 | 说明 |
| --- | --- |
| `time` | 本地时间，秒级 |
| `skill_id` | 技能 id；注册表级操作用 `registry` |
| `action` | `authorize` / `confirm` / `run` / `set_status` / `reload` / `fallback` |
| `ok` | 成功/失败 |
| `latency_ms` | 运行耗时（`run` 场景） |
| `detail` | 操作者、确认人、输出字数、错误摘要（截断 500 字） |

设计要点：

- **append-only**：不修改历史，便于追溯；
- **审计失败不阻断主流程**：`audit()` 内部 `try/except`，写失败只忽略；
- **查询有上限**：`recent_audit(limit, skill_id)` 最多读最近若干行，避免大文件全量加载；
- **管理端可见**：`GET /skills/audit` 仅 ADMIN 可调用。

### 5.5 降级（fallback）

三种策略（`schema.validate_manifest` 限定）：

| 策略 | 行为 | 适用 |
| --- | --- | --- |
| `message` | 返回 `fallback.message` 预设话术；`show_error=true` 时追加错误摘要 | 高风险技能，宁可停也不要错（投标、检定） |
| `rag` | 把输入拼成查询，走知识库直答（`rag_events`） | 诊断/选型类，知识库本身能兜底 |
| `agent` | 转通用 Agent（`agent_events`）继续处理 | 需要多步工具但技能本身异常 |

实现位置：`routers/skills.py` 的 `_fallback_events()`。触发条件是「技能执行异常且尚未产生任何内容」；如果已经流式输出了部分正文，则直接返回 `error` 事件，避免前后不一致。

`fallback_message()` 的默认话术：

> 技能「{name}」暂时无法完成本次处理，已停止自动执行。请补充更完整的资料后重试，或联系管理员人工处理。

### 5.6 工具隔离（allowed_tools）

技能的工具白名单是**结构性隔离**，不是提示词软约束：

1. `agent.build_toolset(index, mode, skill=skill)` 在组装工具集时，只保留 `skill.allowed_tools` 中的工具；
2. `agent_stream.agent_events(..., skill=skill)` 在流式层再校验一次：`validate_action()` 通过后，若工具不在技能白名单内，事件标记 `valid=false` 并给出原因；
3. 技能正文注入系统提示词时，会明确写出「本技能仅允许使用以下工具：...」。

因此即使模型「想」调用白名单外的工具，工具集中也不存在该工具；即使模型伪造工具名，流式层也会拦截并记录。

### 5.7 治理矩阵

| 技能 | 角色 | 有效期 | 人工确认 | 工具隔离 | 审计 | 降级 |
| --- | --- | --- | --- | --- | --- | --- |
| `bid_review` | 登录用户 | 2026-01-01 起长期 | 是（REVIEWER/ADMIN） | 3 个检索工具 | 全链路 | message |
| `calibration_analysis` | USER/REVIEWER/ADMIN | 2026-01-01 起长期 | 是（REVIEWER/ADMIN） | 3 检索 + 计算 | 全链路 | message |
| `fault_diagnosis` | 登录用户 | 2026-01-01 起长期 | 否 | 2 检索 + 文件列表 | 全链路 | rag |
| `meter_selection` | 登录用户 | 2026-01-01 起长期 | 否 | 3 检索 + 选型 | 全链路 | rag |

---

## 六、运维速查

### 6.1 接口清单

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| GET | `/skills` | 登录 | 技能列表（含 `usable` / `can_confirm` / `access_reason`） |
| GET | `/skills/{skill_id}` | 登录 | 技能详情（有权限时含 `prompt`） |
| POST | `/skills/match` | 登录 | 按问题匹配技能，返回 `{id, name, score}` |
| POST | `/skills/reload` | ADMIN | 重新扫描目录、校验、热加载 |
| POST | `/skills/{skill_id}/status` | ADMIN | 启停/下线，body `{"status": "active"}` |
| GET | `/skills/audit` | ADMIN | 最近审计，支持 `limit` / `skill_id` |
| POST | `/skills/{skill_id}/run` | 登录 + 治理校验 | SSE 运行，body `{"inputs": {...}, "confirmed": false}` |

### 6.2 常用命令

```bash
# 列出技能
curl http://localhost:8001/skills -H "Authorization: Bearer <token>"

# 匹配问题
curl -X POST http://localhost:8001/skills/match \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer <token>" \
  -d '{"question":"Err-52 报警怎么排查"}'

# 运行检定分析（需确认）
curl -N -X POST http://localhost:8001/skills/calibration_analysis/run \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer <token>" \
  -d '{"inputs":{"data":"负载点 1.0：标准 100，被检 100.6","accuracy_class":"1.0"},"confirmed":true}'

# 停用技能
curl -X POST http://localhost:8001/skills/meter_selection/status \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer <token>" \
  -d '{"status":"disabled"}'

# 热加载
curl -X POST http://localhost:8001/skills/reload -H "Authorization: Bearer <token>"
```

### 6.3 本地排查

```bash
# 看技能是否被正确加载
python -X utf8 -c "from meter_kb.skills.registry import registry; print(registry.reload()); print(registry.errors)"

# 看审计尾部
tail -n 50 data/skills/skill_audit.jsonl

# 看状态覆盖
cat data/skills/skill_state.json
```

---

## 七、FAQ

**Q1：为什么 `permissions.roles` 为空，前端还能用？**
A：空列表表示「不限制角色」，`can_use()` 显式放行；不是配置缺失。若只想让某角色用，填 `roles: [USER]` 即可。

**Q2：为什么普通对话里问「帮我审核这份标书」没有直接跑 `bid_review`？**
A：`bid_review.human_review.required=true`，`routing.py` 检测到后返回提示，引导到「投标合规审核」菜单；这是有意的合规设计，不是 bug。

**Q3：改完 SKILL.md 不生效？**
A：先 `POST /skills/reload`；若仍不生效，检查 `data/skills/skill_state.json` 是否有状态覆盖，以及 `registry.errors` 是否有校验错误。

**Q4：技能运行一半报错，为什么没有降级？**
A：`_fallback_events()` 只在「尚未产生任何内容」时降级；已输出部分内容时直接返回 `error`，避免前后文不一致。

**Q5：新增技能后 Agent 的 `list_skills` 看不到？**
A：确认 `status=active`、`can_use` 通过、`triggers` 非空；`catalog_text()` 只列 active 且有权限的技能。

**Q6：技能审计写不进去？**
A：审计失败被吞掉以保证主流程；检查 `data/skills/` 目录权限与磁盘空间。`audit()` 使用 append 模式，不依赖数据库。

---

## 八、关键文件索引

| 关注点 | 文件 |
| --- | --- |
| 清单模型与校验 | `meter_kb/skills/schema.py` |
| 注册、热加载、启停、审计 | `meter_kb/skills/registry.py` |
| 运行时（输入/检索/消息/确认/流式） | `meter_kb/skills/runtime.py` |
| 权限/有效期/确认/降级 | `meter_kb/skills/governance.py` |
| 调用方身份 | `meter_kb/skills/access.py` |
| 技能定义 | `meter_kb/skills/*/SKILL.md` |
| 管理接口 | `meter-kb-platform/ai-service/routers/skills.py` |
| 对话路由中的技能前置 | `meter-kb-platform/ai-service/services/routing.py` |
| Agent 工具（list/load） | `meter_kb/tools.py` 的 `make_skill_tools()` |
| 工具隔离 | `meter_kb/agent.py` 的 `build_toolset()`；`services/agent_stream.py` |
| 审计/状态落盘 | `data/skills/skill_audit.jsonl`、`data/skills/skill_state.json` |
