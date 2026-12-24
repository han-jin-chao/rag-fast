"""工业品垂直 AI 销售服务平台（项目B）唯一配置中心。

定位：面向工业品电商 / 售前咨询的多 Agent 平台，底层复用 RAG 能力，
      上层包含 AI 客服 / 素材管理 / 销售考核 / 商品维护四个业务 Agent。

与项目A（meter_kb 电表知识库）的关系：
  · 代码独立成包（ecom_kb），不 import meter_kb，两项目边界清晰、简历可分开描述；
  · 共用宿主中间件（Milvus / SearXNG / 可选 SQL Server），但使用**独立** collection、
    独立数据库、独立端口，互不影响；
  · 配置全部收拢在本文件，部署类参数支持同名环境变量覆盖（本地 / 容器共用一份）。

优先级：模型类直接改本文件；部署类用 `_env("KEY", 默认值)` 支持环境变量覆盖。
密钥写在文件内（勿外传 / 勿提交公开仓库）。
"""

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
    "timeout": 60,
    "thinking": False,
    "context_window": 128000,
    "num_output": 4096,
}
MODEL = CHAT["model"]
BASE_URL = CHAT["base_url"]
API_KEY = CHAT["api_key"]

# ============================ 2. Embedding ============================
EMBEDDING = {
    "model": "BAAI/bge-m3",
    "base_url": "https://api.siliconflow.cn/v1",
    "api_key": _env("EMBEDDING_API_KEY", "pk-mvojyvaxgynkmlboowwvngldkhpwngtoerxmvnhdgsfaehsd"),
    "dim": 1024,
    "batch_size": 32,
    "timeout": 120,
}
EMBEDDING_MODEL = EMBEDDING["model"]
EMBEDDING_BASE_URL = EMBEDDING["base_url"]
EMBEDDING_DIM = EMBEDDING["dim"]
EMBEDDING_BATCH_SIZE = EMBEDDING["batch_size"]
EMBEDDING_TIMEOUT = EMBEDDING["timeout"]

# ============================ 3. Rerank ============================
RERANK = {
    "model": "BAAI/bge-reranker-v2-m3",
    "base_url": "https://api.siliconflow.cn/v1/rerank",
    "timeout": 30,
}
RERANK_MODEL = RERANK["model"]
RERANK_BASE_URL = RERANK["base_url"]
RERANK_TIMEOUT = RERANK["timeout"]

# ============================ 4. Milvus（独立 collection）============================
MILVUS_URI = _env("MILVUS_URI", "http://localhost:19530")
MILVUS_TOKEN = _env("MILVUS_TOKEN", "root:Milvus")
# 项目B 独立 collection，绝不与项目A 的 meter_docs 混用
MILVUS_COLLECTION = _env("MILVUS_COLLECTION", "ecom_docs")
INDEXED_FILES_QUERY_LIMIT = 16384

# ============================ 5. 文档入库 ============================
# 项目B 文档目录独立：ecommerce-ai/data/docs
DOCS_DIR = _env("DOCS_DIR", "data/docs")
CHUNK_SIZE = 1024
CHUNK_OVERLAP = 100
PARENT_CHILD = {
    "enabled": _env("PARENT_CHILD_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on"),
    "chunk_size": int(_env("PARENT_CHUNK_SIZE", "2048")),
}
SUPPORTED_EXTS = [".txt", ".md", ".docx", ".pdf", ".xlsx", ".xls", ".pptx", ".csv"]

# ============================ 6. 检索模式 ============================


@dataclass(frozen=True)
class RetrieveConfig:
    retrieve_top_k: int
    use_rerank: bool
    rerank_top_k: int


RETRIEVE_MODES: dict[str, RetrieveConfig] = {
    "fast": RetrieveConfig(retrieve_top_k=5, use_rerank=False, rerank_top_k=0),
    "deep": RetrieveConfig(retrieve_top_k=40, use_rerank=True, rerank_top_k=15),
}

# ============================ 7. 对话记忆 ============================
MEMORY_BACKEND = _env("MEMORY_BACKEND", "sqlite").lower()  # sqlite / sqlserver
MEMORY_DIR = "data/memory"
COMPACT_EVERY = 3
KEEP_RECENT = 2

