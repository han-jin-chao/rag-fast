"""分流策略：本地直答 / 投标审核 / 域内域外路由 / auto 模式 RAG 与 Agent 选择。

从 routers/chat.py 抽离，属业务策略层：改分流规则只需动本文件，不碰 SSE 传输代码。
"""

from app_state import state
from meter_kb.bid_review import build_kb_context, is_bid_review_request, review_stream
from meter_kb.clock import answer_time_question, now_context
from meter_kb.config import (
    BID_REVIEW_DOC_CHARS,
    HITL,
    MAX_ATTACHMENT_CHARS,
    OUT_OF_DOMAIN_MIN_SCORE,
    QUERY_REWRITE,
    TERMINOLOGY,
)
from meter_kb.domain import is_meter_domain
from meter_kb.retriever import build_retriever, rerank_relevance
from meter_kb.skills import Principal, needs_human_confirmation
from meter_kb.skills import registry as skill_registry
from meter_kb.triage import plan_route
from schemas import ChatRequest
from services.agent_stream import agent_events
from services.rag_direct import rag_events


def _attachment_text(attachments, max_chars: int = MAX_ATTACHMENT_CHARS) -> str:
    """拼接附件文本并做总长度截断，避免超长附件撑爆上下文与记忆压缩。"""
    parts: list[str] = []
    budget = max_chars
    for a in attachments or []:
        if not isinstance(a, dict) or not a.get("text"):
            continue
        if budget <= 0:
            break
        raw = str(a["text"])
        piece = raw[:budget]
        budget -= len(piece)
        if len(piece) < len(raw):
            piece += "\n…（附件内容过长已截断）"
        parts.append(f"### 附件：{a.get('fileName', '未命名')}\n{piece}")
    return "\n\n".join(parts)


def _attachment_names(attachments) -> list[str]:
    return [
        str(a.get("fileName", ""))
        for a in (attachments or [])
        if isinstance(a, dict) and a.get("fileName")
    ]


def _compose_question(question: str, attachments) -> str:
    """把附件文本拼到问题后面，供本轮检索与回答参考（不写入知识库）。"""
    attach = _attachment_text(attachments)
    if not attach:
        return question
    return question + "\n\n【用户附件内容（仅本轮回答参考，不写入知识库）】\n" + attach


def _maybe_rewrite(question: str) -> list[str]:
    """查询改写（默认关闭）：返回用于检索的候选 query 列表。

    默认（QUERY_REWRITE["enabled"]=False）返回 [question]，与改造前的单次检索完全一致；
    开启时调用 meter_kb.query_rewrite.rewrite() 取多路变体，原问题置于首位并去重。
    任何异常都降级为 [question]，绝不影响主流程。
    注意：变体只用于检索召回，主问题语义仍由调用方用原文处理（不改回答语义）。
    """
    q = (question or "").strip()
    if not q or not QUERY_REWRITE.get("enabled"):
        return [question]
    try:
        from meter_kb.query_rewrite import rewrite

        result = rewrite(q, paths=QUERY_REWRITE.get("paths"))
    except Exception:  # noqa: BLE001 模块缺失 / 调用失败都降级为单查询
        return [question]
    queries = [question]
    for v in result.get("variants", []) or []:
        qv = (v.get("query") if isinstance(v, dict) else str(v or "")).strip()
        if qv and qv not in queries:
            queries.append(qv)
    return queries


# Triage 的判定逻辑在 meter_kb/triage.py（纯规则、可单测），本文件只负责按结论接线。
def _exact_terms(question: str) -> list[str]:
    """抽取领域术语（型号/规约号/故障码）用于检索精确增强；异常降级为空。

    规则词典在 meter_kb/rag_guard/terminology.py，开关 TERMINOLOGY["retrieve_boost"]。
    """
    if not TERMINOLOGY.get("retrieve_boost", True):
        return []
    try:
        from meter_kb.rag_guard.terminology import extract_terms

        terms: list[str] = []
        for t in extract_terms(question) or []:
            term = t.get("term") if isinstance(t, dict) else str(t or "")
            if term and term not in terms:
                terms.append(term)
        return terms[:5]
    except Exception:  # noqa: BLE001 术语识别失败不影响检索
        return []


def _intent_mismatch(question: str, nodes) -> str:
    """意图-召回错配检测：问题属于具体意图但召回无对应内容时返回提示，否则空串。"""
    try:
        from meter_kb.rag_guard.intent import classify_intent, detect_intent_mismatch

        intent = classify_intent(question)
        result = detect_intent_mismatch(question, intent, nodes)
        if isinstance(result, dict) and result.get("mismatch"):
            return str(result.get("reason") or "召回内容与问题意图不一致")
    except Exception:  # noqa: BLE001 意图检测失败不影响主流程
        pass
    return ""


