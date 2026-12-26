"""工具层：动作校验白名单 + 按领域分组的工具工厂（Agent 组装在 agent.py）。

工具分组（新增工具按组归位）：
- make_retrieval_tools  search_meter_kb / list_related_files / search_fault_cases / compare_documents
- make_protocol_tools   check_protocol_frame
- make_web_tools        web_search（仅域外可用，域内强制走知识库）

工具 docstring 即发给模型的工具说明书，参数注解转 JSON Schema，勿当普通注释删改。
"""

import functools
import re
import time

import httpx

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from .calc import ACCURACY_LIMITS, calc_meter_error as calc_error_rule
from .config import RERANK_MODEL, RETRIEVE_MODES, SEARXNG_BASE_URL
from .observability import observe_tool
from .protocol import build_frame, check_frame, parse_frame
from .retriever import format_retrieved_nodes, rerank_documents

# ---- 动作校验：白名单 + 参数规则（工具内拦截与流式层统计共用，改规则只动这里）----
# AGENT_BACKEND=deep 时，LangChain Deep Agents 会自动注入文件检索 / 待办类内置工具
# （grep / glob / ls / read_file / write_todos）。这些是只读的规划与检索能力，放行后
# 前端轨迹不再把它们统计成「非法工具」；写入类（write_file / edit_file / shell）仍然
# 不放行，保持运行时对业务白名单的隔离。
READONLY_META_TOOLS = {
    "grep",
    "glob",
    "ls",
    "read_file",
    "todo_write",
    "write_todos",
}
TOOL_WHITELIST = {
    *READONLY_META_TOOLS,
    "search_meter_kb",
    "list_related_files",
    "search_fault_cases",
    "compare_documents",
    "recommend_meter_model",
    "check_protocol_frame",
    "parse_protocol_frame",
    "build_protocol_frame",
    "calc_meter_error",
    "web_search",
    "list_skills",
    "load_skill",
    "export_audit_log",
}
_HEX_RE = re.compile(r"^[0-9a-fA-F\s,，]+$")


def _check_params(name: str, args: dict) -> tuple[bool, str]:
    """只校验白名单与参数规则（不含 guardrails 层，供 guardrails 复用避免循环依赖）。"""
    if name not in TOOL_WHITELIST:
        return False, f"工具 {name} 不在白名单"
    a = args or {}
    if name in ("search_meter_kb", "list_related_files"):
        v = str(a.get("question") or "").strip()
        if not v:
            return False, "问题不能为空"
        if len(v) > 200:
            return False, "问题过长（>200 字）"
    elif name == "compare_documents":
        v = str(a.get("topic") or "").strip()
        if not v:
            return False, "对比主题不能为空"
        if len(v) > 200:
            return False, "对比主题过长（>200 字）"
    elif name == "export_audit_log":
        try:
            limit = int(a.get("limit") or 20)
        except (TypeError, ValueError):
            return False, "limit 必须是整数"
        if not 1 <= limit <= 200:
            return False, "limit 超出范围（1~200）"
        if str(a.get("source") or "all") not in ("all", "call", "auth"):
            return False, "source 只能是 all / call / auth"
    elif name == "search_fault_cases":
        v = str(a.get("keyword") or "").strip()
        if not v:
            return False, "故障关键词不能为空"
        if len(v) > 50:
            return False, "故障关键词过长（>50 字）"
    elif name == "recommend_meter_model":
        v = str(a.get("requirements") or "").strip()
        if not v:
            return False, "选型需求不能为空"
        if len(v) > 300:
            return False, "选型需求过长（>300 字）"
    elif name in ("check_protocol_frame", "parse_protocol_frame"):
        frame = str(a.get("frame") or "").strip()
        if not frame:
            return False, "报文不能为空"
        if not _HEX_RE.match(frame):
            return False, "报文只能是十六进制字符（可含空格/逗号）"
        proto = str(a.get("protocol") or "DL/T 645").strip()
        if proto not in ("DL/T 645", "DL/T 698"):
            return False, f"协议只能是 DL/T 645 或 DL/T 698，收到 {proto}"
    elif name == "build_protocol_frame":
        addr = str(a.get("address") or "").strip()
        if not re.fullmatch(r"[0-9A-Fa-f\s\-]{12,20}", addr):
            return False, "通信地址必须是 12 位 BCD/十六进制（如 000000000001）"
        ctrl = str(a.get("control") or "11").strip()
        ctrl = re.sub(r"^0[xX]", "", ctrl)
        if not re.fullmatch(r"[0-9A-Fa-f]{1,2}", ctrl):
            return False, "控制码必须是 1 字节十六进制（如 11）"
        data_hex = str(a.get("data_hex") or "").strip()
        if data_hex and not _HEX_RE.match(data_hex):
            return False, "数据域只能是十六进制字符（可含空格/逗号）"
        proto = str(a.get("protocol") or "DL/T 645").strip()
        if proto not in ("DL/T 645", "DL/T 698"):
            return False, f"协议只能是 DL/T 645 或 DL/T 698，收到 {proto}"
    elif name == "calc_meter_error":
        for field in ("standard_value", "tested_value"):
            try:
                float(a.get(field))
            except (TypeError, ValueError):
                return False, f"{field} 必须是数字"
        cls = str(a.get("accuracy_class") or "1.0").strip()
        if cls.upper() not in ACCURACY_LIMITS:
            return False, f"准确度等级不支持：{cls}（支持 0.2S/0.5S/0.2/0.5/1.0/2.0）"
    elif name == "web_search":
        v = str(a.get("query") or "").strip()
        if not v:
            return False, "搜索词不能为空"
        if len(v) > 200:
            return False, "搜索词过长（>200 字）"
    elif name == "load_skill":
        v = str(a.get("skill_id") or "").strip()
        if not v:
            return False, "技能 id 不能为空"
        if not re.fullmatch(r"[a-z][a-z0-9_]{1,49}", v):
            return False, "技能 id 只能是小写字母、数字、下划线"
    return True, ""