# ============================ 8. SQL Server（独立库）===========================
# 默认走 SQLite（骨架零依赖），需要落库时把 MEMORY_BACKEND 切到 sqlserver 并建库 ecom_ai_platform
MSSQL = {
    "driver": _env("MSSQL_DRIVER", "ODBC Driver 17 for SQL Server"),
    "server": _env("MSSQL_SERVER", "localhost"),
    "port": _env("MSSQL_PORT", "1433"),
    "database": _env("MSSQL_DATABASE", "ecom_ai_platform"),
    "user": _env("MSSQL_USER", "sa"),
    "password": _env("MSSQL_PASSWORD", "Sa_12345"),
    "pool_size": int(_env("MSSQL_POOL_SIZE", "8")),
    "pool_timeout": float(_env("MSSQL_POOL_TIMEOUT", "30")),
}

# ============================ 9. 联网搜索 ============================
SEARXNG_BASE_URL = _env("SEARXNG_BASE_URL", "http://127.0.0.1:8888").rstrip("/")
OUT_OF_DOMAIN_MIN_SCORE = float(_env("OUT_OF_DOMAIN_MIN_SCORE", "0.3"))

# ============================ 10. Agent / 流式 ============================
DEFAULT_THREAD_ID = "default"
TOOL_RESULT_PREVIEW_LEN = 120
MAX_TOOL_CALLS = 8
AGENT_RECURSION_LIMIT = int(_env("AGENT_RECURSION_LIMIT", "25"))

# ============================ 11. MCP ============================
# 项目B 独立 MCP Server（工具为电商 / 售前领域），独立端口 8766 避免与项目A 的 8765 冲突。
MCP_SERVER_NAME = _env("MCP_SERVER_NAME", "ecom-tools")
MCP_ENABLED = _env("MCP_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on")
MCP_TRANSPORT = _env("MCP_TRANSPORT", "stdio").strip().lower()  # stdio | streamable_http
MCP_COMMAND = _env("MCP_COMMAND", sys.executable)
MCP_ARGS = ["-X", "utf8", str(Path(__file__).with_name("mcp_server.py"))]
MCP_CWD = str(Path(__file__).resolve().parent.parent)  # 子进程工作目录（保证可 import ecom_kb）
MCP_URL = _env("MCP_URL", "")  # streamable_http 时必填，如 http://ecom-mcp-server:8766/mcp
MCP_CONNECT_TIMEOUT = float(_env("MCP_CONNECT_TIMEOUT", "40"))
MCP_CALL_TIMEOUT = float(_env("MCP_CALL_TIMEOUT", "30"))
MCP_AUDIT_LOG = _env(
    "MCP_AUDIT_LOG", str(Path(__file__).resolve().parent.parent / "data" / "mcp_audit.jsonl")
)
MCP_ALLOWED_HOSTS = [
    h.strip()
    for h in _env(
        "MCP_ALLOWED_HOSTS",
        "ecom-mcp-server:*,127.0.0.1:*,localhost:*,[::1]:*",
    ).split(",")
    if h.strip()
]
MAX_ATTACHMENT_CHARS = 20000

# ============================ 13. MCP 治理与 Agent 集群 ============================
# MCP 协议版本：与 MCP 规范对齐，客户端/服务端握手时上报
MCP_PROTOCOL_VERSION = _env("MCP_PROTOCOL_VERSION", "2025-06-18")
# HTTP 传输鉴权：Bearer Token，留空表示不校验（仅内网部署可留空）
MCP_AUTH_TOKEN = _env("MCP_AUTH_TOKEN", "")
# 心跳 TTL（秒）：超时标记 DOWN，不物理删除
MCP_HEARTBEAT_TTL = int(_env("MCP_HEARTBEAT_TTL", "300"))
CLUSTER_HEARTBEAT_TTL = int(_env("CLUSTER_HEARTBEAT_TTL", "180"))
# 注册表落盘路径（MCP 服务 + Agent 集群节点 + 路由规则）
REGISTRY_FILE = _env(
    "REGISTRY_FILE", str(Path(__file__).resolve().parent.parent / "data" / "registry.json")
)
# 集群默认路由策略：round_robin | weighted_random | least_used
CLUSTER_DEFAULT_STRATEGY = _env("CLUSTER_DEFAULT_STRATEGY", "round_robin").lower()
# 调用日志环形缓冲上限
CLUSTER_LOG_MAX = int(_env("CLUSTER_LOG_MAX", "2000"))

