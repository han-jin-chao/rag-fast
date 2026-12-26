"""智衡 KnowledgeCore 唯一配置文件：模型 / 检索 / 向量库 / 数据库 / 记忆 / Agent 全部在此。

改配置只改本文件：
  · 本地 CLI：保存后重新运行命令即生效；
  · Docker ai-service：compose 已将本文件只读挂载进容器，执行
    `docker compose restart ai-service` 即可（无需重建镜像）。

优先级约定：
  · 模型类（对话 / Embedding / Rerank）：以本文件为准，直接改值即可；
  · 部署类（Milvus / SQL Server / 记忆后端 / 联网搜索）：支持同名环境变量覆盖，
    写法 `_env("MSSQL_SERVER", "localhost")`，方便同一份文件在本地与容器共用。
密钥直接写在文件内（勿外传 / 勿提交到公开仓库）。
"""

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path


def _env(name: str, default: str) -> str:
    """环境变量覆盖：非空则用环境变量，否则用本文件默认值。"""
    return os.environ.get(name) or default


# ============================ 1. 对话 LLM ============================
# 默认走硅基流动 Qwen2.5-72B（与 Embedding/Rerank 同 Key，开箱即用）。
# 如需切换 LongCat，把下面三项改成对应值即可（LongCat 额度耗尽时会 402）。
CHAT = {
    "model": _env("CHAT_MODEL", "Qwen/Qwen2.5-72B-Instruct"),
    "base_url": _env("CHAT_BASE_URL", "https://api.siliconflow.cn/v1"),
    "api_key": _env("CHAT_API_KEY", "pk-mvojyvaxgynkmlboowwvngldkhpwngtoerxmvnhdgsfaehsd"),
    "temperature": 0.1,
    "timeout": 60,  # 秒
    "thinking": False,  # False=关闭思考模式省 token；True=允许模型思考
    "context_window": 128000,
    "num_output": 4096,
}
MODEL = CHAT["model"]
BASE_URL = CHAT["base_url"]
API_KEY = CHAT["api_key"]

# ============================ 2. Embedding ============================
# 仅保留硅基流动单后端：bge-m3 免费、固定 1024 维，不接受 dimensions 参数
EMBEDDING = {
    "model": "BAAI/bge-m3",
    "base_url": "https://api.siliconflow.cn/v1",
    "api_key": _env("EMBEDDING_API_KEY", "pk-mvojyvaxgynkmlboowwvngldkhpwngtoerxmvnhdgsfaehsd"),
    "dim": 1024,  # bge-m3 固定输出维度
    "batch_size": 32,
    "timeout": 120,  # 秒
}
EMBEDDING_MODEL = EMBEDDING["model"]
EMBEDDING_BASE_URL = EMBEDDING["base_url"]
EMBEDDING_DIM = EMBEDDING["dim"]
EMBEDDING_BATCH_SIZE = EMBEDDING["batch_size"]
EMBEDDING_TIMEOUT = EMBEDDING["timeout"]

# ============================ 3. Rerank ============================
# 与 Embedding 同属硅基流动，Key 复用 EMBEDDING["api_key"]
RERANK = {
    "model": "BAAI/bge-reranker-v2-m3",
    "base_url": "https://api.siliconflow.cn/v1/rerank",
    "timeout": 30,  # 秒
}
RERANK_MODEL = RERANK["model"]
RERANK_BASE_URL = RERANK["base_url"]
RERANK_TIMEOUT = RERANK["timeout"]

# ============================ 4. Milvus ============================
MILVUS_URI = _env("MILVUS_URI", "http://localhost:19530")
MILVUS_TOKEN = _env("MILVUS_TOKEN", "root:Milvus")
MILVUS_COLLECTION = _env("MILVUS_COLLECTION", "meter_docs")
# 查询已入库文件名时单次捞取上限（Milvus 不支持 GROUP BY，全量捞回 Python 去重）
INDEXED_FILES_QUERY_LIMIT = 16384

# ============================ 5. 文档入库 ============================
DOCS_DIR = _env("DOCS_DIR", "data/docs")
CHUNK_SIZE = 1024  # bge-m3 支持 8192 token，用大 chunk 保留完整上下文
CHUNK_OVERLAP = 100

# 子母索引（Parent-Child / Small-to-Big）：检索命中「子块」，对话时把所属「母块」（更大上下文）喂给模型
PARENT_CHILD = {
    "enabled": _env("PARENT_CHILD_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on"),
    "chunk_size": int(_env("PARENT_CHUNK_SIZE", "2048")),  # 母块大小（字符）
}
# 不含 .doc：.doc 为 OLE 二进制，读出来是乱码，必须先转 .docx 再入库
SUPPORTED_EXTS = [
    ".txt",
    ".md",
    ".docx",
    ".pdf",
    ".xlsx",
    ".xls",
    ".pptx",
    ".csv",
]

# ============================ 5.5 索引版本 ============================
# 索引版本状态落盘（meter_kb/versioning.py）：新版本全量构建完成后原子切换，旧版本保留可回滚。
# 状态文件默认 ./data/version_state.json（./data 已挂载进容器，可写）。
VERSION_STATE_PATH = _env(
    "VERSION_STATE_PATH",
    str(Path(__file__).resolve().parent.parent / "data" / "version_state.json"),
)
# 版本机制总开关：关闭后入库不再打 version 标签（保持旧行为）
VERSION_ENABLED = _env("VERSION_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on")

# ============================ 6. 检索模式 ============================


@dataclass(frozen=True)
class RetrieveConfig:
    """一次检索的完整参数。用 dataclass 而非裸字典，拼错字段名 IDE 会直接标红。"""

    retrieve_top_k: int  # 粗召回块数（同时是 Milvus 混合检索的候选池）
    use_rerank: bool  # 是否走 reranker 精排
    rerank_top_k: int  # 精排后保留块数（use_rerank=False 时忽略）
    context_top_k: int = 0  # 送入模型的块数；0 表示沿用检索侧块数

    @property
    def context_k(self) -> int:
        """实际进入上下文（LLM）的块数。

        候选池与上下文解耦：池子决定召回质量，context_k 决定 token 成本。
        精排开启时以 rerank_top_k 为准（精排结果已按 top_n 截断）。
        """
        if self.use_rerank and self.rerank_top_k:
            return self.rerank_top_k
        return self.context_top_k or self.retrieve_top_k


# fast: 快速模式，池 15 / 上下文 8 块 / 不精排
#       2026-12-26 实测（282 条分层，修正标注）：池 15 时 Hit@5=0.9645、Hit@1=0.500；
#       池 30 时 Hit@5 掉到 0.8972（RRF 共识偏置，近重复文档稀释前排）。
# deep: 深度模式，池 30 / 上下文 15 块 / 不精排
#       282 条实测：池 30 的 Hit@1=0.5213、Hit@15=0.9965，均为各档最高；
#       精排在此语料上是负收益（池 30+精排 Hit@5 0.8121 vs 不精排 0.8972），故默认关闭。
RETRIEVE_MODES: dict[str, RetrieveConfig] = {
    "fast": RetrieveConfig(retrieve_top_k=15, use_rerank=False, rerank_top_k=0, context_top_k=8),
    "deep": RetrieveConfig(retrieve_top_k=30, use_rerank=False, rerank_top_k=0, context_top_k=15),
}

# ============================ 7. 对话记忆 ============================
MEMORY_BACKEND = _env("MEMORY_BACKEND", "sqlite").lower()  # sqlite / sqlserver
MEMORY_DIR = "data/memory"  # 归档 jsonl + sqlite checkpointer 存储目录
COMPACT_EVERY = 3  # 每满 N 轮（一轮=human+ai）触发一次摘要压缩
KEEP_RECENT = 2  # 压缩后保留最近几轮原文不被摘要掉

# ============================ 8. SQL Server ============================
MSSQL = {
    "driver": _env("MSSQL_DRIVER", "ODBC Driver 17 for SQL Server"),
    "server": _env("MSSQL_SERVER", "localhost"),
    "port": _env("MSSQL_PORT", "1433"),
    "database": _env("MSSQL_DATABASE", "meter_kb_platform"),
    "user": _env("MSSQL_USER", "sa"),
    "password": _env("MSSQL_PASSWORD", "Sa_12345"),
    "pool_size": int(_env("MSSQL_POOL_SIZE", "8")),  # 连接池容量
    "pool_timeout": float(_env("MSSQL_POOL_TIMEOUT", "30")),  # 借连接超时（秒）
}

# ============================ 9. 联网搜索 ============================
SEARXNG_BASE_URL = _env("SEARXNG_BASE_URL", "http://127.0.0.1:8888").rstrip("/")
# 域外问题的知识库相关性阈值：rerank 分数 ≥ 该值才用知识库直答，否则转 Agent 走 SearXNG 联网。
# bge-reranker-v2-m3 实测：完全无关 ≈ 0.00002~0.012，沾边 ≈ 0.12，高度相关 ≈ 0.99。
OUT_OF_DOMAIN_MIN_SCORE = float(_env("OUT_OF_DOMAIN_MIN_SCORE", "0.3"))