def validate_action(name: str, args: dict) -> tuple[bool, str]:
    """校验一次工具动作：白名单 + 参数规则；显式传入 ``_guard`` 时追加 guardrails 校验。

    默认行为与改造前完全一致：args 无 ``_guard`` 时直接放行，不做越权校验。
    ``_guard`` 可为 GuardContext 或描述字段的 dict（见 guardrails.policy.GuardContext）。
    """
    ok, reason = _check_params(name, args)
    if not ok:
        return False, reason

    guard = args.get("_guard") if isinstance(args, dict) else None
    if guard is None:
        return True, ""

    from .guardrails import check_tool_call, coerce_context

    ctx = coerce_context(guard)
    clean_args = {k: v for k, v in args.items() if k != "_guard"}
    decision = check_tool_call(name, clean_args, ctx)
    if not decision.allowed:
        return False, decision.reason
    return True, ""


# ---- 工具执行埋点：包在 @tool 之内，保持函数名 / docstring / 参数签名不变 ----
def _compress_tool_result(name: str, result):
    """把过长的工具输出按 L0→L1→L2→L3→L4 压缩；失败或不需要时原样返回。

    这是「上下文分级压缩」接入 Agent 主链路的唯一入口：
    单 Agent / 多 Agent / MCP 降级实现都复用同一组工具函数，改这里即可全链路生效。
    开关与阈值见 config.CONTEXT_COMPRESS。
    """
    if not isinstance(result, str) or not result:
        return result
    try:
        from .config import CONTEXT_COMPRESS

        if not CONTEXT_COMPRESS.get("enabled"):
            return result
        if len(result) <= int(CONTEXT_COMPRESS.get("tool_soft_limit") or 0):
            return result

        from .context_compressor import compress_tool_output

        budget = int(CONTEXT_COMPRESS.get("tool_budget") or 6000)
        compressed = compress_tool_output(result, tool=name, budget=budget)
        text = compressed.text or ""
        if not text:
            return result
        note = (
            f"\n[上下文压缩] {compressed.level.value}："
            f"{compressed.original_chars} → {compressed.compressed_chars} 字符"
        )
        cache_id = getattr(compressed, "cache_id", None)
        if cache_id:
            note += f"，原文已缓存（cache_id={cache_id}，可分页回取）"
        return text + note
    except Exception:  # noqa: BLE001 压缩失败绝不影响工具返回
        return result


