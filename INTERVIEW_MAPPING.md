# 面经逐条对照表（经纬恒润 · AI 应用开发一面）

> 对照对象：电表知识库 RAG 平台（项目 A，仓库根 `rag-fast/`）
> 对照原则：只写代码里真实存在的能力；「部分 / 无」的条目明确给出缺口与补齐位置，不编造。
> 代码位置格式：`文件:行`（行号为本次核对时的实际行号）。
> 可运行验证：`python scripts/interview_demo.py`（数据规模 / MCP / 记忆 / Agent 模式 / Code Review 五项实测）。

---

## 一、18 条逐条对照

| # | 面经问题 | 本项目现状 | 实现位置（文件:行） | 回答要点（可直接背） | 缺口与补齐动作 |
| --- | --- | --- | --- | --- | --- |
| 1 | 为什么用语义检索加关键词（BM25）的双路召回？只用一路会有什么问题？ | 有 | `meter_kb/index.py:146-159`（`make_vector_store`：`enable_sparse=True` + `BM25BuiltInFunction(analyzer_params={"type":"chinese"})` + `hybrid_ranker="RRFRanker"`）；`meter_kb/retriever.py:184-186`（`vector_store_query_mode="hybrid"`） | 我们用 Milvus 混合检索：bge-m3 稠密向量 1024 维负责语义泛化，Milvus 内置 BM25 稀疏向量（中文 analyzer）负责型号、规约号、故障码这类精确 token，两路用 RRFRanker 按排名融合。只用稠密，`DL/T 645`、`Err-04` 这种精确串容易被语义平滑掉；只用 BM25，用户口语化改写（「表走快了」）就召不回。RRF 不需要两路分数归一化，也不用调权重，工程上最稳。 | 无缺口。可选优化：按业务给两路加权重、对术语做精确 boost。 |
| 2 | 关键词、术语是 AI 识别出来的吗？需不需要人工确认？ | 无（仅词表级） | 现有领域词表 `meter_kb/domain.py:8-80`（`DOMAIN_KEYWORDS` / `GENERIC_PREFIXES`）；无术语抽取与确认模块 | 目前术语不是 AI 自动抽取的，而是人工维护的领域词表加文档标题/文件名保留原文，用于域判断和检索改写。我们没有做「AI 抽术语→人工确认」的闭环，这是明确的待补项。方案是离线用 LLM 抽候选术语，管理端人工确认后写白名单，检索时做同义词扩展和精确 boost。 | 补 `meter_kb/rag_guard/terminology.py`（其他 agent 在补）：LLM 抽候选 + 人工确认 + 白名单落盘 + 检索改写。 |
| 3 | 有没有遇到模型理解错用户意图的情况？怎么解决的？ | 部分 | 域判断 `meter_kb/domain.py:83-90`；分流优先级 `meter-kb-platform/ai-service/services/routing.py:57-214`；知识库相关性判定 `meter_kb/retriever.py:355-368`（`rerank_relevance`，阈值 `OUT_OF_DOMAIN_MIN_SCORE=0.3`，`config.py:149-151`） | 遇到过，最典型的是「域外问题被知识库无关块劫持」——混合检索对任何问题都会返回 top_k 个块，只看有没有节点就会硬答。我们的做法是：先用规则做域判断和分流优先级（时间直答、投标审核、技能路由先拦掉），域外问题再用 rerank 分数判断知识库是否真的相关，低于 0.3 就转联网，不硬答。 | 补 `meter_kb/rag_guard/intent.py`（其他 agent 在补）：LLM 意图分类 + 低置信度澄清反问，替代纯关键词规则。 |
| 4 | 知识库的数据规模有多大？ | 有 | 语料 `data/docs/`（7 个 md）；向量集合 `meter_docs`；统计工具 `meter_kb/interview_kit/data_scale.py` | 当前演示语料是 7 个 Markdown、7417 字符（磁盘 15734 字节，中文 UTF-8 约 3 字节/字）。向量不是按文档存，是按 chunk 存：子块 1024 字、母块 2048 字，向量条目数用 pymilvus 查 `meter_docs` 的 `count(*)`。文档数不等于向量数，生产按万级文档、百万级 chunk 的规模设计，靠版本化全量重建和增量入库支撑。 | 无缺口。生产扩容时补：分页统计、按版本统计 chunk 数（`_count_version_chunks` 已有）。 |
| 5 | 评测用了哪些指标？怎么用这些指标指导调优？ | 有 | 纯 Python 指标 `meter_kb/evaluation.py:60-199`（BLEU/ROUGE-L/引用/检索/NDCG）、聚合 `:308-338`；RAGAS 5 项 `meter_kb/config.py:280-286`；门禁 `meter_kb/ragas_eval/gate.py:14-29,57-113`；Harness 16 项 `meter_kb/harness/metrics.py:234-244`（9 项）+ `meter_kb/harness/agent_metrics.py:147-177`（7 项） | 指标分三层：检索层 Recall@k / Precision@k / MRR / Hit@k / NDCG@k；生成层 BLEU / ROUGE-L / 引用准确率 / 幻觉率；语义层 RAGAS 五项（faithfulness、answer_relevancy、context_precision、context_recall、answer_correctness），外加质量门禁。调优时先看卡在哪一层：Recall 低就调 top_k、切块和混合检索；引用/幻觉差就调提示词和上下文裁剪；faithfulness 低说明答案超出了证据。 | 无缺口。可选：把分组指标接到自动调参（`ragas_eval/optimizer.py` 已有建议逻辑）。 |
| 6 | 评测集的标准答案是怎么来的？ | 有 | `data/eval/datasets/meter_golden_v1.v1.0.json`（24 条，字段 `id/group/question/expectedAnswer/expectedDocs/tags/difficulty`）；读写 `meter_kb/ragas_eval/dataset.py` | 标准答案是人工按规程原文构造的，共 24 条，按业务分组（误差检定、故障码、通信规约、选型等），每条带期望答案、期望文档、标签和难度。`expectedDocs` 直接标入库文件名，这样 Recall/MRR 才能按文件级排序算。不用模型生成标准答案，避免「用模型评模型」的循环论证。 | 无缺口。生产建议扩到百条以上，并定期把线上 badcase 回灌。 |
| 7 | 支持上传哪些文档格式？上传后怎么解析处理？ | 有 | 支持列表 `meter_kb/config.py:88-97`（`.txt/.md/.docx/.pdf/.xlsx/.xls/.pptx/.csv`，明确不含 `.doc`）；入库加载 `meter_kb/index.py:106-117`；附件解析 `meter_kb/readers/attachment.py:17,49-111,114-127` | 支持 txt、md、docx、pdf、xlsx、xls、pptx、csv；`.doc` 明确不支持，因为它是 OLE 二进制，直接读是乱码，必须先转 docx。入库走 `SimpleDirectoryReader` 按 `SUPPORTED_EXTS` 递归加载；问答附件走 `readers/attachment.py` 按后缀分派解析器（docx→python-docx、pdf→pypdf、xlsx→openpyxl、pptx→python-pptx），超长截断。 | 无缺口。可选：扫描版 PDF 接 OCR；单文件解析失败隔离并记录。 |
| 8 | 文档里的图片和表格怎么处理？ | 部分 | 图片理解 `meter_kb/readers/vision.py:25-37`（多模态 `describe_image`）；表格仅 xlsx 逐行文本化 `meter_kb/readers/attachment.py:71-88` | 图片走多模态模型先转成文字描述（故障码、报文、铭牌参数等），再进检索和回答流程。表格目前只有 xlsx 按工作表逐行拼成制表符文本，能保留数值但丢了表头关系；docx/pdf 里的内嵌表格解析比较弱，这是明确缺口。补齐方向是表格结构化（表头 + 行 JSON/Markdown）后再切块。 | 补表格结构化解析（如 `meter_kb/readers/table.py`，其他 agent 在补）：docx/pdf 表格抽取、表头识别、Markdown 化后入库。 |
| 9 | 有没有对知识库文档本身的内容做审核或质量把控？ | 无 | 无独立模块；间接兜底：版本化回滚 `meter_kb/versioning.py`、技能人工确认 `meter_kb/skills/governance.py` | 诚实说，目前没有独立的入库内容审核，主要靠人工维护 `data/docs`，再加版本化回滚兜底。要补的是入库前检查：格式/编码/空文件/重复/敏感词/来源版权，打质量分，低分阻断或转人工。这块对应 `rag_guard/review.py`。 | 补 `meter_kb/rag_guard/review.py`（其他 agent 在补）：入库前规则 + 质量分 + 阻断/人工复核。 |
| 10 | 怎么避免模型编造答案？ | 部分 | 提示词硬约束 `meter_kb/config.py:202-237`（`SYSTEM_PROMPT` / `RAG_SYSTEM_PROMPT`）；相关性阈值 `meter_kb/retriever.py:355-368`；事后幻觉评测 `meter_kb/evaluation.py:114-140`；门禁 `config.py:300-307`（`hallucinationRate<=0.4`） | 分三层：提示词硬约束，只依据检索片段、不足就直说、末尾标来源；检索侧用 rerank 分数判断是否相关，不相关就不硬答；评测侧逐句算引用支撑率和幻觉率，并设门禁。运行时还缺「生成后逐句回验、无支撑则重答或拒答」的强制环节，正在补。 | 补 `meter_kb/rag_guard/hallucination.py`（其他 agent 在补）：生成后逐句回验 + 低支撑重答/拒答。 |
| 11 | 这个项目是基于 Claude Code / Codex 运行的吗？ | 有（明确结论） | 服务入口 `meter-kb-platform/ai-service/main.py`；Agent `meter_kb/agent.py:58-95`；多 Agent `meter_kb/multiagent/core.py:265-291` | 不是。运行时是我们自己的 FastAPI 服务加 `meter_kb` 包：Agent 用 LangChain `create_agent` / Deep Agents，多 Agent 用 LangGraph 状态机，检索用 llama_index + Milvus。Claude Code / Codex 只在开发阶段用来辅助写代码和跑测试，不参与线上推理。 | 无缺口。 |
| 12 | 用到了哪些 MCP？ | 有 | Server `meter_kb/mcp_server.py:92-160`（4 个 `@mcp.tool()`）；Client `meter_kb/mcp_client.py:81-232`（`MCPManager`）；配置 `meter_kb/config.py:167-194`；协议 `mcp==1.30.0`；清单工具 `meter_kb/interview_kit/mcp_inventory.py` | 用了一个自建 MCP Server（`meter-kb-tools`），暴露 4 个无状态纯规则工具：`check_protocol_frame`、`parse_protocol_frame`、`build_protocol_frame`、`calc_meter_error`。协议是 `mcp==1.30.0`，Client 用 `langchain-mcp-adapters` 的 `MultiServerMCPClient`，默认 stdio 部署、可切 streamable_http；断连会自动降级到本地同语义实现，工具名不变。 | 无缺口。可选：把检索类工具也 MCP 化（当前刻意留在本地，避免 retriever 闭包进独立进程）。 |
| 13 | 不同功能之间的 agent 模式是怎么选取的（ReAct 和状态机怎么区分）？ | 有 | ReAct `meter_kb/agent.py:58-95`；状态机 `meter_kb/multiagent/core.py:265-291`（`_route_after_supervisor` 迭代上限 `:254-262`）；选择指南 `meter_kb/interview_kit/agent_mode_guide.py` | 按任务特征选：单次或少次工具调用、路径由模型动态决定，用 ReAct；多角色协作、需要「评审-返工」闭环和终止条件，用状态机；步骤固定的产物生成，用工作流。项目里 ReAct 在 `agent.py`，状态机在 `multiagent/core.py`：supervisor 调度，research→write→review→revise→finalize，迭代到 3 次强制 finalize。 | 无缺口。 |
| 14 | PPT 生成为什么用状态机（面试官补充：这其实就是工作流）？ | 部分（概念有，本项目无 PPT 产物） | 模式对照 `meter_kb/interview_kit/agent_mode_guide.py`（`workflow` 行） | PPT 生成步骤固定：大纲→页面规划→逐页生成→排版校验，输入输出确定，本质是确定性 DAG 工作流，不需要模型每步动态决策。用工作流可复现、可控、易并行；硬套状态机也能跑，但状态机的价值在「多角色 + 返工」，PPT 不需要，所以面试官说「这其实就是工作流」是对的。 | 若后续做 PPT，新增独立 workflow 引擎（固定 DAG），不要塞进状态机。 |
| 15 | 用 AI 写代码时，你会去看它生成的代码吗？怎么保证质量？ | 有 | CI `.github/workflows/ci-python.yml`（ruff `--select E9,F63,F7,F82` + pytest + harness 冒烟）；测试 `tests/`（132 个 `test_` 函数）；规则化 CR `meter_kb/interview_kit/code_review.py` | 会看，而且分层把关：AI 生成的代码先过 ruff 正确性门禁和 pytest（132 个测试函数），再人工 review 设计、边界、异常和测试覆盖。团队 CR 的高频项我沉淀成了 `interview_kit/code_review.py`，能自动扫裸 except、硬编码密钥、SQL 拼接、TODO、重复块和过深嵌套。AI 只负责产出候选实现，合并前必须有人对行为和测试负责。 | 无缺口。可选：把 code_review 接进 CI 的 MR 评论机器人。 |
| 16 | 记忆是怎么实现的？短期记忆和长期记忆分别怎么做？ | 有 | 三层记忆 `meter_kb/memory/store.py:36-125`；后端工厂 `meter_kb/memory/runtime.py:17-41`；SQL Server checkpointer `meter_kb/memory/sql_checkpoint.py:106-414`；SQL Server 归档 `meter_kb/memory/sql_store.py:16-96`；配置 `meter_kb/config.py:130-133`；实测 `meter_kb/interview_kit/memory_probe.py` | 分三层：工作记忆用 LangGraph checkpointer（SQLite `checkpoints.db` 或 SQL Server `checkpoints` 表），按 `thread_id` 隔离、重启可恢复；归档层是 append-only jsonl（SQL Server 落 `chat_archive` 表），每轮原文全量落盘、可回溯；整理层每满 3+2 轮用 lite 模型摘要压缩，保留最近 2 轮原文，避免 token 膨胀。短期就是会话内消息列表，长期就是 checkpointer 加归档。 | 无缺口。 |
| 17 | 这个项目做了多长时间？ | 有（git 实测） | `git log`：首次提交 2026-12-17，最后一次 2026-12-24，共 29 次提交 | 以仓库 git 记录为准，是 12/17 到 12/24 约 8 天的密集开发、29 次提交。如果按「需求设计→开发→评测→部署」的完整口径讲，建议说 1 个月左右，请按真实情况校准。这段时间完成了双路召回、版本化索引、RAGAS 评测门禁、MCP、多 Agent 和三层记忆。 | 无缺口。面试前按真实起止时间校准口径。 |
| 18 | 实际工作中是怎么做 code review 的？ | 部分（人工 + CI，工具刚补） | CI `.github/workflows/ci-python.yml`；测试 `tests/`；规则化 CR `meter_kb/interview_kit/code_review.py`（`review_diff` / `review_repo`） | 实际工作里 CR 分四层：CI 自动门禁（ruff 正确性 + pytest）、人工 review（设计、边界、异常、测试）、规则化工具扫可机械化项、合并后复盘。工具负责裸 except、密钥、SQL 拼接、重复块、过深嵌套、TODO 这类高频项，人只复核 high/medium 和设计问题。我把这套规则做成了 `interview_kit/code_review.py`，可以直接对 diff 或目录跑。 | 已补 `meter_kb/interview_kit/code_review.py`。可选：接 MR 评论机器人、加团队自定义规则。 |