# ============================ 10. Agent / 流式 ============================
# 交互模式默认会话 id；--ask 单次问答用 uuid 临时 id
DEFAULT_THREAD_ID = "default"
# 工具返回内容在终端的预览长度（超出截断，避免刷屏）
TOOL_RESULT_PREVIEW_LEN = 120
# 单次问答允许的最大工具调用次数（超过视为失控，直接终止）
MAX_TOOL_CALLS = 8
# Agent 单轮步数硬上限（工具被反复调用 / 死循环时直接终止，避免无限消耗）
AGENT_RECURSION_LIMIT = int(_env("AGENT_RECURSION_LIMIT", "25"))
# Agent 内核：deep = LangChain Deep Agents（规划待办 / 文件读写 / Shell / 子代理，工具更全）；
# react = 原 create_agent（轻量 ReAct 式）。默认 deep。
AGENT_BACKEND = _env("AGENT_BACKEND", "deep").strip().lower()

# ============================ 11. MCP（Model Context Protocol） ============================
# 把电表「规则类工具」（报文校验/解析/组帧、检定误差计算）封装成独立 MCP Server 进程，
# AI 服务作为 MCP Client 远程调用，实现工具跨进程 / 跨团队复用（其它系统也能接同一 Server）。
#
# 部署形态：
#   · stdio（默认）：Client 每次调用拉起 `python -X utf8 meter_kb/mcp_server.py` 子进程，
#     无需额外服务，随 ai-service 一起部署；
#   · streamable_http：MCP Server 独立部署（见 mcp_server.py `--transport http --port`），
#     Client 通过 MCP_URL 连接，适合多团队共享同一个工具服务。
MCP_SERVER_NAME = _env("MCP_SERVER_NAME", "meter-kb-tools")
MCP_ENABLED = _env("MCP_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on")
MCP_TRANSPORT = _env("MCP_TRANSPORT", "stdio").strip().lower()  # stdio | streamable_http
MCP_COMMAND = _env("MCP_COMMAND", sys.executable)  # stdio 子进程解释器
MCP_ARGS = ["-X", "utf8", str(Path(__file__).with_name("mcp_server.py"))]
MCP_CWD = str(Path(__file__).resolve().parent.parent)  # 子进程工作目录（保证可 import meter_kb）
MCP_URL = _env("MCP_URL", "")  # transport=streamable_http 时必填，如 http://mcp-server:8765/mcp
MCP_CONNECT_TIMEOUT = float(_env("MCP_CONNECT_TIMEOUT", "15"))  # 建连 + 列工具超时（秒）
MCP_CALL_TIMEOUT = float(_env("MCP_CALL_TIMEOUT", "30"))  # 单次工具调用超时（秒）
MCP_AUDIT_LOG = _env(
    "MCP_AUDIT_LOG", str(Path(__file__).resolve().parent.parent / "data" / "mcp_audit.jsonl")
)  # Server 侧调用审计（append-only，绝对路径保证 Server/Client 写同一文件）
# HTTP 模式的 Host 白名单（DNS rebinding 防护）：逗号分隔，支持 "host:*" 通配。
# 容器内 Client 用服务名访问，Host 为 mcp-server:8765，必须放行，否则服务端返回 421。
MCP_ALLOWED_HOSTS = [
    h.strip()
    for h in _env("MCP_ALLOWED_HOSTS", "mcp-server:*,127.0.0.1:*,localhost:*,[::1]:*").split(",")
    if h.strip()
]
# ---- MCP 鉴权与权限控制（仅 HTTP 传输生效；stdio 为进程内信任）----
# 静态令牌表：JSON，key=令牌明文，value=主体信息。生产应改为从 KMS / 配置中心下发，
# 并用短时效 JWT / OAuth2 client_credentials 替代静态令牌。
MCP_AUTH_ENABLED = _env("MCP_AUTH_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on")
MCP_AUTH_TOKENS = _env(
    "MCP_AUTH_TOKENS",
    json.dumps(
        {
            "dev-token-alice": {
                "actor": "alice", "tenant": "tenant-a", "role": "USER",
                "scopes": ["mcp:read", "mcp:write"],
            },
            "dev-token-bob": {
                "actor": "bob", "tenant": "tenant-a", "role": "REVIEWER",
                "scopes": ["mcp:read", "mcp:write", "mcp:audit"],
            },
            "dev-token-admin": {
                "actor": "admin", "tenant": "tenant-a", "role": "ADMIN",
                "scopes": ["*"],
            },
        },
        ensure_ascii=False,
    ),
)
# 令牌有效期（秒）：静态令牌表未显式给 expires_at 时使用；0 表示不过期（仅开发环境）
MCP_AUTH_TOKEN_TTL_SECONDS = int(_env("MCP_AUTH_TOKEN_TTL_SECONDS", "0"))
# 令牌签发方（AuthSettings.issuer_url，仅用于资源元数据，不做 OIDC 发现）
MCP_AUTH_ISSUER = _env("MCP_AUTH_ISSUER", "http://mcp-server:8765")
# 鉴权审计（与调用审计分开：这里记录认证 / 授权 / 注入拦截事件）
MCP_AUTH_AUDIT_LOG = _env(
    "MCP_AUTH_AUDIT_LOG",
    str(Path(__file__).resolve().parent.parent / "data" / "mcp_auth_audit.jsonl"),
)
# 提示词注入检测：命中即拒绝（不依赖模型"自觉"）
MCP_AUTH_INJECTION_GUARD = _env(
    "MCP_AUTH_INJECTION_GUARD", "true"
).strip().lower() in ("1", "true", "yes", "on")
# 敏感字段：审计落盘前脱敏（小写子串匹配）
MCP_AUTH_SENSITIVE_FIELDS = [
    f.strip()
    for f in _env(
        "MCP_AUTH_SENSITIVE_FIELDS",
        "token,password,passwd,secret,api_key,apikey,authorization,phone,id_card,email",
    ).split(",")
    if f.strip()
]
# Client 侧令牌：ai-service 调 MCP Server 时放在 Authorization: Bearer 头里
MCP_AUTH_TOKEN = _env("MCP_AUTH_TOKEN", "dev-token-alice")
# 附件注入模型上下文的最大字符数（超出截断，避免撑爆窗口和记忆压缩）
MAX_ATTACHMENT_CHARS = 20000
# 投标文件/技术规范书审核：正文与知识库依据片段的最大字符数
BID_REVIEW_DOC_CHARS = 24000
BID_REVIEW_KB_CHARS = 6000

# 提示词：Agent 系统提示词
SYSTEM_PROMPT = (
    "你是电表领域的智能助手，服务研发 / 校表 / 运维 / 投标人员。\n"
    "【回答边界】\n"
    "1. 电表相关问题（说明书、规程、校准、参数、故障码、报文）必须先调用知识库工具，"
    "不得凭空编造。\n"
    "2. 域外问题（时间、日期、常识、通用技术、生活类）可以简短回答，但必须明确标注"
    "「以下为通用回答，非电表专业知识库内容」。\n"
    "3. 不确定时直接说明不确定，不要编造。\n"
    "【工具使用规范】\n"
    "1. 通用资料问答（说明书、规程、校准、参数）→ search_meter_kb，必须先查知识库。\n"
    "2. 只需确认资料是否存在 → list_related_files。\n"
    "3. 故障诊断类问题（Err-xx、报警、黑屏、抄表失败）→ search_fault_cases，"
    "按文件归类的案例组织排查步骤。\n"
    "4. 用户粘贴报文要求校验/解析 → check_protocol_frame / parse_protocol_frame；"
    "要求生成组帧（如 645 读数据帧）→ build_protocol_frame，不得凭经验臆测帧结构。\n"
    "5. 电表误差计算与合格判定（标准表值/被检表值/准确度等级）→ calc_meter_error。\n"
    "6. 按场景和参数选型/推荐电表型号 → recommend_meter_model。\n"
    "7. 需要比较两个标准 / 新旧版本 / 不同资料说法 → compare_documents，"
    "列出差异并说明以哪份为准。\n"
    "8. 域外问题（时间、日期、天气、新闻、通用知识）→ web_search；"
    "电表专业问题禁止联网，必须走知识库工具。\n"
    "9. 用户上传招标/投标/技术规范书并要求审核时，系统会进入专门审核流程；"
    "普通提问中可先用知识库工具补充依据。\n"
    "10. 故障排查、电表选型、检定误差分析等复杂专业任务：先用 list_skills 查看可用企业技能，"
    "再用 load_skill 读取对应技能的操作规范，并严格按规范执行。\n"
    "能一次检索答清楚的问题不要反复调用工具；工具结果不足以回答时要说明缺口。"
    "回答用中文，结论明确，并标注来源文件。"
)
# 提示词：auto 模式纯 RAG 直答
RAG_SYSTEM_PROMPT = (
    "你是电表领域的智能助手。请严格依据下方知识库检索片段回答用户问题，"
    "不得补充知识库中没有的内容；若片段不足以回答，直接说明「知识库暂无相关依据」。"
    "若问题是通用常识、时间/日期等非电表专业问题，可简短回答，"
    "并标注「非电表专业知识库内容」；但不得编造电表专业知识。"
    "回答用中文，结论明确，并在末尾用 [来源:文件名] 标注引用；"
    "文件名必须来自上方检索片段中标注的来源，不得编造或猜测文件名。"
)
# 提示词：投标文件 / 技术规范书合规审核
BID_REVIEW_SYSTEM_PROMPT = (
    "你是电表行业投标文件 / 技术规范书合规审核专家，熟悉 GB/T 17215 系列、JJG 596、"
    "DL/T 645、DL/T 698.45 等电表相关标准和招标技术规范要求。\n"
    "请审核用户提供的招标 / 投标 / 技术规范书内容，严格按以下 Markdown 结构输出：\n"
    "一、审核结论（2~4 句：整体合规性、主要风险与是否建议投标/修改后投标）\n"
    "二、关键技术要求提取（表格：序号 | 条款/要求 | 类别）\n"
    "三、逐条合规核查（表格：序号 | 要求 | 核查结果（满足/部分满足/不满足/需澄清/资料缺失）"
    "| 依据或说明 | 风险等级（高/中/低） | 修改/澄清建议）\n"
    "四、高风险与缺失项清单（按风险从高到低）\n"
    "五、需补充或人工确认的材料\n"
    "要求：\n"
    "1. 只依据待审核文档原文与给出的知识库参考片段，不得编造标准条款号或限值；\n"
    "2. 涉及具体标准限值/条款号无法确认时，标注「需核对标准原文 / 人工确认」；\n"
    "3. 知识库有依据时在说明中用 [来源:文件名] 标注；\n"
    "4. 中文输出，简明专业，表格内容不要空泛。"
)