def _observed_tool(name: str):
    """工具执行埋点装饰器：记录调用次数与失败次数（按工具名）。

    用 functools.wraps 保留原函数元信息，因此工具说明书与参数 Schema 不受影响；
    埋点异常被吞掉，绝不影响工具执行。返回值同时过一遍上下文压缩。
    """

    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            started = time.perf_counter()
            try:
                result = fn(*args, **kwargs)
            except Exception:
                try:
                    observe_tool(
                        name, False, (time.perf_counter() - started) * 1000, "exception"
                    )
                except Exception:  # noqa: BLE001
                    pass
                raise
            try:
                observe_tool(name, True, (time.perf_counter() - started) * 1000)
            except Exception:  # noqa: BLE001
                pass
            return _compress_tool_result(name, result)

        return wrapper

    return deco


# ---- 检索组：共享 retriever + 检索模式闭包 ----
def make_retrieval_tools(retriever, mode: str):
    """4 个检索类工具：内容检索 / 文件名 / 故障案例 / 多文档对比。"""
    cfg = RETRIEVE_MODES[mode]

    @tool
    @_observed_tool("search_meter_kb")
    def search_meter_kb(question: str) -> str:
        """检索电表知识库（产品说明书、通信协议、检定规程等）。
        需要电表型号参数、功能说明、接线、协议、故障处理等资料时调用，返回回答和来源文件。"""
        ok, reason = validate_action("search_meter_kb", {"question": question})
        if not ok:
            return f"[动作被拦截] {reason}"
        nodes = retriever.retrieve(question)
        if not nodes:
            return "未检索到相关内容"
        if cfg.use_rerank:
            raw_count = len(nodes)
            nodes = rerank_documents(question, nodes, cfg.rerank_top_k)
            files = len({n.node.metadata.get("file_name") for n in nodes})
            print(
                f"  [精排] 粗召回 {raw_count} 块 → {RERANK_MODEL} → "
                f"取 {len(nodes)} 块覆盖 {files} 个文件",
                flush=True,
            )
        return format_retrieved_nodes(nodes)

    @tool
    @_observed_tool("list_related_files")
    def list_related_files(question: str) -> str:
        """查询与问题相关的电表文档文件名列表，不返回具体内容。
        只需知道有哪些相关文件、或想先确认资料是否存在时调用。"""
        ok, reason = validate_action("list_related_files", {"question": question})
        if not ok:
            return f"[动作被拦截] {reason}"
        nodes = retriever.retrieve(question)
        if not nodes:
            return "未检索到相关文件"
        if cfg.use_rerank:
            nodes = rerank_documents(question, nodes, cfg.rerank_top_k)
        seen: set[str] = set()
        names: list[str] = []
        for n in nodes:
            fn = n.node.metadata.get("file_name", "未知")
            if fn not in seen:
                seen.add(fn)
                names.append(fn)
        return "相关文件：\n" + "\n".join(f"- {n}" for n in names)

    @tool
    @_observed_tool("search_fault_cases")
    def search_fault_cases(keyword: str) -> str:
        """检索电表故障码、故障现象与处理案例。
        遇到 "Err-08 是什么原因"、"电表报警"、"抄表失败" 等诊断类问题时调用，
        入参为故障码或故障现象关键词（如 Err-08、黑屏、通信失败）。"""
        ok, reason = validate_action("search_fault_cases", {"keyword": keyword})
        if not ok:
            return f"[动作被拦截] {reason}"
        nodes = retriever.retrieve(keyword)
        if not nodes:
            return "知识库中未找到相关故障案例"
        if cfg.use_rerank:
            nodes = rerank_documents(keyword, nodes, cfg.rerank_top_k)

        by_file: dict[str, list[str]] = {}
        for n in nodes:
            fn = n.node.metadata.get("file_name", "未知")
            snippet = " ".join(n.node.text.split())[:200]
            by_file.setdefault(fn, []).append(snippet)

        parts = []
        for fn, snippets in by_file.items():
            parts.append(f"[来源:{fn}]")
            parts.extend(f"- {s}" for s in snippets[:3])
        return "\n".join(parts)

    @tool
    @_observed_tool("compare_documents")
    def compare_documents(topic: str) -> str:
        """对比知识库中不同文档对同一主题（标准、参数、流程）的说法。
        遇到 "DL/T645 和 DL/T698 区别"、"新旧版本差异"、"不同资料说法不一致" 时调用，
        返回各文档的原文片段，供对比总结。"""
        ok, reason = validate_action("compare_documents", {"topic": topic})
        if not ok:
            return f"[动作被拦截] {reason}"
        nodes = retriever.retrieve(topic)
        if not nodes:
            return "未检索到相关文档"
        if cfg.use_rerank:
            nodes = rerank_documents(topic, nodes, cfg.rerank_top_k)

        by_file: dict[str, str] = {}
        for n in nodes:
            fn = n.node.metadata.get("file_name", "未知")
            snippet = " ".join(n.node.text.split())[:300]
            by_file[fn] = snippet  # 每文件保留最相关的 1 段

        if len(by_file) <= 1:
            return "只检索到单个文档，无法对比：\n" + "\n".join(
                f"[来源:{k}] {v}" for k, v in by_file.items()
            )
        return "\n".join(f"[来源:{k}]\n{v}" for k, v in by_file.items())

    @tool
    @_observed_tool("recommend_meter_model")
    def recommend_meter_model(requirements: str) -> str:
        """根据用电场景与技术要求筛选/推荐电表型号（如电压电流规格、精度等级、
        通信方式、费控/预付费、安装环境等）。返回候选型号资料片段，用于选型对比。"""
        ok, reason = validate_action(
            "recommend_meter_model", {"requirements": requirements}
        )
        if not ok:
            return f"[动作被拦截] {reason}"
        query = f"{requirements} 电表 型号 选型 技术参数"
        nodes = retriever.retrieve(query)
        if not nodes:
            return "知识库中未找到匹配的型号资料"
        if cfg.use_rerank:
            nodes = rerank_documents(query, nodes, cfg.rerank_top_k)
        by_file: dict[str, list[str]] = {}
        for n in nodes:
            fn = n.node.metadata.get("file_name", "未知")
            snippet = " ".join(n.node.text.split())[:300]
            by_file.setdefault(fn, []).append(snippet)
        parts = ["候选型号资料（供对比选型，请结合来源文件核对参数）："]
        for fn, snippets in by_file.items():
            parts.append(f"[来源:{fn}]")
            parts.extend(f"- {s}" for s in snippets[:2])
        return "\n".join(parts)

    return [
        search_meter_kb,
        list_related_files,
        search_fault_cases,
        compare_documents,
        recommend_meter_model,
    ]