**现状统计**：有 11 条（1、4、5、6、7、11、12、13、15、16、17）；部分 5 条（3、8、10、14、18）；无 2 条（2、9）。
> 注：第 18 条「人工 + CI」已有，规则化工具本次新增，故标「部分」。

---

## 二、高频追问树（RAG 1~10 题，每题至少 3 层）

> 读法：`L1` 是第一层追问，`L2` 是面试官顺着 L1 的追问，`L3` 是继续深挖。每条给「应答思路」，可直接照着讲。

### Q1 双路召回
- **L1 为什么不用单一检索？**
  - 应答：稠密对精确 token（型号、规约号、故障码）不敏感，BM25 对语义改写和口语化不泛化，两者失效模式互补。
- **L2 RRF 怎么融合？为什么不用加权求和？**
  - 应答：RRF 按「1/(k+排名)」融合，只需要排名不需要分数；两路分数尺度不可比，加权要先归一化还要调参，RRF 更稳。
- **L3 混合检索效果怎么验证？**
  - 应答：固定评测集分别跑 dense-only / BM25-only / hybrid，对比 Recall@k、MRR、NDCG@k，再看 badcase 是「该召回没召回」还是「排序靠后」。
- **L4 中文分词用的什么？**
  - 应答：Milvus 内置 BM25 + `analyzer_params={"type":"chinese"}`，查询侧同一 analyzer，保证入库与查询分词一致。