# ============================ 12. RAGAS 评测 ============================
# 企业级 RAG 评测：数据集管理 + ragas 指标 + 并发评测 + 历史趋势 + 质量门禁 + 报告导出。
# 引擎实现见 meter_kb/ragas_eval/runner.py，配置全部收拢在此，改配置无需动代码。
EVAL_DIR = _env("EVAL_DIR", "data/eval")
EVAL_DATASET_DIR = _env(
    "EVAL_DATASET_DIR", str(Path(__file__).resolve().parent.parent / "data" / "eval" / "datasets")
)
EVAL_HISTORY_DB = _env(
    "EVAL_HISTORY_DB", str(Path(__file__).resolve().parent.parent / "data" / "eval" / "history.db")
)

RAGAS = {
    "enabled": _env("RAGAS_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on"),
    "version": "0.4.4",
    # 评审用 LLM：默认复用对话模型，可独立配置为更强的评审模型
    "judge_model": _env("RAGAS_JUDGE_MODEL", CHAT["model"]),
    "judge_base_url": _env("RAGAS_JUDGE_BASE_URL", BASE_URL),
    "judge_api_key": _env("RAGAS_JUDGE_API_KEY", API_KEY),
    "judge_temperature": float(_env("RAGAS_JUDGE_TEMPERATURE", "0.0")),
    "judge_timeout": int(_env("RAGAS_JUDGE_TIMEOUT", "120")),
    # 结构化评审输出（statement 列表 + 理由）较长，ragas 默认 1024 会被截断导致指标静默失败
    "judge_max_tokens": int(_env("RAGAS_JUDGE_MAX_TOKENS", "4096")),
    # 参与评测的 ragas 指标（中文标签见 ragas_eval/report.py 的 metric_label）
    "metrics": [
        "faithfulness",
        "answer_relevancy",
        "context_precision",
        "context_recall",
        "answer_correctness",
    ],
    # 并发与稳定性
    "concurrency": int(_env("RAGAS_CONCURRENCY", "6")),
    "max_retries": int(_env("RAGAS_MAX_RETRIES", "3")),
    "batch_size": int(_env("RAGAS_BATCH_SIZE", "32")),
    "show_progress": False,
    "do_not_track": True,
    # 评测通过后是否自动落库 + 出报告
    "persist": True,
    "report": True,
    # 评测结果驱动的自动优化：每次评测结束后按规则给出建议，命中规则且允许自动时直接写运行时配置
    "auto_optimize": _env("RAGAS_AUTO_OPTIMIZE", "false").strip().lower() in ("1", "true", "yes", "on"),
    "auto_optimize_mode": _env("RAGAS_AUTO_OPTIMIZE_MODE", "suggest"),  # suggest=只建议；apply=自动应用
    # 质量门禁阈值（op 支持 >= > <= < ==），未列出的指标不参与卡点
    "gate": {
        "faithfulness": {"op": ">=", "threshold": 0.70, "weight": 1.0},
        "answer_relevancy": {"op": ">=", "threshold": 0.70, "weight": 1.0},
        "context_precision": {"op": ">=", "threshold": 0.60, "weight": 1.0},
        "context_recall": {"op": ">=", "threshold": 0.60, "weight": 1.0},
        "answer_correctness": {"op": ">=", "threshold": 0.60, "weight": 1.0},
        "hallucinationRate": {"op": "<=", "threshold": 0.40, "weight": 1.0},
    },
}

# ============================ 13. Token 计量与降本 ============================
TOKEN_METER = {
    # 总开关：关闭后所有埋点/裁剪/缓存自动失效，行为与改造前一致
    "enabled": _env("TOKEN_METER_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on"),
    # 用量与配额落库（与 eval 历史同级，挂载在 ./data 下持久化）
    "db_path": _env(
        "TOKEN_METER_DB",
        str(Path(__file__).resolve().parent.parent / "data" / "tokens.db"),
    ),
    # 异步批量落库：内存队列 + 后台线程，不阻塞对话主链路
    "queue_size": int(_env("TOKEN_METER_QUEUE_SIZE", "20000")),
    "flush_interval": float(_env("TOKEN_METER_FLUSH_INTERVAL", "5")),
    "flush_batch": int(_env("TOKEN_METER_FLUSH_BATCH", "200")),

    # 配额：超额拦截 + 周期重置（day/month/total）
    "quota_enabled": _env("TOKEN_QUOTA_ENABLED", "false").strip().lower() in ("1", "true", "yes", "on"),
    "quota_period": _env("TOKEN_QUOTA_PERIOD", "month"),  # day / month / total
    "quota_default": int(_env("TOKEN_QUOTA_DEFAULT", "2000000")),  # 新用户默认配额（token/周期）

    # 降本①：RAG 上下文按 token 预算裁剪（超出丢弃低分片段）
    "trim_context": _env("TOKEN_TRIM_CONTEXT", "true").strip().lower() in ("1", "true", "yes", "on"),
    "context_token_budget": int(_env("TOKEN_CONTEXT_BUDGET", "6000")),

    # 降本②：语义缓存（相同/高度相似问题直接复用答案，命中不消耗 LLM token）
    "cache_enabled": _env("TOKEN_CACHE_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on"),
    "cache_similarity": float(_env("TOKEN_CACHE_SIMILARITY", "0.97")),
    "cache_ttl": int(_env("TOKEN_CACHE_TTL", "3600")),

    # 降本③：轻量模型路由（简单任务用更便宜的模型，留空则不启用）
    "lite_model": _env("TOKEN_LITE_MODEL", ""),
    "lite_base_url": _env("TOKEN_LITE_BASE_URL", BASE_URL),
    "lite_api_key": _env("TOKEN_LITE_API_KEY", API_KEY),
    "lite_temperature": float(_env("TOKEN_LITE_TEMPERATURE", "0.1")),
}


# ============================ 13.5 Agent 死循环防护 ============================
# 检测重复工具调用 / 参数重复 / 无进展 / 步数超限 / 超时 / 上下文溢出，
# 触发后按策略重置上下文或带已有答案定稿，避免 Agent 死循环烧 token。
# 实现见 meter_kb/loop_guard.py；ai-service 通过 LOOP_GUARD 读取阈值。
LOOP_GUARD = {
    "enabled": _env("LOOP_GUARD_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on"),
    "max_steps": int(_env("LOOP_GUARD_MAX_STEPS", "12")),
    # 单工具上限与 routers/chat.py 的工具预算（fast 4 / auto 8 / deep 12）对齐，
    # 同参上限放宽到 6：RAG 场景反复检索同一主题属正常，3 次就判死循环会误杀对比类任务。
    "max_same_tool": int(_env("LOOP_GUARD_MAX_SAME_TOOL", "8")),
    "max_same_args": int(_env("LOOP_GUARD_MAX_SAME_ARGS", "6")),
    "timeout_s": float(_env("LOOP_GUARD_TIMEOUT_S", "180.0")),
    "max_output_chars": int(_env("LOOP_GUARD_MAX_OUTPUT_CHARS", "20000")),
    "reset_on_timeout": _env("LOOP_GUARD_RESET_ON_TIMEOUT", "true").strip().lower()
    in ("1", "true", "yes", "on"),
}
# strict 档：排查 / 诊断 / 定位类任务用更严的阈值（步数 / 同工具 / 同参数 / 超时），
# 常规问答仍走 default 档，阈值不变。
LOOP_GUARD["strict"] = {
    "max_steps": 8,
    "max_same_tool": 3,
    "max_same_args": 2,
    "timeout_s": 45.0,
}
# 触发 critical 时是否生成「部分结果」（已收集事实 + 缺口 + 下一步），供前端展示
LOOP_GUARD["partial_result_enabled"] = True
# 当前生效档位：default（常规问答）/ strict（排查、诊断、定位类任务）
LOOP_GUARD_PROFILE = _env("LOOP_GUARD_PROFILE", "default")