# ---- 协议组：纯规则引擎，不调用大模型 ----
def make_protocol_tools():
    """报文校验工具（为后续协议工具扩展留口）。"""

    @tool
    @_observed_tool("check_protocol_frame")
    def check_protocol_frame(frame: str, protocol: str = "DL/T 645") -> str:
        """校验 DL/T 645 或 DL/T 698 报文是否合法（帧结构、长度域、校验和）。
        用户粘贴一段十六进制报文并要求校验、解析、判断是否符合协议时调用。
        入参 frame 为十六进制字符串（可含空格/逗号），protocol 为 "DL/T 645" 或 "DL/T 698"。"""
        ok, reason = validate_action(
            "check_protocol_frame", {"frame": frame, "protocol": protocol}
        )
        if not ok:
            return f"[动作被拦截] {reason}"
        return check_frame(frame, protocol)

    @tool
    @_observed_tool("parse_protocol_frame")
    def parse_protocol_frame(frame: str, protocol: str = "DL/T 645") -> str:
        """解析 DL/T 645 / DL/T 698 报文，输出通信地址、控制码、数据标识(DI)、
        数据内容与校验结果。用户粘贴报文要求解读、分析字段含义时调用。"""
        ok, reason = validate_action(
            "parse_protocol_frame", {"frame": frame, "protocol": protocol}
        )
        if not ok:
            return f"[动作被拦截] {reason}"
        return parse_frame(frame, protocol)

    @tool
    @_observed_tool("build_protocol_frame")
    def build_protocol_frame(
        address: str,
        control: str = "11",
        data_hex: str = "",
        protocol: str = "DL/T 645",
    ) -> str:
        """构造 DL/T 645 报文（自动计算长度域与校验和）。
        address 为 12 位 BCD 电表地址（如 000000000001）；control 默认 11（读数据）；
        data_hex 为数据域十六进制（读数据时填 4 字节数据标识 DI，如 00000100）。"""
        ok, reason = validate_action(
            "build_protocol_frame",
            {
                "address": address,
                "control": control,
                "data_hex": data_hex,
                "protocol": protocol,
            },
        )
        if not ok:
            return f"[动作被拦截] {reason}"
        return build_frame(address, control, data_hex, protocol)

    return [check_protocol_frame, parse_protocol_frame, build_protocol_frame]