### Q2 术语识别
- **L1 术语从哪来？**
  - 应答：人工维护的领域词表 + 文档标题/文件名保留原文；AI 抽取是待补能力。
- **L2 为什么必须人工确认？**
  - 应答：术语抽错会导致同义词扩展错误、精确匹配漏召回；白名单必须可信，不能由模型单方面决定。
- **L3 怎么落地？**
  - 应答：离线 LLM 抽候选 → 管理端人工确认 → 写白名单 → 检索时同义词扩展 + 精确 boost；落点 `rag_guard/terminology.py`。
- **L4 术语和意图什么关系？**
  - 应答：术语是实体/概念，服务查询改写；意图是用户目的，服务路由和澄清，两者不要混成一个模块。

### Q3 意图理解错
- **L1 什么算「理解错」？**
  - 应答：域外问题被知识库无关块劫持、一句话里混多个意图、口语化改写导致检索偏题。
- **L2 现在怎么兜？**
  - 应答：规则域判断 + 分流优先级（时间/投标/技能先拦）+ 域外 rerank 阈值 0.3，不够就转联网。
- **L3 阈值怎么定？**
  - 应答：用标注集画 rerank 分数分布取分界；实测无关约 0.00002~0.012、沾边约 0.12、高度相关约 0.99，所以 0.3 是偏保守的。