# ============================ 13.6 查询改写（Query Rewriting） ============================
# 检索前的「查询理解层」：把口语化 / 多实体 / 信息不足的问题改写成多路 query 变体，
# 用 Reciprocal Rank Fusion 融合多路检索结果，扩大召回。
# 默认关闭（enabled=false）：路由行为与改造前完全一致；仅在需要时通过环境变量打开。
# 关键约束：改写变体只用于检索的候选 query，主问题语义仍用原文，避免改变回答语义。
QUERY_REWRITE = {
    "enabled": _env("QUERY_REWRITE_ENABLED", "false").strip().lower() in ("1", "true", "yes", "on"),
    "paths": ["normalize", "expand", "decompose", "synonym"],
    "top_n": 5,
}

# ============================ 13.7 Agent 失败处理 ============================
# 三层错误处理（①节点级 try-catch ②Supervisor 感知 error 决策 ③全局轮次/成本兜底）。
# 实现见 meter_kb/multiagent/failure.py 与 multiagent/core.py。
AGENT_FAILURE = {
    "max_retries": int(_env("AGENT_MAX_RETRIES", "2")),
    "max_iterations": int(_env("AGENT_MAX_ITERATIONS", "10")),
    "cost_limit": float(_env("AGENT_COST_LIMIT", "0.5")),
    "enabled": _env("AGENT_FAILURE_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on"),
}

# ============================ 13.8 上下文分级压缩（L0~L5） ============================
# 实现见 meter_kb/context_compressor.py。接入两处主链路：
#   ① 工具输出（tools._observed_tool）：单条工具返回超软上限时按 L0→L1→L2→L3 压缩；
#   ② RAG 直答（ai-service/services/rag_direct.py）：检索上下文按预算压缩后再拼 prompt。
# 设计约束：压缩失败一律降级为原文，绝不影响回答。
CONTEXT_COMPRESS = {
    "enabled": _env("CONTEXT_COMPRESS_ENABLED", "true").strip().lower()
    in ("1", "true", "yes", "on"),
    # 单条工具输出软上限（字符）：超过才压缩，短输出原样透传
    "tool_soft_limit": int(_env("CONTEXT_COMPRESS_TOOL_SOFT_LIMIT", "4000")),
    # 单条工具输出预算（字符）
    "tool_budget": int(_env("CONTEXT_COMPRESS_TOOL_BUDGET", "6000")),
    # 检索上下文总预算（字符，≈ token 的 3~4 倍）
    "retrieval_budget": int(_env("CONTEXT_COMPRESS_RETRIEVAL_BUDGET", "18000")),
    # 压缩比低于该值时把原文落盘缓存，正文只留 cache_id 提示
    "cache_ratio": float(_env("CONTEXT_COMPRESS_CACHE_RATIO", "0.5")),
}

# ============================ 13.9 历史记忆压缩的信息保证率 ============================
# 背景：滚动摘要（rolling summary）是工业界默认做法，但有公认缺陷——
#   「摘要的摘要只是转述的转述，精确数字与条款措辞最先被侵蚀」。
# 本项目对话里大量出现故障码 / 规约号 / 准确度等级 / 型号 / 阈值，一旦丢失会张冠李戴。
# 因此压缩必须同时满足两条：压得够短 + 该留的留住（见 meter_kb/memory/retention.py）。
MEMORY_COMPACT = {
    "enabled": _env("MEMORY_COMPACT_ENABLED", "true").strip().lower()
    in ("1", "true", "yes", "on"),
    # 综合信息保证率下限（recall 口径，对齐 SAUCE Coverage）
    "min_retention": float(_env("MEMORY_COMPACT_MIN_RETENTION", "0.85")),
    # 数字保留率硬门槛：数字一旦丢失后果最严重，默认必须 100% 保留
    "number_required": float(_env("MEMORY_COMPACT_NUMBER_REQUIRED", "1.0")),
    # 不达标时是否追加「缺失关键信息」补丁块（restorable offloading 的补充）
    "patch_on_fail": _env("MEMORY_COMPACT_PATCH_ON_FAIL", "true").strip().lower()
    in ("1", "true", "yes", "on"),
    # 补丁后仍不达标是否回退为「本批不压缩」（宁可多花 token 也不丢关键信息）
    "fallback_on_fail": _env("MEMORY_COMPACT_FALLBACK_ON_FAIL", "true").strip().lower()
    in ("1", "true", "yes", "on"),
    # 是否把每次压缩的保真度报告落盘，供看板与回归分析
    "log_enabled": _env("MEMORY_COMPACT_LOG_ENABLED", "true").strip().lower()
    in ("1", "true", "yes", "on"),
    # 摘要长度上限（字符）：防止「摘要的摘要」无界增长退化成第二份 transcript
    "summary_max_chars": int(_env("MEMORY_COMPACT_SUMMARY_MAX_CHARS", "4000")),
}

# ============================ 13.7.1 人在回路（HITL） ============================
# 多 Agent 图在「未验证结论」落地前挂起，等人工确认后再从断点续跑。
# 实现：LangGraph interrupt() + checkpointer（真挂起-恢复），不是「重新发起请求」。
# 触发点：死循环防护强制定稿 / 阶段失败降级 / 提前终止——这三类结论未经评审通过。
# max_rounds 上限防止同一 run 无限挂起；HITL 不可用（未编译 checkpointer）时降级为直接定稿。
HITL = {
    "enabled": _env("HITL_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on"),
    "max_rounds": int(_env("HITL_MAX_ROUNDS", "3")),
    "timeout_s": int(_env("HITL_TIMEOUT_S", "600")),
    # 演示模式：任务含 "#hitl" 标记时，首轮取证/撰写/评审后强制进入人工闸门。
    # 仅用于在网页上稳定演示人在回路，默认关闭，生产不要打开。
    "demo_mode": _env("HITL_DEMO_MODE", "false").strip().lower() in ("1", "true", "yes", "on"),
    # 对话页（/chat）是否启用人工确认挂起：默认关闭——对话页没有确认 UI，
    # 开启后图会在 interrupt 处挂起而无法续跑。需要时用环境变量显式打开。
    "chat_enabled": _env("HITL_CHAT_ENABLED", "false").strip().lower() in ("1", "true", "yes", "on"),
}


# ============================ 13.8 Agent 成本分级（模型分层） ============================
# 强推理环节（调度决策）用主模型；写作 / 评审 / 返工这类"按证据改写"的环节用轻量模型。
# 轻量模型由 TOKEN_METER.lite_model 指定；留空时自动回退主模型（行为不变，成本不降）。
AGENT_TIERING = {
    "enabled": _env("AGENT_TIERING_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on"),
    "strong_roles": ["supervisor"],           # 必须强推理：路由 / 终止决策
    "lite_roles": ["write", "review", "revise"],  # 够用就行：按证据改写 / 事实核查
}

# ============================ 13.9 并发与限流（舱壁隔离） ============================
# heavy：多 Agent / 流式问答等长耗时接口，限制同时执行数，排队超时返回 503；
# light：检索 / 查询等短接口，放宽但仍有上限，避免被慢请求拖死事件循环。
AGENT_CONCURRENCY = {
    "heavy_limit": int(_env("AGENT_CONCURRENCY_HEAVY", "8")),
    "light_limit": int(_env("AGENT_CONCURRENCY_LIGHT", "64")),
    "heavy_queue_timeout": float(_env("AGENT_CONCURRENCY_HEAVY_QUEUE_TIMEOUT", "3.0")),
    "light_queue_timeout": float(_env("AGENT_CONCURRENCY_LIGHT_QUEUE_TIMEOUT", "0.5")),
    "per_user_heavy": int(_env("AGENT_CONCURRENCY_PER_USER", "2")),
    # 限流：按用户（X-User-Id）令牌桶 + 全局兜底；全局值 <=0 表示不启用全局限流
    "rate_per_user": float(_env("AGENT_RATE_PER_USER", "10")),
    "rate_burst": int(_env("AGENT_RATE_BURST", "20")),
    "global_rate": float(_env("AGENT_RATE_GLOBAL", "300")),
}


# ============================ 13.10 限流与配额（RPM / TPM / 周期配额） ============================
# 限流控「瞬时速率」，保护系统不被打挂；配额控「周期总量」，保护预算。两者维度不同、分开判定。
# 实现：meter_kb/quotas/（滑动窗口 / Redis+Lua / 预扣账本 / 策略），ai-service 在路由层统一调用。
QUOTA = {
    "enabled": _env("QUOTA_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on"),
    "rpm_per_user": int(_env("QUOTA_RPM_PER_USER", "60")),          # 每用户每分钟请求数
    "tpm_per_user": int(_env("QUOTA_TPM_PER_USER", "60000")),       # 每用户每分钟 token 数
    "concurrency_per_user": int(_env("QUOTA_CONCURRENCY_PER_USER", "2")),  # 每用户在飞请求数
    "alert_ratio": float(_env("QUOTA_ALERT_RATIO", "0.8")),         # 用量达 80% 触发告警
    "over_quota_action": _env("QUOTA_OVER_ACTION", "reject").strip().lower(),  # reject | degrade
    "degrade_model": _env("QUOTA_DEGRADE_MODEL", ""),               # 超额降级模型；留空则拒绝
    "reserve_output_tokens": int(_env("QUOTA_RESERVE_OUTPUT_TOKENS", "2000")),  # 预扣时预留输出 token
    "reserve_ttl_s": float(_env("QUOTA_RESERVE_TTL_S", "600")),     # 预扣超时未结算自动释放
    "window_s": float(_env("QUOTA_WINDOW_S", "60")),                # 滑动窗口长度
    "backend": _env("QUOTA_BACKEND", "memory").strip().lower(),     # memory | redis
    "redis_url": _env("QUOTA_REDIS_URL", "redis://redis:6379/0"),   # 多副本时用 Redis 共享计数
}


