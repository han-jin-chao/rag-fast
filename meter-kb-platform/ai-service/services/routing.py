"""分流策略：本地直答 / 投标审核 / 域内域外路由 / auto 模式 RAG 与 Agent 选择。

从 routers/chat.py 抽离，属业务策略层：改分流规则只需动本文件，不碰 SSE 传输代码。
"""

from app_state import state
from meter_kb.bid_review import build_kb_context, is_bid_review_request, review_stream
from meter_kb.clock import answer_time_question, now_context
from meter_kb.config import (
    BID_REVIEW_DOC_CHARS,
    MAX_ATTACHMENT_CHARS,
    OUT_OF_DOMAIN_MIN_SCORE,
    QUERY_REWRITE,
)
from meter_kb.domain import is_meter_domain
from meter_kb.retriever import build_retriever, rerank_relevance
from meter_kb.skills import Principal, needs_human_confirmation
from meter_kb.skills import registry as skill_registry
from meter_kb.triage import should_escalate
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
def _retrieve_nodes(question: str):
    """检索候选 query（受 _maybe_rewrite 控制）。

    默认关闭时等价于改造前的 build_retriever(state.index, "fast").retrieve(question)；
    开启时对多路候选 query 逐一检索，并按节点去重后合并（保留先命中顺序），扩大召回。
    """
    queries = _maybe_rewrite(question)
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
                # 对话页暂未接人工确认 UI：关闭 HITL，避免图在 interrupt 处挂起后无法续跑。
                # 需要演示人在回路请走「多 Agent 协作工作台」（/agents/run 支持挂起-恢复）。
                initial["hitl_enabled"] = False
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
        if kind == "agent_end" and isinstance(ev.get("answer"), str) and ev["answer"]:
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
        msg = "多 Agent 工作流未产出答案，请重试或改用普通模式。"
        answer_parts.append(msg)
        yield {"type": "delta", "content": msg}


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

    # 2.5) 企业技能前置确定性路由：命中触发词后强制加载技能，并隔离可用工具白名单
    if not domain_out:
        principal = Principal(
            user_id=req.user_id,
            username=req.username,
            role=req.role,
            department=req.department,
        )
        matched = [
            (skill, score)
            for skill, score in skill_registry.match(original, principal=principal)
            if skill.id != "bid_review"
        ]
        if matched:
            skill = matched[0][0]
            if needs_human_confirmation(skill):
                msg = (
                    f"「{skill.name}」属于需人工确认的流程，已阻止在普通对话中自动执行。"
                    f"请前往左侧「技能中心」打开该技能，核对输入后由有权限的人员确认运行。"
                )
                yield {
                    "type": "route",
                    "mode": "agent",
                    "reason": f"命中企业技能：{skill.name}（需人工确认，转技能中心）",
                    "skillId": skill.id,
                    "skillName": skill.name,
                    "skillVersion": skill.version,
                }
                answer_parts.append(msg)
                yield {"type": "delta", "content": msg}
                return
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
            yield from agent_events(
                req, skill_mode, answer_parts, domain_out=False, skill=skill
            )
            return

    # 2.6) Triage：强多跳信号升级到多 Agent 工作流（仅域内；域外仍走联网 Agent）
    if not domain_out:
        escalate, reason = should_escalate(original)
        if escalate:
            yield {
                "type": "route",
                "mode": "agent",
                "path": "multi",
                "reason": f"升级到多 Agent 工作流（{reason}）",
            }
            yield from _multiagent_events(req, answer_parts)
            return

    if domain_out:
        # 域外问题默认走联网检索；仅当知识库内容确实相关时才用知识库直答。
        # 注意：混合检索对任何问题都会返回 top_k 个块，只判断"有没有节点"会被无关内容劫持。
        nodes = _retrieve_nodes(full_question)
        best = rerank_relevance(full_question, nodes)
        if best is not None and best >= OUT_OF_DOMAIN_MIN_SCORE:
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
            yield from rag_events(full_question, nodes, answer_parts)
            return
        yield {
            "type": "route",
            "mode": "agent",
            "reason": "域外问题，知识库无相关内容，转 Agent 联网检索（SearXNG）",
        }
        # 域外问题用 fast 模式（不精排），并把当前系统时间注入上下文
        agent_req = req.model_copy(
            update={"question": f"[{now_context()}]\n{full_question}"}
        )
        yield from agent_events(agent_req, "fast", answer_parts, domain_out=True)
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
            yield from rag_events(req.question, nodes, answer_parts)
        else:
            yield {
                "type": "route",
                "mode": "agent",
                "reason": "知识库无直接命中，转 Agent 多步排查",
            }
            yield from agent_events(req, "deep", answer_parts, domain_out=False)
    else:
        yield from agent_events(req, req.mode, answer_parts, domain_out=False)