- **L4 还缺什么？**
  - 应答：LLM 意图分类 + 低置信度澄清反问；落点 `rag_guard/intent.py`。

### Q4 数据规模
- **L1 为什么只有 7 个文档？**
  - 应答：这是演示语料；生产按万级文档设计，架构上靠版本化全量重建 + 增量入库支撑。
- **L2 向量到底多少条？**
  - 应答：向量条数 = chunk 数，不是文档数；用 pymilvus 查 `meter_docs` 的 `count(*)`，本次环境未装 pymilvus 所以返回 None 并说明原因。
- **L3 切块多大？为什么？**
  - 应答：子块 1024 字、overlap 100，母块 2048 字；子母索引让检索命中子块、回答用母块，兼顾精度和上下文完整。
- **L4 扩容怎么扛？**
  - 应答：新版本全量构建后原子切换，旧版本保留可回滚；增量入库按 `rel_path` 去重，查询分页拉取。

### Q5 评测指标
- **L1 为什么上 RAGAS？**
  - 应答：BLEU/ROUGE 只看词面，RAGAS 用 LLM-as-judge 评语义层的忠实度和相关性，补词面指标的盲区。
- **L2 门禁怎么卡？**
  - 应答：faithfulness≥0.7、answer_relevancy≥0.7、context_precision/recall≥0.6、answer_correctness≥0.6、hallucinationRate≤0.4，任一违规即不通过。