# ============================ 13.10 术语抽取（LLM 候选） ============================
# 规则词典打底 + LLM 抽候选补充：`llm_candidate` 由「正则可疑片段」升级为「正则 + LLM 候选」。
# 关闭时完全退回纯规则行为（与改造前一致）；LLM 不可用（缺依赖/超时/熔断）时自动降级为纯规则，
# 不影响 /rag-guard/terms 接口。
TERMINOLOGY = {
    "llm_enabled": _env("TERMINOLOGY_LLM_ENABLED", "true").strip().lower()
    in ("1", "true", "yes", "on"),
    "llm_max_candidates": int(_env("TERMINOLOGY_LLM_MAX_CANDIDATES", "8")),
    "llm_timeout_s": float(_env("TERMINOLOGY_LLM_TIMEOUT_S", "20.0")),
    # 检索精确增强：把规则识别到的型号/规约号/故障码拼进检索词，提升 BM25 精确命中。
    "retrieve_boost": _env("TERMINOLOGY_RETRIEVE_BOOST", "true").strip().lower()
    in ("1", "true", "yes", "on"),
}

# ============================ 13.11 布局摘要（表格 / 图片元数据） ============================
# 入库时解析文档的表格与图片：表格压成一行摘要（table_digest），图片记数量与引用清单。
# 结果写进 chunk metadata 的 table_count / image_count / table_digest，供检索侧展示与追问。
# 解析失败只跳过元数据，不阻断入库。
#   image_describe：用视觉模型识别文档内嵌图片，描述拼进正文末尾（可检索、可引用）；
#                   关闭时退回「只记图片数量与引用清单」。
#   image_max：单篇文档最多识别多少张图（控成本 / 防超时）
#   image_timeout_s：单张图识别的超时（秒）
#   image_caption_chars：单张图描述的最大字符数
#   pdf_render_pages：PDF 的「无文字层无嵌入图」页（扫描件）渲染整页后交给视觉模型，
#                     等于不装 OCR 模型也能读懂扫描页（pypdfium2，已在依赖内）
#   pdf_render_scale：渲染倍率（3.0 ≈ 216 DPI；业界经验 300 DPI 是甜点，
#                     <200 会「自信地认错」，>400 无收益只增体积）
#   pdf_render_dpi：直接指定 DPI（默认 300，优先于 scale）
#   pdf_min_chars_per_page：逐页分诊阈值——去空白后该页字符数低于它，就认为
#                     文字层不可用（扫描件 / 文字被画成轮廓），改走整页渲染 + OCR。
#                     纯文本页完全跳过，零模型调用。默认 50（对齐阿里云
#                     detect_scanned_pdf 的 min_chars_per_page）
#   ocr_text：扫描页渲染后跑 RapidOCR 取文字（比视觉描述准、可检索），
#             文字并入正文附录；关闭则只靠视觉模型
#   pdf_render_max_pages：整页渲染的独立预算（默认 20），与 image_max 解耦——
#             一篇 20 页扫描件不该因为 image_max=6 只覆盖前 6 页。0 = 不限
#   pdf_table_structure：扫描页让视觉模型按 JSON 还原表格行列结构（默认开）。
#             OCR 只给散乱文字，规则猜列在合并单元格 / 无框线表格上必然出错，
#             只有多模态模型看版面能还原；关闭则扫描页只留 OCR 文字
LAYOUT_SUMMARY = {
    "enabled": _env("LAYOUT_SUMMARY_ENABLED", "true").strip().lower()
    in ("1", "true", "yes", "on"),
    "image_describe": _env("LAYOUT_SUMMARY_IMAGE_DESCRIBE", "true").strip().lower()
    in ("1", "true", "yes", "on"),
    "image_max": int(_env("LAYOUT_SUMMARY_IMAGE_MAX", "6")),
    "image_timeout_s": float(_env("LAYOUT_SUMMARY_IMAGE_TIMEOUT_S", "30.0")),
    "image_caption_chars": int(_env("LAYOUT_SUMMARY_IMAGE_CAPTION_CHARS", "600")),
    "pdf_render_pages": _env("LAYOUT_SUMMARY_PDF_RENDER_PAGES", "true").strip().lower()
    in ("1", "true", "yes", "on"),
    "pdf_render_scale": float(_env("LAYOUT_SUMMARY_PDF_RENDER_SCALE", "3.0")),
    "pdf_render_dpi": int(_env("LAYOUT_SUMMARY_PDF_RENDER_DPI", "300")),
    "pdf_min_chars_per_page": int(_env("LAYOUT_SUMMARY_PDF_MIN_CHARS", "50")),
    "ocr_text": _env("LAYOUT_SUMMARY_OCR_TEXT", "true").strip().lower()
    in ("1", "true", "yes", "on"),
    "pdf_render_max_pages": int(_env("LAYOUT_SUMMARY_PDF_RENDER_MAX_PAGES", "20")),
    "pdf_table_structure": _env("LAYOUT_SUMMARY_PDF_TABLE_STRUCTURE", "true")
    .strip()
    .lower()
    in ("1", "true", "yes", "on"),
    "cache_enabled": _env("LAYOUT_SUMMARY_CACHE_ENABLED", "true").strip().lower()
    in ("1", "true", "yes", "on"),
}

# 版面解析缓存目录（同一文件重复解析不重复渲染/OCR/调模型）
LAYOUT_CACHE_DIR = _env(
    "LAYOUT_CACHE_DIR",
    str(Path(__file__).resolve().parent.parent / "data" / "cache" / "layout"),
)

# ============================ 13.12 入库质检门禁 ============================
# 入库前对每个文档跑 rag_guard.review_document，按 verdict 分级处置：
#   pass（≥85）放行；warn（60~85）记日志但放行；reject（<60）跳过、不写向量。
# reject_block / warn_block 控制是否阻断，便于先观察误报再收紧。
INGEST_REVIEW = {
    "enabled": _env("INGEST_REVIEW_ENABLED", "true").strip().lower()
    in ("1", "true", "yes", "on"),
    "reject_block": _env("INGEST_REVIEW_REJECT_BLOCK", "true").strip().lower()
    in ("1", "true", "yes", "on"),
    "warn_block": _env("INGEST_REVIEW_WARN_BLOCK", "false").strip().lower()
    in ("1", "true", "yes", "on"),
}

# ============================ 13.13 记忆增强（脱敏 / 跨会话画像） ============================
# redact_enabled：归档写入与摘要压缩前对手机号/身份证/密钥做掩码（防 PII 落盘、防喂给摘要模型）。
# profile_enabled：按 user_id 沉淀跨会话画像与事实，问答时注入系统提示词。
#   profile_max_items：最多保留多少条画像/事实
#   profile_inject_chars：注入上下文的最大字符数（防撑爆 prompt）
#   profile_extract_min_turns：至少多少轮后才触发一次画像抽取（省 LLM 调用）
MEMORY_ENHANCE = {
    "redact_enabled": _env("MEMORY_REDACT_ENABLED", "true").strip().lower()
    in ("1", "true", "yes", "on"),
    "profile_enabled": _env("MEMORY_PROFILE_ENABLED", "true").strip().lower()
    in ("1", "true", "yes", "on"),
    "profile_max_items": int(_env("MEMORY_PROFILE_MAX_ITEMS", "40")),
    "profile_inject_chars": int(_env("MEMORY_PROFILE_INJECT_CHARS", "1200")),
    "profile_extract_min_turns": int(_env("MEMORY_PROFILE_MIN_TURNS", "4")),
}


# ============================ 13.14 意图识别（规则 + LLM 兜底） ============================
# llm_threshold：规则置信度低于该值才调 LLM 兜底。调高 → 更多请求走规则（快、省），
#   但边界问题可能误判；调低 → 更多请求走 LLM（准，但每次多一次模型调用）。
#   默认 0.6 与历史行为一致；改成 0.6 的"<= 0.6"语义请把该值设为 0.61。
# ambiguous_margin：top-1 与 top-2 规则分差 ≤ 该值时标记 ambiguous=True，
#   供上层决定是否先澄清反问（当前只标记，不改变回答行为）。
INTENT = {
    "llm_threshold": float(_env("INTENT_LLM_THRESHOLD", "0.6")),
    "ambiguous_margin": float(_env("INTENT_AMBIGUOUS_MARGIN", "0.1")),
}