def _retrieve_nodes(question: str):
    """检索候选 query（受 _maybe_rewrite 控制）。

    默认关闭时等价于改造前的 build_retriever(state.index, "fast").retrieve(question)；
    开启时对多路候选 query 逐一检索，并按节点去重后合并（保留先命中顺序），扩大召回。
    另外把规则识别到的领域术语拼进检索词，做精确增强（TERMINOLOGY.retrieve_boost）。
    """
    queries = _maybe_rewrite(question)
    terms = _exact_terms(question)
    if terms:
        boosted = question + " " + " ".join(terms)
        if boosted not in queries:
            queries = [boosted] + queries
    retriever = build_retriever(state.index, "fast")
    if len(queries) <= 1:
        return retriever.retrieve(queries[0] if queries else question)

    merged = []
    seen: set = set()
    for q in queries:
        for n in retriever.retrieve(q) or []:
            node = getattr(n, "node", n)
            key = (
                getattr(node, "node_id", None)
                or getattr(node, "id_", None)
                or getattr(node, "text", None)
                or id(n)
            )
            if key in seen:
                continue
            seen.add(key)
            merged.append(n)
    return merged


def _multiagent_events(req: ChatRequest, answer_parts: list[str]):
    """把 LangGraph 多 Agent 工作流桥接成 /chat 的 SSE 事件流。

    /chat 是同步生成器（FastAPI 放线程池跑），工作流是 async generator，
    所以用一个后台线程 + asyncio.run 驱动图，事件经队列回传，保证边跑边出、不整段缓冲。

    事件映射（对齐前端 Chat.tsx 已支持的 case）：
      · 工作流内部事件（调度 / 角色起止 / 取证）→ type="ma"
      · 定稿节点的 answer → type="delta"（按普通回答渲染，并写入 answer_parts 供归档）
      · 异常 → type="error"
    """
    import asyncio
    import queue as _queue
    import threading

    from meter_kb.multiagent import build_graph, new_run_state, set_event_sink

    q: _queue.Queue = _queue.Queue()
    sentinel = object()
    events: list[dict] = []
    thread_id = req.thread_id

    def _pump() -> None:
        async def _run() -> None:
            set_event_sink(events)
            try:
                graph = build_graph(state.index)
                initial = new_run_state(req.question, req.mode, thread_id, state.index)
                # 对话页暂未接人工确认 UI：默认关闭 HITL，避免图在 interrupt 处挂起后无法续跑。
                # 是否开启由 HITL["chat_enabled"] 显式控制（默认 false），不再硬编码魔法值。
                # 需要演示人在回路请走「多 Agent 协作工作台」（/agents/run 支持挂起-恢复）。
                initial["hitl_enabled"] = bool(HITL.get("chat_enabled", False))
                async for _ in graph.astream(
                    initial,
                    config={"configurable": {"thread_id": thread_id}},
                    stream_mode="updates",
                ):
                    while events:
                        q.put(events.pop(0))
            except Exception as exc:  # noqa: BLE001 图内异常转成事件，避免整条流中断
                q.put({"type": "error", "agent": "system", "text": str(exc)})
            finally:
                set_event_sink(None)
                q.put(sentinel)

        try:
            asyncio.run(_run())
        except Exception as exc:  # noqa: BLE001 事件循环本身起不来（如嵌套 loop）
            q.put({"type": "error", "agent": "system",
                   "text": f"多 Agent 调度失败：{exc}"})
            q.put(sentinel)

    threading.Thread(target=_pump, name="multiagent-bridge", daemon=True).start()

    answer = ""
    while True:
        ev = q.get()
        if ev is sentinel:
            break
        kind = ev.get("type")
        if kind == "agent_end" and isinstance(ev.get("answer"), str) and ev["answer"].strip():
            # 定稿事件：答案只发一次，作为普通 delta 渲染
            answer = ev["answer"]
            answer_parts.append(answer)
            yield {"type": "delta", "content": answer}
            continue
        if kind == "error":
            yield {"type": "error", "message": ev.get("text") or "多 Agent 执行失败"}
            continue
        # 其余（调度 / 角色起止 / 取证 / 部分结果）统一走 ma 轨迹
        yield {
            "type": "ma",
            "agent": ev.get("agent"),
            "kind": kind,
            "text": ev.get("text"),
            "next": ev.get("next"),
        }

    if not answer:
        # 不在这里写占位文案：交给 _multiagent_with_fallback 回退到单 Agent / 知识库直答，
        # 否则用户只会看到一句「未产出答案」而拿不到任何可用内容。
        return