- **L3 指标冲突怎么办？**
  - 应答：先看检索层定位问题，再看生成层；门禁按权重算 score，违规项列出，不靠单一总分掩盖问题。
- **L4 评测成本怎么控？**
  - 应答：并发 6、失败重试 3、judge 复用对话模型、结果落库做趋势对比，避免每次都全量重跑。

### Q6 评测集标准答案
- **L1 24 条够吗？**
  - 应答：覆盖核心业务分组，够做回归；生产建议扩到百条以上，并把线上 badcase 回灌。
- **L2 答案谁写的？**
  - 应答：人工按规程原文写，不用模型生成，避免循环论证。
- **L3 怎么防过拟合？**
  - 应答：分组统计 + 难度分层 + 定期新增用例；看分组通过率而不是只看总分。
- **L4 expectedDocs 怎么标？**
  - 应答：标入库文件名，检索指标按文件级排序算（同文件多块取最高分），和线上口径一致。

### Q7 文档格式
- **L1 为什么不用 .doc？**
  - 应答：OLE 二进制直接读是乱码，必须先转 docx，所以 `SUPPORTED_EXTS` 明确排除。
- **L2 解析失败怎么办？**
  - 应答：单文件失败不影响整批，记录后跳过或转人工；入库和附件解析是两条链路，互不影响。