# ============================ 12. 提示词 ============================
# AI 客服 Agent 系统提示词（骨架先给一个，后续按四个 Agent 拆分）
SYSTEM_PROMPT = (
    "你是工业品电商平台的智能客服 Agent，服务经销商 / 终端客户的售前咨询。\n"
    "【回答边界】\n"
    "1. 产品 / 参数 / 报价 / 交付 / 资质类问题必须先调用知识库工具（search_ecom_kb）"
    "或商品工具（query_product），不得凭空编造。\n"
    "2. 商品库存 / 价格 / 交期 → query_product。\n"
    "3. 宣传素材 / 规格书 / 图片 → search_material。\n"
    "4. 域外问题（时间、日期、通用常识）可简短回答，但必须标注"
    "「以下为通用回答，非平台商品知识库内容」。\n"
    "5. 不确定时直接说明不确定，不要编造。\n"
    "回答用中文，结论明确，并标注来源（商品型号 / 文件名）。"
)
RAG_SYSTEM_PROMPT = (
    "你是工业品电商平台的智能客服。请严格依据下方知识库检索片段回答用户问题，"
    "不得补充知识库中没有的内容；若片段不足以回答，直接说明「知识库暂无相关依据」。"
    "回答用中文，结论明确，并在末尾用 [来源:文件名] 标注引用。"
)

# 多 Agent 角色名（与 multiagent/core.py 的 AGENT_NAMES 对应）
AGENT_ROLES = {
    "supervisor": "调度 Agent",
    "service": "AI 客服 Agent",
    "material": "素材管理 Agent",
    "assess": "销售考核 Agent",
    "product": "商品维护 Agent",
}

# ============================ 14. 运行时配置（配置中心热更新）============================
# 允许在页面 / 接口层覆盖部分配置段，落盘到 data/runtime_config.json 并在进程内热生效；
# 文件缺失表示全部使用本文件默认值。仅覆盖白名单内的段，其余常量不受影响。
# 注意：本段为“可测试性 + 平台治理”新增的最小能力，纯追加、不改动上方任何既有逻辑。
RUNTIME_CONFIG_PATH = _env(
    "RUNTIME_CONFIG_PATH",
    str(Path(__file__).resolve().parent.parent / "data" / "runtime_config.json"),
)

# 允许运行时覆盖的字典段（键与本文件同名段一一对应）
_RUNTIME_DICT_SECTIONS = ("chat", "embedding", "rerank")
# 允许运行时覆盖的标量段：段名 -> {键: (模块全局名, 类型转换)}
_RUNTIME_SCALAR_SECTIONS: dict[str, dict[str, tuple[str, type]]] = {
    "agent": {
        "max_tool_calls": ("MAX_TOOL_CALLS", int),
        "agent_recursion_limit": ("AGENT_RECURSION_LIMIT", int),
        "tool_result_preview_len": ("TOOL_RESULT_PREVIEW_LEN", int),
        "default_thread_id": ("DEFAULT_THREAD_ID", str),
    },
    "mcp": {
        "mcp_heartbeat_ttl": ("MCP_HEARTBEAT_TTL", int),
        "cluster_heartbeat_ttl": ("CLUSTER_HEARTBEAT_TTL", int),
        "cluster_default_strategy": ("CLUSTER_DEFAULT_STRATEGY", str),
        "cluster_log_max": ("CLUSTER_LOG_MAX", int),
        "mcp_protocol_version": ("MCP_PROTOCOL_VERSION", str),
    },
}


def _deep_merge(base: dict, patch: dict) -> None:
    """把 patch 深合并进 base（原地修改），dict 嵌套递归、其余直接覆盖。"""
    for key, value in (patch or {}).items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value


def load_runtime_config(path: str | None = None) -> dict:
    """读取覆盖文件；文件不存在或损坏都返回空字典（不抛异常，保证启动不受影响）。"""
    p = Path(path or RUNTIME_CONFIG_PATH)
    if not p.exists():
        return {}
    try:
        import json

        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _coerce_bool(value) -> bool:
    """页面传来的布尔可能是 true/false 或字符串，统一转 bool。"""
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