# ============================ 13.15 回答保真校验（接进对话链路） ============================
# enabled：每轮回答结束后用 rag_guard.hallucination.guard_answer 校验一次（bigram 支撑率 /
#   数字出处 / 引用来源 / 拒答），结果写日志 + 随 done 事件回传前端（answerGuard）。
#   默认 false：校验需要一次检索（约 +1s / 轮），不在用户不知情时加延迟；
#   在页面「配置中心 → 回答保真校验」打开即可（容器实测：编造数字能拦下、忠实回答不误杀）。
# mode：log  —— 只记录与回传，不改回答（默认，先观察误报率）
#       warn —— 额外在回答末尾追加一句校验提示（关键参数请以原文为准），并归档
# min_chars：短回答（寒暄 / 直答）不校验，省一次检索开销
ANSWER_GUARD = {
    "enabled": _env("ANSWER_GUARD_ENABLED", "false").strip().lower()
    in ("1", "true", "yes", "on"),
    "mode": _env("ANSWER_GUARD_MODE", "log").strip().lower(),
    "min_chars": int(_env("ANSWER_GUARD_MIN_CHARS", "40")),
}

# ============================ 14. 运行时配置中心 ============================
# 让管理员在页面上调整所有参数（模型 / Token / RAG / Agent），无需改代码或重启容器。
# 覆盖文件 data/runtime_config.json（./data 已挂载进容器，可写），启动时与修改后即时生效；
# 文件缺失表示全部使用本文件默认值。键结构与本文件各段一一对应，采用深合并（只覆盖给出的键）。
RUNTIME_CONFIG_PATH = _env(
    "RUNTIME_CONFIG_PATH",
    str(Path(__file__).resolve().parent.parent / "data" / "runtime_config.json"),
)

# 前端「配置中心」渲染用的字段元数据：type ∈ string/number/boolean/secret/select
CONFIG_SCHEMA: dict[str, dict] = {
    "chat": {
        "label": "大模型（对话）",
        "fields": [
            {"key": "model", "label": "模型名", "type": "string"},
            {"key": "base_url", "label": "Base URL", "type": "string"},
            {"key": "api_key", "label": "API Key", "type": "secret"},
            {"key": "temperature", "label": "温度", "type": "number", "min": 0, "max": 2, "step": 0.05},
            {"key": "timeout", "label": "超时(秒)", "type": "number", "min": 5, "max": 600},
            {"key": "thinking", "label": "思考模式(费 token)", "type": "boolean"},
            {"key": "context_window", "label": "上下文窗口", "type": "number"},
            {"key": "num_output", "label": "最大输出 token", "type": "number"},
        ],
    },
    "embedding": {
        "label": "向量模型（Embedding）",
        "fields": [
            {"key": "model", "label": "模型名", "type": "string"},
            {"key": "base_url", "label": "Base URL", "type": "string"},
            {"key": "api_key", "label": "API Key", "type": "secret"},
            {"key": "dim", "label": "向量维度", "type": "number"},
            {"key": "batch_size", "label": "批量大小", "type": "number"},
        ],
    },
    "rerank": {
        "label": "重排模型（Rerank）",
        "fields": [
            {"key": "model", "label": "模型名", "type": "string"},
            {"key": "base_url", "label": "Base URL", "type": "string"},
            {"key": "timeout", "label": "超时(秒)", "type": "number"},
        ],
    },
    "rag": {
        "label": "RAG 检索参数",
        "fields": [],
        "children": {
            "fast": {"label": "快速模式", "fields": [
                {"key": "retrieve_top_k", "label": "候选池大小", "type": "number", "min": 1, "max": 50},
                {"key": "use_rerank", "label": "启用精排", "type": "boolean"},
                {"key": "rerank_top_k", "label": "精排保留块数", "type": "number", "min": 1, "max": 50},
                {"key": "context_top_k", "label": "送入上下文块数", "type": "number", "min": 1, "max": 50},
            ]},
            "deep": {"label": "深度模式", "fields": [
                {"key": "retrieve_top_k", "label": "候选池大小", "type": "number", "min": 1, "max": 100},
                {"key": "use_rerank", "label": "启用精排", "type": "boolean"},
                {"key": "rerank_top_k", "label": "精排保留块数", "type": "number", "min": 1, "max": 100},
                {"key": "context_top_k", "label": "送入上下文块数", "type": "number", "min": 1, "max": 100},
            ]},
        },
    },
    "parent_child": {
        "label": "子母索引（上下文扩展）",
        "fields": [
            {"key": "enabled", "label": "启用子母索引", "type": "boolean"},
            {"key": "chunk_size", "label": "母块大小(字符)", "type": "number", "min": 512, "max": 8192},
        ],
    },
    "token": {
        "label": "Token 计量与降本",
        "fields": [
            {"key": "enabled", "label": "开启计量埋点", "type": "boolean"},
            {"key": "quota_enabled", "label": "开启配额拦截", "type": "boolean"},
            {"key": "quota_default", "label": "新用户默认配额", "type": "number"},
            {"key": "trim_context", "label": "上下文裁剪", "type": "boolean"},
            {"key": "context_token_budget", "label": "上下文 token 预算", "type": "number", "min": 500, "max": 50000},
            {"key": "cache_enabled", "label": "语义缓存", "type": "boolean"},
            {"key": "cache_similarity", "label": "缓存相似度阈值", "type": "number", "min": 0.8, "max": 1, "step": 0.01},
            {"key": "lite_model", "label": "轻量模型(留空回退)", "type": "string"},
            {"key": "lite_temperature", "label": "轻量模型温度", "type": "number"},
        ],
    },
    "ragas": {
        "label": "评测（RAGAS）",
        "fields": [
            {"key": "enabled", "label": "启用 RAGAS 指标", "type": "boolean"},
            {"key": "judge_model", "label": "评审模型", "type": "string"},
            {"key": "concurrency", "label": "并发数", "type": "number", "min": 1, "max": 32},
            {"key": "auto_optimize", "label": "评测后自动优化", "type": "boolean"},
        ],
    },
    "agent": {
        "label": "Agent 协作参数",
        "fields": [
            {"key": "max_tool_calls", "label": "单轮最大工具调用", "type": "number", "min": 1, "max": 50},
            {"key": "recursion_limit", "label": "Agent 递归上限", "type": "number", "min": 5, "max": 100},
            {"key": "system_prompt", "label": "系统提示词", "type": "text"},
            {"key": "backend", "label": "Agent 内核", "type": "select",
             "options": [
                 {"label": "Deep Agent（规划/文件/子代理）", "value": "deep"},
                 {"label": "ReAct（create_agent）", "value": "react"},
             ]},
        ],
    },
    "web": {
        "label": "联网搜索（域外问题）",
        "fields": [
            {"key": "searxng_base_url", "label": "SearXNG 地址", "type": "string"},
            {"key": "out_of_domain_min_score", "label": "域外命中阈值", "type": "number",
             "min": 0, "max": 1, "step": 0.05},
        ],
    },
    "loop_guard": {
        "label": "死循环防护",
        "fields": [
            {"key": "enabled", "label": "启用防护", "type": "boolean"},
            {"key": "max_steps", "label": "默认档步数上限", "type": "number", "min": 1, "max": 100},
            {"key": "max_same_tool", "label": "默认档同工具上限", "type": "number", "min": 1, "max": 50},
            {"key": "max_same_args", "label": "默认档同参数上限", "type": "number", "min": 1, "max": 50},
            {"key": "timeout_s", "label": "默认档超时(秒)", "type": "number", "min": 5, "max": 1800},
            {"key": "partial_result_enabled", "label": "触发时生成部分结果", "type": "boolean"},
            {"key": "profile", "label": "生效档位", "type": "select",
             "options": [
                 {"label": "default（常规问答）", "value": "default"},
                 {"label": "strict（排查/诊断/定位）", "value": "strict"},
             ]},
        ],
    },
    "agent_failure": {
        "label": "Agent 失败处理",
        "fields": [
            {"key": "enabled", "label": "启用失败处理", "type": "boolean"},
            {"key": "max_retries", "label": "单节点最大重试", "type": "number", "min": 0, "max": 10},
            {"key": "max_iterations", "label": "全局最大轮次", "type": "number", "min": 1, "max": 100},
            {"key": "cost_limit", "label": "成本上限(元,0=不限)", "type": "number", "min": 0, "max": 100, "step": 0.1},
        ],
    },
    "agent_tiering": {
        "label": "模型分级",
        "fields": [
            {"key": "enabled", "label": "启用分级", "type": "boolean"},
        ],
    },
    "context_compress": {
        "label": "上下文分级压缩（L0~L5）",
        "fields": [
            {"key": "enabled", "label": "启用压缩", "type": "boolean"},
            {"key": "tool_soft_limit", "label": "工具输出软上限(字符)", "type": "number",
             "min": 500, "max": 20000},
            {"key": "tool_budget", "label": "单条工具预算(字符)", "type": "number",
             "min": 500, "max": 30000},
            {"key": "retrieval_budget", "label": "检索上下文预算(字符)", "type": "number",
             "min": 2000, "max": 60000},
        ],
    },
    "memory_compact": {
        "label": "历史记忆压缩（信息保证率）",
        "fields": [
            {"key": "enabled", "label": "启用保真度自检", "type": "boolean"},
            {"key": "min_retention", "label": "信息保证率下限", "type": "number",
             "min": 0, "max": 1, "step": 0.01},
            {"key": "number_required", "label": "数字保留率门槛", "type": "number",
             "min": 0, "max": 1, "step": 0.01},
            {"key": "patch_on_fail", "label": "不达标时补关键信息", "type": "boolean"},
            {"key": "fallback_on_fail", "label": "补丁无效则回退不压缩", "type": "boolean"},
            {"key": "log_enabled", "label": "记录保真度报告", "type": "boolean"},
            {"key": "summary_max_chars", "label": "摘要长度上限(字符)", "type": "number",
             "min": 500, "max": 20000, "step": 100},
        ],
    },
    "agent_concurrency": {
        "label": "并发与限流",
        "fields": [
            {"key": "heavy_limit", "label": "重接口并发上限", "type": "number", "min": 1, "max": 128},
            {"key": "light_limit", "label": "轻接口并发上限", "type": "number", "min": 1, "max": 512},
            {"key": "heavy_queue_timeout", "label": "重接口排队超时(秒)", "type": "number", "min": 0, "max": 60, "step": 0.5},
            {"key": "light_queue_timeout", "label": "轻接口排队超时(秒)", "type": "number", "min": 0, "max": 60, "step": 0.5},
            {"key": "per_user_heavy", "label": "单用户重接口并发", "type": "number", "min": 0, "max": 20},
            {"key": "rate_per_user", "label": "单用户速率(req/s)", "type": "number", "min": 0, "max": 120, "step": 0.5},
            {"key": "rate_burst", "label": "单用户突发上限", "type": "number", "min": 1, "max": 500},
            {"key": "global_rate", "label": "全局速率(req/s,0=不限)", "type": "number", "min": 0, "max": 5000, "step": 10},
        ],
    },
    "quota": {
        "label": "配额与限流",
        "fields": [
            {"key": "enabled", "label": "启用配额", "type": "boolean"},
            {"key": "rpm_per_user", "label": "单用户 RPM", "type": "number", "min": 0, "max": 6000},
            {"key": "tpm_per_user", "label": "单用户 TPM", "type": "number", "min": 0, "max": 10000000},
            {"key": "concurrency_per_user", "label": "单用户在飞并发", "type": "number", "min": 0, "max": 20},
            {"key": "alert_ratio", "label": "告警阈值(0~1)", "type": "number", "min": 0, "max": 1, "step": 0.05},
            {"key": "over_quota_action", "label": "超额动作(reject/degrade)", "type": "string"},
            {"key": "degrade_model", "label": "降级模型(留空=拒绝)", "type": "string"},
            {"key": "reserve_output_tokens", "label": "预扣输出 token", "type": "number", "min": 0, "max": 32000},
            {"key": "reserve_ttl_s", "label": "预扣超时(秒)", "type": "number", "min": 10, "max": 3600},
            {"key": "window_s", "label": "滑动窗口(秒)", "type": "number", "min": 1, "max": 600},
            {"key": "backend", "label": "计数后端(memory/redis)", "type": "string"},
            {"key": "redis_url", "label": "Redis 地址(backend=redis 时生效)", "type": "secret"},
        ],
    },
    "terminology": {
        "label": "术语抽取（LLM 候选）",
        "fields": [
            {"key": "llm_enabled", "label": "启用 LLM 抽候选", "type": "boolean"},
            {"key": "llm_max_candidates", "label": "最多候选数", "type": "number", "min": 0, "max": 50},
            {"key": "llm_timeout_s", "label": "LLM 超时(秒)", "type": "number", "min": 2, "max": 120},
        ],
    },
    "layout_summary": {
        "label": "布局摘要（表格/图片元数据）",
        "fields": [
            {"key": "enabled", "label": "入库时解析表格/图片元数据", "type": "boolean"},
            {"key": "image_describe", "label": "视觉模型识别图片并写入正文", "type": "boolean"},
            {"key": "image_max", "label": "单篇最多识别图片数", "type": "number", "min": 0, "max": 50},
            {"key": "image_timeout_s", "label": "单张图识别超时(秒)", "type": "number", "min": 2, "max": 180},
            {"key": "image_caption_chars", "label": "单张图描述最大字符", "type": "number", "min": 50, "max": 4000},
            {"key": "pdf_render_pages", "label": "扫描版 PDF 整页渲染后识别", "type": "boolean"},
            {"key": "pdf_render_scale", "label": "PDF 渲染倍率(3≈216DPI)", "type": "number", "min": 1, "max": 5, "step": 0.5},
            {"key": "pdf_render_dpi", "label": "PDF 渲染 DPI(300 为甜点)", "type": "number", "min": 72, "max": 600},
            {"key": "pdf_min_chars_per_page", "label": "每页字符数低于此值走渲染+OCR", "type": "number", "min": 0, "max": 2000},
            {"key": "ocr_text", "label": "扫描页跑 RapidOCR 取文字", "type": "boolean"},
            {"key": "pdf_render_max_pages", "label": "整页渲染预算(页,0=不限)", "type": "number", "min": 0, "max": 500},
            {"key": "pdf_table_structure", "label": "扫描页视觉模型还原表格行列", "type": "boolean"},
            {"key": "cache_enabled", "label": "缓存版面解析结果", "type": "boolean"},
        ],
    },
    "ingest_review": {
        "label": "入库质检门禁",
        "fields": [
            {"key": "enabled", "label": "启用入库前质检", "type": "boolean"},
            {"key": "reject_block", "label": "reject 阻断入库", "type": "boolean"},
            {"key": "warn_block", "label": "warn 也阻断（较严）", "type": "boolean"},
        ],
    },
    "intent": {
        "label": "意图识别（规则/LLM 兜底）",
        "fields": [
            {"key": "llm_threshold", "label": "低于该分才调 LLM", "type": "number", "min": 0, "max": 1, "step": 0.05},
            {"key": "ambiguous_margin", "label": "top1-top2 差≤该值标记歧义", "type": "number", "min": 0, "max": 1, "step": 0.05},
        ],
    },
    "answer_guard": {
        "label": "回答保真校验（对话链路）",
        "fields": [
            {"key": "enabled", "label": "每轮回答后校验保真度", "type": "boolean"},
            {"key": "mode", "label": "处置(log=只记录 / warn=追加提示)", "type": "select", "options": ["log", "warn"]},
            {"key": "min_chars", "label": "少于该字数不校验", "type": "number", "min": 0, "max": 2000},
        ],
    },
    "memory_enhance": {
        "label": "记忆增强（脱敏 / 跨会话画像）",
        "fields": [
            {"key": "redact_enabled", "label": "记忆落盘前脱敏", "type": "boolean"},
            {"key": "profile_enabled", "label": "启用跨会话画像/事实", "type": "boolean"},
            {"key": "profile_max_items", "label": "画像最大条数", "type": "number", "min": 0, "max": 500},
            {"key": "profile_inject_chars", "label": "注入上下文最大字符", "type": "number", "min": 0, "max": 8000},
            {"key": "profile_extract_min_turns", "label": "触发抽取的最小轮数", "type": "number", "min": 1, "max": 50},
        ],
    },
}