# 域外问题走知识库直答的最低 rerank 分：比域内阈值（0.3）严得多。
# 实测：问「2026 充电桩补贴政策」时命中了「充电桩计量方案」文档（rerank 0.61），
# 模型只能回答「知识库暂无相关依据」，既浪费一轮调用又耽误联网。
# 0.65 的取值与业界置信度分档一致（0.65–0.80 才允许"带保留作答"，<0.45 直接走兜底）。
DOMAIN_OUT_RAG_MIN_SCORE = 0.65

# 「知识库无依据」的判定短语：命中即认为本轮 RAG 不可用，应转联网
NO_BASIS_MARKERS = (
    "暂无相关依据",
    "没有相关依据",
    "未找到相关",
    "知识库中未",
    "知识库暂无",
    "未包含相关",
    "未收录",
)


def _looks_like_no_basis(text: str) -> bool:
    """判断回答是否为「知识库无依据」的兜底话术。"""
    return any(marker in (text or "") for marker in NO_BASIS_MARKERS)


def _has_visible_text(parts: list[str], mark: int) -> bool:
    """从 mark 起是否有「可见文本」（空白 / 换行 / 空串都不算输出）。

    实测（deep 模式问「DTZ1352 的额定电压」）：模型打满工具预算后只吐出空白分片，
    ``answer_parts`` 长度增加但拼接结果 strip 后为空。旧判据用
    ``len(answer_parts) > mark``，把空白当成了有效输出，于是跳过兜底，
    前端气泡最终显示「（无回答内容）」。
    """
    return bool("".join(str(p or "") for p in parts[mark:]).strip())


def _agent_with_fallback(
    req: ChatRequest,
    mode: str,
    answer_parts: list[str],
    domain_out: bool,
    skill=None,
):
    """Agent 执行 + 空回答兜底。

    实测中 Agent 可能因防护中止或空回复导致本轮 0 字输出（用户看到空白、
    且已消耗 token）。这里在 Agent 未产出任何文本时回退到知识库直答，
    保证「至少给出一个可用答案」。
    """
    mark = len(answer_parts)
    yield from agent_events(req, mode, answer_parts, domain_out, skill)
    if _has_visible_text(answer_parts, mark):
        return

    # 域外问题没有知识库可回退：给一句明确的可执行提示，而不是让用户看到空白。
    if domain_out:
        msg = (
            "联网检索没有返回可用结果（可能是搜索服务超时，或触发了单轮工具调用上限）。"
            "建议换个问法重试，或稍后重试。"
        )
        answer_parts.append(msg)
        yield {"type": "delta", "content": msg}
        return

    nodes = _retrieve_nodes(req.question)
    if not nodes:
        msg = "本轮未能生成有效回答，请换个问法或补充关键参数后重试。"
        answer_parts.append(msg)
        yield {"type": "delta", "content": msg}
        return
    yield {
        "type": "route",
        "mode": "rag",
        "reason": "Agent 未产出文本（可能被防护中止或空回复），已回退知识库直答",
    }
    yield from rag_events(req.question, nodes, answer_parts)


def _compare_prompt(question: str) -> str:
    """对比类问题追加取证指令：先取两组原文，再逐项归纳差异。

    不追加指令时模型容易直接凭参数记忆作答，绕过知识库，答案不可溯源。
    """
    return (
        f"{question}\n\n"
        "【取证要求】先用 compare_documents 工具分别检索两个对比对象的原文条款，"
        "再基于检索结果逐项归纳差异（数据模型 / 通信帧格式 / 应用场景 / 兼容性）；"
        "若知识库只覆盖其中一方，明确说明缺口，不要凭外部资料臆测。"
    )


def _multiagent_with_fallback(req: ChatRequest, answer_parts: list[str]):
    """多 Agent 工作流 + 空结果兜底。

    多 Agent 是多轮编排（实测 27s 起步），一旦中途异常或定稿为空，用户会白等。
    这里在没有任何文本产出时回退到单 Agent，仍无输出再交给 _agent_with_fallback 的
    知识库直答兜底。
    """
    mark = len(answer_parts)
    yield from _multiagent_events(req, answer_parts)
    if _has_visible_text(answer_parts, mark):
        return
    yield {
        "type": "route",
        "mode": "agent",
        "path": "single",
        "reason": "多 Agent 工作流未产出答案，已回退单 Agent 执行",
    }
    yield from _agent_with_fallback(req, "fast", answer_parts, domain_out=False)