- **L3 扫描版 PDF 呢？**
  - 应答：没有文本层，需要 OCR 或走视觉模型；当前靠视觉模型/人工兜底，是已知边界。
- **L4 大文件怎么处理？**
  - 应答：解析后超长截断 + 分块 + 版本化，避免单文件撑爆上下文和索引。

### Q8 图片表格
- **L1 图片怎么进检索？**
  - 应答：多模态模型先转文字描述（类型 + 文字 + 参数），描述进索引/上下文，原图留存。
- **L2 表格为什么弱？**
  - 应答：xlsx 只做了逐行文本化，表头关系丢失；docx/pdf 内嵌表格没结构化，是明确缺口。
- **L3 图表/公式呢？**
  - 应答：视觉模型描述 + 原文截图留存；公式建议保留 LaTeX/原文，不强行文本化。
- **L4 怎么评估抽取质量？**
  - 应答：人工抽检表格还原度、图片描述准确率，纳入入库质量分。

### Q9 内容审核
- **L1 审核什么？**
  - 应答：格式/编码、空文件、重复、敏感词、来源版权、质量分。
- **L2 谁审？**
  - 应答：自动规则先扫，人工抽检高风险项；入库前审，不等用户提问才发现。
- **L3 不合规怎么办？**
  - 应答：阻断或转人工；版本化保证可回滚，避免错误内容污染索引。
- **L4 和技能的人工确认有什么区别？**
  - 应答：内容审核在入库前，技能确认在执行前；一个是数据质量，一个是操作权限。

### Q10 防编造
- **L1 提示词能保证不编造吗？**
  - 应答：不能，提示词只是软约束；必须有检索侧和生成后的硬校验。