# ---- 计算组：电表检定规则计算，不调用大模型 ----
def make_calc_tools():
    """检定误差计算与合格判定工具。"""

    @tool
    @_observed_tool("calc_meter_error")
    def calc_meter_error(
        standard_value: float, tested_value: float, accuracy_class: str = "1.0"
    ) -> str:
        """计算电表相对误差并按准确度等级判定是否合格。
        standard_value 为标准表折算值，tested_value 为被检表示值，
        accuracy_class 为准确度等级（0.2S/0.5S/0.2/0.5/1.0/2.0，默认 1.0）。"""
        ok, reason = validate_action(
            "calc_meter_error",
            {
                "standard_value": standard_value,
                "tested_value": tested_value,
                "accuracy_class": accuracy_class,
            },
        )
        if not ok:
            return f"[动作被拦截] {reason}"
        return calc_error_rule(standard_value, tested_value, accuracy_class)

    return [calc_meter_error]


# ---- 企业技能组：列出技能 / 读取技能操作规范 ----
def make_skill_tools():
    """Agent 按需发现并加载企业级 Skill 操作规范。"""
    from .skills.runtime import catalog_text, instruction_text

    @tool
    @_observed_tool("list_skills")
    def list_skills(config: RunnableConfig = None) -> str:
        """列出当前可用的企业技能（投标审核、故障排查、选型推荐、检定分析等）。
        遇到复杂专业任务时先查看有哪些技能可用。"""
        ok, reason = validate_action("list_skills", {})
        if not ok:
            return f"[动作被拦截] {reason}"
        from .skills.access import principal_from_config

        return catalog_text(principal_from_config(config))

    @tool
    @_observed_tool("load_skill")
    def load_skill(skill_id: str, config: RunnableConfig = None) -> str:
        """读取指定企业技能的完整操作规范（流程、输入要求、输出结构）。
        skill_id 可先通过 list_skills 查询，例如 bid_review、fault_diagnosis。"""
        ok, reason = validate_action("load_skill", {"skill_id": skill_id})
        if not ok:
            return f"[动作被拦截] {reason}"
        from .skills.access import principal_from_config

        return instruction_text(skill_id, principal_from_config(config))

    return [list_skills, load_skill]


# ---- 联网组：仅域外问题可用 ----
def make_web_tools():
    """联网搜索工具。域标记由 chat.py 通过 config.configurable 注入，
    工具线程里可读；域内问题执行前直接拦截，保证「域内只能走知识库」。"""

    @tool
    @_observed_tool("web_search")
    def web_search(query: str, config: RunnableConfig = None) -> str:
        """搜索互联网获取实时信息（时间、天气、新闻、最新政策等）。
        仅用于电表知识库之外的通用问题；电表相关问题请改用知识库检索工具。"""
        ok, reason = validate_action("web_search", {"query": query})
        if not ok:
            return f"[动作被拦截] {reason}"

        domain = "in"
        if config:
            domain = (config.get("configurable") or {}).get("domain") or "in"
        if domain != "out":
            return "[拦截] 当前为电表专业问题，禁止联网；请改用知识库检索工具。"

        base_url = SEARXNG_BASE_URL
        try:
            resp = httpx.get(
                f"{base_url}/search",
                params={
                    "q": query,
                    "format": "json",
                    "language": "zh-CN",
                    "safesearch": 0,
                },
                headers={"Accept": "application/json"},
                timeout=20.0,
            )
            resp.raise_for_status()
            items = resp.json().get("results", [])[:5]
        except Exception as exc:
            return f"联网搜索失败（SearXNG {base_url}）：{exc}"
        if not items:
            return "联网未搜到相关结果"
        return "\n".join(
            f"[{i.get('title', '')}]({i.get('url', '')}) {i.get('content', '')}"
            for i in items
        )

    return [web_search]