# 允许通过页面修改的顶层段（白名单，防止越权改写无关常量）
_RUNTIME_SECTIONS = (
    "chat", "embedding", "rerank", "rag", "parent_child", "token", "ragas",
    "agent", "agent_failure", "agent_tiering", "agent_concurrency", "quota", "web",
    "terminology", "layout_summary", "ingest_review", "memory_enhance", "context_compress",
    "intent", "answer_guard", "memory_compact",
)


def _deep_merge(base: dict, patch: dict) -> None:
    """把 patch 深合并进 base（原地修改），dict 嵌套递归、其余直接覆盖。"""
    for key, value in (patch or {}).items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value


# 配置中心回显时脱敏的键名：命中后只保留末 4 位，避免 api_key / 口令随配置接口外泄。
_SECRET_KEY_HINTS = ("api_key", "password", "secret", "token")
_MASK_PREFIX = "***"


def _is_secret_key(key: str) -> bool:
    lowered = key.lower()
    if lowered in ("redis_url", "db_url", "dsn"):
        return True
    return any(hint in lowered for hint in _SECRET_KEY_HINTS)


def _redact_value(key: str, value):
    """递归脱敏：命中密钥键名的字符串只保留末 4 位。"""
    if isinstance(value, dict):
        return {k: _redact_value(k, v) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact_value(key, item) for item in value]
    if isinstance(value, str) and value and _is_secret_key(key):
        # redis://redis:6379/0 这类无凭证 URL 原样回显，带 user:pass@ 的才脱敏
        if key.lower() == "redis_url" and "@" not in value:
            return value
        return f"{_MASK_PREFIX}{value[-4:]}" if len(value) > 4 else _MASK_PREFIX
    return value


def _strip_masked(value):
    """去掉前端回传的脱敏占位值，避免保存时把 *** 写回真实配置。"""
    if isinstance(value, dict):
        return {
            k: _strip_masked(v)
            for k, v in value.items()
            if not (isinstance(v, str) and v.startswith(_MASK_PREFIX))
        }
    if isinstance(value, list):
        return [
            _strip_masked(item)
            for item in value
            if not (isinstance(item, str) and item.startswith(_MASK_PREFIX))
        ]
    return value