- **L2 运行时怎么硬校验？**
  - 应答：生成后逐句回验引用支撑率，低于阈值重答或拒答；落点 `rag_guard/hallucination.py`。
- **L3 引用怎么算？**
  - 应答：逐句与检索上下文做字符级最长匹配，匹配比例 ≥0.6 视为有支撑；纯来源标注行豁免。
- **L4 误杀怎么办？**
  - 应答：阈值可调、来源标注行豁免、人工抽检；把「拒答」和「编造」的代价分开评估。

### Q11~Q18 简版追问
- **Q11** 追问「那 Claude Code 用来干什么？」→ 开发期辅助写代码/跑测试，运行时零依赖。
- **Q12** 追问「MCP 挂了怎么办？」→ Client 超时降级到本地同语义实现，工具名不变，审计落 JSONL。
- **Q13** 追问「状态机会不会死循环？」→ 条件边带迭代上限，`iterations>=3` 强制 finalize。
- **Q14** 追问「工作流和状态机区别？」→ 工作流是固定 DAG，状态机是条件边 + 状态 + 终止条件。
- **Q15** 追问「AI 写的代码出 bug 谁负责？」→ 合并前人工对行为和测试负责，CI 是底线不是全部。
- **Q16** 追问「记忆会不会泄露？」→ 按 `thread_id` 隔离，删会话时 checkpointer 与归档一并清空。
- **Q17** 追问「一个人做的吗？」→ 按实际团队协作情况回答，重点讲清自己负责的模块。
- **Q18** 追问「CR 发现的问题怎么跟踪？」→ high 阻断合并，medium 建 issue，low 记录；规则可配置。

---

## 三、数据规模实测

> 统计口径：字符数按 UTF-8 解码后的 `len(text)` 计（中文 1 字 = 1 char，与切块/embedding 口径一致）；字节数是磁盘文件大小；向量条目数是 Milvus 集合里的 chunk 数，不是文档数。

### 3.1 实测结果（本次运行）

| 指标 | 数值 | 口径 |
| --- | --- | --- |
| 文档数 | **7** | `data/docs/` 下 `SUPPORTED_EXTS` 命中的文件数（当前全是 `.md`） |
| 总字符数 | **7417** chars | UTF-8 解码后 `len(text)` 求和 |
| 总字节数 | **15734** bytes | 磁盘文件大小求和（中文 UTF-8 ≈3 字节/字） |
| 平均每文件 | 1059.6 chars | 总字符数 / 文件数 |
| 最大文件 | 1655 chars（`DLT645通信规约.md`） | 单文件字符数 |
| 向量条目数 | **None（未测到）** | 本机未安装 `pymilvus`，且 Milvus 未启动；`vector_stats()` 返回 `rows=None` 并给出原因 |

### 3.2 复现命令

```bash
# 语料统计（纯标准库，可直接跑）
python -c "from meter_kb.interview_kit import corpus_stats; import json; print(json.dumps(corpus_stats(), ensure_ascii=False, indent=2))"

# 向量行数（需 pymilvus + Milvus 已启动）
python -c "from meter_kb.interview_kit import vector_stats; print(vector_stats())"

# 等价的原生 pymilvus 写法
python -c "from pymilvus import MilvusClient; c=MilvusClient(uri='http://localhost:19530', token='root:Milvus'); print(c.query(collection_name='meter_docs', filter='', output_fields=['count(*)'], limit=1))"
```

### 3.3 说明

- **文档数 ≠ 向量条目数**：一个文档会被切成多个 chunk（子块 1024 字 / overlap 100，母块 2048 字），向量条目数 = 子块数，通常远大于文档数。
- **为什么向量数是 None**：本次验证环境是 Python 3.11.9，未安装 `pymilvus` / `llama_index` / `langchain`；`vector_stats()` 按设计降级返回 `rows=None` 并说明原因，不抛异常。部署环境（`meter-kb-platform/ai-service/requirements.txt` 锁定 `pymilvus==2.6.18`）启动 Milvus 后即可查到真实行数。
- **生产口径**：按万级文档、百万级 chunk 设计；索引按版本全量重建 + 增量入库，查询按 `version` 过滤，回滚保留旧版本。