def answer_events(req: ChatRequest, answer_parts: list[str]):
    """完整分流优先级：本地时间直答 → 投标文件审核 → 域外（先知识库后联网）→ 域内 RAG/Agent。"""
    original = (req.question or "").strip()
    # 1) 日期/时间类问题本地直答：毫秒级返回，不走 Agent 和联网
    time_answer = answer_time_question(original)
    if time_answer:
        yield {
            "type": "route",
            "mode": "rag",
            "reason": "本地时间直答（不调用模型与联网）",
        }
        answer_parts.append(time_answer)
        yield {"type": "delta", "content": time_answer}
        return

    # 2) 投标文件 / 技术规范书合规审核：上传文档 + 审核意图时进入结构化审核流程
    names = _attachment_names(req.attachments)
    bid_doc = _attachment_text(req.attachments, BID_REVIEW_DOC_CHARS)
    if not bid_doc and len(original) > 400:
        bid_doc = original  # 长文本直接粘贴在提问里
    if is_bid_review_request(original, names, has_document=bool(bid_doc)):
        if bid_doc:
            bid_skill = skill_registry.get("bid_review")
            if bid_skill is not None and needs_human_confirmation(bid_skill):
                msg = (
                    "投标文件合规审核属于需人工确认的高风险流程，普通对话中不能自动执行。"
                    "请前往左侧「投标合规审核」菜单上传文件，勾选确认后由复核员或管理员运行。"
                )
                yield {
                    "type": "route",
                    "mode": "agent",
                    "reason": "投标审核需人工确认，已转独立审核菜单",
                }
                answer_parts.append(msg)
                yield {"type": "delta", "content": msg}
                return
            bid_active = bid_skill is not None and bid_skill.status == "active"
            bid_skill_name = bid_skill.name if bid_active else "投标文件合规审核"
            bid_skill_version = bid_skill.version if bid_active else 0
            yield {
                "type": "route",
                "mode": "agent",
                "reason": f"投标文件/技术规范书合规审核（已加载技能：{bid_skill_name}）",
                "skillId": "bid_review",
                "skillName": bid_skill_name,
                "skillVersion": bid_skill_version,
            }
            kb_context = build_kb_context(build_retriever(state.index, "fast"), bid_doc)
            for chunk in review_stream(original, bid_doc, kb_context):
                answer_parts.append(chunk)
                yield {"type": "delta", "content": chunk}
            return
        msg = (
            "请先上传需要审核的投标文件 / 技术规范书（支持 docx、pdf、xlsx、txt 等格式），"
            "再发送「审核」请求。"
        )
        answer_parts.append(msg)
        yield {"type": "delta", "content": msg}
        return

    full_question = _compose_question(original, req.attachments)
    req = req.model_copy(update={"question": full_question})
    domain_out = not is_meter_domain(original)

    # 2.5) 企业技能前置确定性路由：命中触发词后强制加载技能，并隔离可用工具白名单。
    # 只匹配「可直接执行」的技能（for_route=True 会跳过需人工确认的技能）：
    # 实测「电能表误差超差的原因有哪些」这类知识咨询曾被需人工确认的技能拦下，
    # 直接回复「请前往技能中心」，把普通问答变成死路。
    if not domain_out:
        principal = Principal(
            user_id=req.user_id,
            username=req.username,
            role=req.role,
            department=req.department,
        )
        matched = [
            (skill, score)
            for skill, score in skill_registry.match(
                original, principal=principal, for_route=True
            )
            if skill.id != "bid_review"
        ]
        if matched:
            skill = matched[0][0]
            skill_mode = "deep" if req.mode == "deep" else "fast"
            yield {
                "type": "route",
                "mode": "agent",
                "reason": f"命中企业技能：{skill.name}（前置强制加载，工具白名单隔离）",
                "skillId": skill.id,
                "skillName": skill.name,
                "skillVersion": skill.version,
                "allowedTools": list(skill.allowed_tools),
            }
            yield from _agent_with_fallback(
                req, skill_mode, answer_parts, domain_out=False, skill=skill
            )
            return

    # 2.6) Triage 三档路由：multi（多 Agent 编排）/ compare（单 Agent 对比）/ single。
    # 模式优先：fast 不升级，deep 无条件升级（见 triage.plan_route）。
    # 对比类不再进多 Agent：实测多 Agent 要 131 秒，单 Agent + compare_documents 约 20 秒。
    if not domain_out:
        tier, reason = plan_route(original, req.mode)
        if tier == "multi":
            yield {
                "type": "route",
                "mode": "agent",
                "path": "multi",
                "reason": f"升级到多 Agent 工作流（{reason}）",
            }
            yield from _multiagent_with_fallback(req, answer_parts)
            return
        if tier == "compare":
            yield {
                "type": "route",
                "mode": "agent",
                "path": "compare",
                "reason": f"对比类问题，走单 Agent + 对比取证（{reason}）",
            }
            yield from _agent_with_fallback(
                req.model_copy(update={"question": _compare_prompt(original)}),
                "deep",
                answer_parts,
                domain_out=False,
            )
            return

    if domain_out:
        # 域外问题默认走联网检索；仅当知识库内容确实相关时才用知识库直答。
        # 注意：混合检索对任何问题都会返回 top_k 个块，只判断"有没有节点"会被无关内容劫持。
        nodes = _retrieve_nodes(full_question)
        best = rerank_relevance(full_question, nodes)
        if best is not None and best >= max(OUT_OF_DOMAIN_MIN_SCORE, DOMAIN_OUT_RAG_MIN_SCORE):
            files = []
            for n in nodes:
                fn = n.node.metadata.get("file_name", "")
                if fn and fn not in files:
                    files.append(fn)
            yield {
                "type": "route",
                "mode": "rag",
                "files": files[:5],
                "reason": f"域外问题，但知识库内容相关（rerank {best:.2f}），优先用知识库回答",
            }
            # 意图-召回错配提示（不阻断回答，仅提示检索结果可能偏题）
            mismatch = _intent_mismatch(original, nodes)
            if mismatch:
                yield {"type": "guard", "blocked": False, "reason": mismatch}
            # 二次校验：相关分达标但模型仍可能答「知识库暂无相关依据」（实测 0.61 分命中
            # 「充电桩计量方案」，对「补贴政策」毫无帮助）。这里先缓冲再判定：
            # 命中无依据话术就丢弃本轮 RAG 文本，转联网，避免把废话当答案推给用户。
            mark = len(answer_parts)
            buffered = list(rag_events(full_question, nodes, answer_parts))
            rag_text = "".join(
                str(p.get("content") or "")
                for p in buffered
                if p.get("type") == "delta"
            )
            if not _looks_like_no_basis(rag_text):
                yield from buffered
                return
            # 回滚：清掉「无依据」的中间回答，改走联网
            del answer_parts[mark:]
            yield {
                "type": "route",
                "mode": "agent",
                "reason": "知识库仅弱相关且无可用依据，转 Agent 联网检索（SearXNG）",
            }
        else:
            yield {
                "type": "route",
                "mode": "agent",
                "reason": "域外问题，知识库无相关内容，转 Agent 联网检索（SearXNG）",
            }
        # 域外问题用 fast 模式（不精排），并把当前系统时间注入上下文。
        # 走 _agent_with_fallback：联网失败/打满工具预算时也要给用户一句明确提示。
        agent_req = req.model_copy(
            update={"question": f"[{now_context()}]\n{full_question}"}
        )
        yield from _agent_with_fallback(
            agent_req, "fast", answer_parts, domain_out=True
        )
        return
    if req.mode == "auto":
        nodes = _retrieve_nodes(req.question)
        if nodes:
            files = []
            for n in nodes:
                fn = n.node.metadata.get("file_name", "")
                if fn and fn not in files:
                    files.append(fn)
            yield {"type": "route", "mode": "rag", "files": files[:5]}
            # 域内 RAG 无依据时同样兜底：转 Agent 多步排查，而不是让用户拿到一句「没找到」
            mark = len(answer_parts)
            buffered = list(rag_events(req.question, nodes, answer_parts))
            rag_text = "".join(
                str(p.get("content") or "")
                for p in buffered
                if p.get("type") == "delta"
            )
            if not _looks_like_no_basis(rag_text):
                yield from buffered
                return
            del answer_parts[mark:]
            yield {
                "type": "route",
                "mode": "agent",
                "reason": "知识库命中但无可用依据，转 Agent 多步排查",
            }
            yield from _agent_with_fallback(req, "deep", answer_parts, domain_out=False)
        else:
            yield {
                "type": "route",
                "mode": "agent",
                "reason": "知识库无直接命中，转 Agent 多步排查",
            }
            yield from _agent_with_fallback(req, "deep", answer_parts, domain_out=False)
    else:
        yield from _agent_with_fallback(req, req.mode, answer_parts, domain_out=False)