def apply_runtime_config(patch: dict | None = None) -> list[str]:
    """把覆盖配置合并进当前进程的各配置段，返回实际生效的键列表（section.key）。

    字典段（chat / embedding / rerank）深合并进对应全局字典；标量段（agent / mcp）
    按映射写回模块全局。非法类型（如 int() 失败）静默跳过，不影响其余覆盖。
    """
    patch = patch or {}
    changed: list[str] = []
    for name in _RUNTIME_DICT_SECTIONS:
        section = patch.get(name)
        if isinstance(section, dict):
            target = globals().get(name.upper())
            if isinstance(target, dict):
                _deep_merge(target, section)
                changed.extend(f"{name}.{key}" for key in section)
    for name, mapping in _RUNTIME_SCALAR_SECTIONS.items():
        section = patch.get(name)
        if not isinstance(section, dict):
            continue
        for key, (global_name, caster) in mapping.items():
            if key in section and section[key] is not None:
                try:
                    value = caster(section[key])
                except (TypeError, ValueError):
                    continue
                globals()[global_name] = value
                changed.append(f"{name}.{key}")
    return changed


def save_runtime_config(patch: dict) -> dict:
    """合并保存到覆盖文件并热更新当前进程，返回落盘内容。"""
    import json

    merged = load_runtime_config()
    for name in (*_RUNTIME_DICT_SECTIONS, *_RUNTIME_SCALAR_SECTIONS):
        if isinstance(patch.get(name), dict):
            merged.setdefault(name, {})
            _deep_merge(merged[name], patch[name])
    path = Path(RUNTIME_CONFIG_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False, indent=2)
    apply_runtime_config(merged)
    return merged


def effective_config() -> dict:
    """导出当前生效配置（含覆盖后的值），供配置中心页面回显。"""
    return {
        "chat": dict(CHAT),
        "embedding": dict(EMBEDDING),
        "rerank": dict(RERANK),
        "agent": {
            "max_tool_calls": MAX_TOOL_CALLS,
            "agent_recursion_limit": AGENT_RECURSION_LIMIT,
            "tool_result_preview_len": TOOL_RESULT_PREVIEW_LEN,
            "default_thread_id": DEFAULT_THREAD_ID,
        },
        "mcp": {
            "mcp_heartbeat_ttl": MCP_HEARTBEAT_TTL,
            "cluster_heartbeat_ttl": CLUSTER_HEARTBEAT_TTL,
            "cluster_default_strategy": CLUSTER_DEFAULT_STRATEGY,
            "cluster_log_max": CLUSTER_LOG_MAX,
            "mcp_protocol_version": MCP_PROTOCOL_VERSION,
        },
        "retrieve_modes": {
            name: {
                "retrieve_top_k": cfg.retrieve_top_k,
                "use_rerank": cfg.use_rerank,
                "rerank_top_k": cfg.rerank_top_k,
            }
            for name, cfg in RETRIEVE_MODES.items()
        },
        "path": str(RUNTIME_CONFIG_PATH),
    }

# ============================ 15. LLM 评测（eval）============================
# 数据集目录 / 报告目录（相对项目根；容器内为 /app/data/...）
EVAL_DATASETS_DIR = _env("EVAL_DATASETS_DIR", "data/eval/datasets")
EVAL_REPORTS_DIR = _env("EVAL_REPORTS_DIR", "data/eval/reports")
# 默认评测参数
EVAL_DEFAULT_DATASET = _env("EVAL_DEFAULT_DATASET", "ecom_golden_v1")
EVAL_DEFAULT_MODE = _env("EVAL_DEFAULT_MODE", "deep")
EVAL_DEFAULT_K = int(_env("EVAL_DEFAULT_K", "5"))
# 并发生成 / 评判的用例线程数（体现高并发）
EVAL_WORKERS = int(_env("EVAL_WORKERS", "8"))
# passRate 判定阈值：LLM 正确性 ≥ 该值记为通过
EVAL_PASS_THRESHOLD = float(_env("EVAL_PASS_THRESHOLD", "0.6"))
# 离线兜底 passRate 阈值：LLM judge 不可用时，用 ROUGE-L F1 ≥ 该值记为通过
EVAL_OFFLINE_PASS_THRESHOLD = float(_env("EVAL_OFFLINE_PASS_THRESHOLD", "0.3"))
# 是否启用 LLM-as-judge；关闭或依赖缺失时降级为 BLEU/ROUGE 离线指标
EVAL_USE_JUDGE = _env("EVAL_USE_JUDGE", "true").strip().lower() in ("1", "true", "yes", "on")
EVAL_JUDGE_TIMEOUT = int(_env("EVAL_JUDGE_TIMEOUT", "60"))