---

## 四、本次补齐的文件

| 文件 | 作用 | 对应面经 |
| --- | --- | --- |
| `INTERVIEW_MAPPING.md` | 本对照表 | 全部 |
| `meter_kb/interview_kit/code_review.py` | `review_diff` / `review_repo` 规则化 CR | 18 |
| `meter_kb/interview_kit/memory_probe.py` | 短期 + 长期记忆读写实测 | 16 |
| `meter_kb/interview_kit/agent_mode_guide.py` | react / 状态机 / 工作流选择 | 13、14 |
| `meter_kb/interview_kit/mcp_inventory.py` | MCP 工具清单静态解析 | 12 |
| `meter_kb/interview_kit/data_scale.py` | 语料与向量规模实测 | 4 |
| `meter_kb/interview_kit/__init__.py` | 统一导出 | — |
| `scripts/interview_demo.py` | 一条命令跑全部探针 | 全部 |

验证：

```bash
python -m py_compile meter_kb/interview_kit/*.py scripts/interview_demo.py
python scripts/interview_demo.py
```

---

## 五、追加两题（成本 / 并发）

### Q7 如何控制成本

- **L1 钱是怎么算出来的？**
  - 应答：LangChain callback 在每次调用结束时读真实 token 用量，按模型单价折算落库；多 Agent 图里另有一个 `CostLedger`，按模型拆分写回 `state.total_cost`，结构化输出拿不到 usage 时才用字符 ÷3 兜底并标记估算。落点 `token_meter/`、`usage.py`。
- **L2 上限怎么设？**
  - 应答：两道闸门——`max_iterations=10` 限调度轮次，单任务 `cost_limit=0.5 元` 兜底；每轮调度都检查，超了 terminate 并返回已完成部分。
- **L3 模型怎么分级？**
  - 应答：supervisor 用 72B 做路由/终止决策，write/review/revise 用 7B；实测单次运行 ¥0.0170 → ¥0.0111（-34.8%）。落点 `AGENT_TIERING` + `make_role_llm`。
- **L4 实测数字？**
  - 应答：正常一轮 7 次调用 / 26130 token / ¥0.0111；最坏 10 轮 ¥0.0828；字符估算会低估 44.5%。复现：`python scripts/demo_cost_control.py`，详见 `COST_CONTROL.md`。

### Q8 太多人同时访问 Agent 怎么办

- **L1 之前出过什么问题？**
  - 应答：只按 IP 限流，反向代理后全站共用一个 20 req/s 的桶，40 并发压测只有 8.25% 成功；且没有并发上限，200 个 Agent 会全撞向只有 8 个并发能力的下游。
- **L2 怎么改？**
  - 应答：限流改按 `X-User-Id`（每人 10 req/s、突发 20）+ 全局 300 req/s；重接口单独舱壁池（同时 8 个，排队 3 秒，超时 503 + Retry-After）；单用户最多 2 个并发；轻接口 64 的池；健康检查豁免。
- **L3 压测结果？**
  - 应答：装舱壁后下游 503 从 128/160/176 降到 0，c=50 时 100% 成功、p99 2.13 秒；真实服务 40 用户 400 请求 100% 成功、402 rps。
- **L4 怎么调参 / 扩容？**
  - 应答：排队超时试过 1/3/5 秒（32% / 81.5% / 100% 成功，p99 1.26/3.28/4.04 秒），取 3 秒；单用户并发 1/2/4 取 2；多副本需要 Redis 分布式限流，现在先做对单进程。详见 `CONCURRENCY.md`，复现 `python benchmark/bench_concurrency.py`。