def load_runtime_config(path: str | None = None) -> dict:
    """读取覆盖文件；文件不存在或损坏都返回空字典（不抛异常，保证启动不受影响）。"""
    p = Path(path or RUNTIME_CONFIG_PATH)
    if not p.exists():
        return {}
    try:
        import json

        with p.open(encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception as exc:  # noqa: BLE001 损坏配置不能拖垮启动
        # 必须走 stderr：stdio MCP 的 stdout 是协议通道，任何日志都会破坏帧解析
        print(f"[配置中心] 覆盖文件解析失败（{exc}），按默认配置运行", file=sys.stderr, flush=True)
        return {}


def _coerce_bool(value):
    """页面传来的布尔可能是 true/false 或字符串，统一转 bool。"""
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


def apply_runtime_config(patch: dict | None = None) -> dict:
    """把覆盖配置合并进当前进程的各配置段，返回实际生效的键列表。

    首次导入本模块时自动调用一次；之后由配置中心 API 在保存后再次调用实现热更新。
    """
    global MODEL, BASE_URL, API_KEY
    global EMBEDDING_MODEL, EMBEDDING_BASE_URL, EMBEDDING_DIM
    global RERANK_MODEL, RERANK_BASE_URL, RERANK_TIMEOUT

    patch = patch if patch is not None else load_runtime_config()
    changed: list[str] = []
    if not patch:
        return changed

    # 简单段：直接深合并进同名全局字典
    simple_map = {
        "chat": CHAT,
        "embedding": EMBEDDING,
        "rerank": RERANK,
        "parent_child": PARENT_CHILD,
        "token": TOKEN_METER,
        "ragas": RAGAS,
        "agent_failure": AGENT_FAILURE,
        "agent_tiering": AGENT_TIERING,
        "agent_concurrency": AGENT_CONCURRENCY,
        "quota": QUOTA,
        "terminology": TERMINOLOGY,
        "layout_summary": LAYOUT_SUMMARY,
        "ingest_review": INGEST_REVIEW,
        "memory_enhance": MEMORY_ENHANCE,
        "context_compress": CONTEXT_COMPRESS,
        "memory_compact": MEMORY_COMPACT,
        "intent": INTENT,
        "answer_guard": ANSWER_GUARD,
    }
    for name, target in simple_map.items():
        if isinstance(patch.get(name), dict):
            _deep_merge(target, patch[name])
            changed.extend([f"{name}.{k}" for k in patch[name]])

    # 同步模块级别名：MODEL/BASE_URL/API_KEY 等在 import 时已固化，
    # 运行时会话只合并字典不会自动更新这些别名，必须显式回写。
    MODEL = CHAT["model"]
    BASE_URL = CHAT["base_url"]
    API_KEY = CHAT["api_key"]
    EMBEDDING_MODEL = EMBEDDING["model"]
    EMBEDDING_BASE_URL = EMBEDDING["base_url"]
    EMBEDDING_DIM = EMBEDDING["dim"]
    RERANK_MODEL = RERANK["model"]
    RERANK_BASE_URL = RERANK["base_url"]
    RERANK_TIMEOUT = RERANK["timeout"]

    # RAG 检索：两种模式重建为 RetrieveConfig（保持类型安全）
    rag_patch = patch.get("rag")
    if isinstance(rag_patch, dict):
        for mode, cfg in rag_patch.items():
            if mode in RETRIEVE_MODES and isinstance(cfg, dict):
                old = RETRIEVE_MODES[mode]
                RETRIEVE_MODES[mode] = RetrieveConfig(
                    retrieve_top_k=int(cfg.get("retrieve_top_k", old.retrieve_top_k)),
                    use_rerank=_coerce_bool(cfg.get("use_rerank", old.use_rerank)),
                    rerank_top_k=int(cfg.get("rerank_top_k", old.rerank_top_k)),
                    context_top_k=int(cfg.get("context_top_k", old.context_top_k)),
                )
                changed.append(f"rag.{mode}")

    # Agent / 流式参数：写入同名模块级常量
    agent_patch = patch.get("agent")
    if isinstance(agent_patch, dict):
        global MAX_TOOL_CALLS, AGENT_RECURSION_LIMIT, TOOL_RESULT_PREVIEW_LEN, SYSTEM_PROMPT, RAG_SYSTEM_PROMPT, AGENT_BACKEND
        if "max_tool_calls" in agent_patch:
            MAX_TOOL_CALLS = int(agent_patch["max_tool_calls"])
            changed.append("agent.max_tool_calls")
        if "recursion_limit" in agent_patch:
            AGENT_RECURSION_LIMIT = int(agent_patch["recursion_limit"])
            changed.append("agent.recursion_limit")
        if "tool_result_preview_len" in agent_patch:
            TOOL_RESULT_PREVIEW_LEN = int(agent_patch["tool_result_preview_len"])
            changed.append("agent.tool_result_preview_len")
        if "system_prompt" in agent_patch:
            SYSTEM_PROMPT = str(agent_patch["system_prompt"])
            changed.append("agent.system_prompt")
        if "rag_system_prompt" in agent_patch:
            RAG_SYSTEM_PROMPT = str(agent_patch["rag_system_prompt"])
            changed.append("agent.rag_system_prompt")
        if "backend" in agent_patch:
            backend = str(agent_patch["backend"]).strip().lower()
            if backend in ("deep", "react"):
                AGENT_BACKEND = backend
                changed.append("agent.backend")

    # 联网搜索：SearXNG 地址 + 域外判定阈值
    web_patch = patch.get("web")
    if isinstance(web_patch, dict):
        global SEARXNG_BASE_URL, OUT_OF_DOMAIN_MIN_SCORE
        if "searxng_base_url" in web_patch:
            SEARXNG_BASE_URL = str(web_patch["searxng_base_url"]).rstrip("/")
            changed.append("web.searxng_base_url")
        if "out_of_domain_min_score" in web_patch:
            OUT_OF_DOMAIN_MIN_SCORE = float(web_patch["out_of_domain_min_score"])
            changed.append("web.out_of_domain_min_score")

    if changed:
        print(f"  [配置中心] 运行时覆盖生效：{', '.join(changed)}", file=sys.stderr, flush=True)
    return changed


def save_runtime_config(patch: dict) -> dict:
    """合并保存到覆盖文件并热更新当前进程，返回落盘内容。"""
    merged = load_runtime_config()
    patch = _strip_masked(patch)
    for name in _RUNTIME_SECTIONS:
        section = patch.get(name)
        if isinstance(section, dict) and section:
            merged.setdefault(name, {})
            _deep_merge(merged[name], section)
    path = Path(RUNTIME_CONFIG_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    import json

    with path.open("w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False, indent=2)
    apply_runtime_config(merged)
    return merged


def effective_config() -> dict:
    """导出当前生效配置（含覆盖后的值），供配置中心页面回显。

    密钥类字段（api_key / 口令 / 带凭证的 URL）统一脱敏，只保留末 4 位。
    """
    data = {
        "chat": dict(CHAT),
        "embedding": dict(EMBEDDING),
        "rerank": dict(RERANK),
        "rag": {
            mode: {
                "retrieve_top_k": cfg.retrieve_top_k,
                "use_rerank": cfg.use_rerank,
                "rerank_top_k": cfg.rerank_top_k,
                "context_top_k": cfg.context_top_k,
            }
            for mode, cfg in RETRIEVE_MODES.items()
        },
        "parent_child": dict(PARENT_CHILD),
        "terminology": dict(TERMINOLOGY),
        "layout_summary": dict(LAYOUT_SUMMARY),
        "ingest_review": dict(INGEST_REVIEW),
        "memory_enhance": dict(MEMORY_ENHANCE),
        "intent": dict(INTENT),
        "answer_guard": dict(ANSWER_GUARD),
        "token": dict(TOKEN_METER),
        "ragas": {
            "enabled": RAGAS["enabled"],
            "judge_model": RAGAS["judge_model"],
            "concurrency": RAGAS["concurrency"],
            "metrics": list(RAGAS["metrics"]),
            "auto_optimize": bool(RAGAS.get("auto_optimize")),
            "gate": RAGAS.get("gate"),
        },
        "agent": {
            "max_tool_calls": MAX_TOOL_CALLS,
            "recursion_limit": AGENT_RECURSION_LIMIT,
            "backend": AGENT_BACKEND,
            "tool_result_preview_len": TOOL_RESULT_PREVIEW_LEN,
            "system_prompt": SYSTEM_PROMPT,
            "rag_system_prompt": RAG_SYSTEM_PROMPT,
        },
        "agent_failure": dict(AGENT_FAILURE),
        "agent_tiering": dict(AGENT_TIERING),
        "agent_concurrency": dict(AGENT_CONCURRENCY),
        "context_compress": dict(CONTEXT_COMPRESS),
        "memory_compact": dict(MEMORY_COMPACT),
        "quota": dict(QUOTA),
        "web": {
            "searxng_base_url": SEARXNG_BASE_URL,
            "out_of_domain_min_score": OUT_OF_DOMAIN_MIN_SCORE,
        },
        "schema": CONFIG_SCHEMA,
        "path": str(RUNTIME_CONFIG_PATH),
    }
    # 只脱敏配置段，schema / path 保持原对象（前端依赖 schema 的结构与引用稳定性）
    redacted = {
        key: _redact_value(key, value)
        for key, value in data.items()
        if key not in ("schema", "path")
    }
    redacted["schema"] = CONFIG_SCHEMA
    redacted["path"] = data["path"]
    return redacted


apply_runtime_config()
