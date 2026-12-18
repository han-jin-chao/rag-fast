import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Alert,
  Button,
  Collapse,
  Empty,
  Input,
  Modal,
  Popconfirm,
  Segmented,
  Space,
  Spin,
  Switch,
  Tag,
  Tooltip,
  Typography,
  Upload,
  message,
} from 'antd';
import {
  ClusterOutlined,
  CommentOutlined,
  DeleteOutlined,
  DownloadOutlined,
  ExperimentOutlined,
  PaperClipOutlined,
  PlusOutlined,
  SendOutlined,
  StopOutlined,
  ToolOutlined,
} from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { chatEvalApi, conversationApi, fileApi } from '../api';
import { chatStream, chatStreamAttachments, type ChatStreamEvent } from '../api/chat';
import type { ChatMode, Conversation } from '../api/types';
import { useAuth } from '../context/AuthContext';
import EvalRunReportModal from '../components/EvalRunReportModal';

/** 文件名在文本中的命中区间 */
interface NameHit {
  start: number;
  end: number;
  /** 规范文件名（用于预览请求） */
  name: string;
  /** 文本中实际出现的形式（可能是短名，用于展示） */
  display: string;
}

/** 由完整文件名派生短名别名：如 国网DK93改动说明V207250.docx → V207250.docx */
function aliasesOf(name: string): string[] {
  const m = /^(.*?)(\.[A-Za-z0-9]+)$/.exec(name);
  if (!m) return [];
  const stem = m[1];
  const ext = m[2];
  return stem
    .split(/[^A-Za-z0-9]+/)
    .filter((t) => t.length >= 4)
    .map((t) => t + ext);
}

/** 别名/完整名 → 规范文件名，供回答正文精确匹配（含空格、括号、反引号也能命中） */
function buildAliasMap(names: string[]): Map<string, string> {
  const map = new Map<string, string>();
  for (const name of names) {
    if (!map.has(name)) map.set(name, name);
    for (const a of aliasesOf(name)) {
      if (!map.has(a)) map.set(a, name);
    }
  }
  return map;
}

/** 短名需要独立边界，避免把 V207250.docx 命中到更长文件名的中间 */
function hasAliasBoundary(text: string, start: number, len: number): boolean {
  const before = start > 0 ? text[start - 1] : '';
  const after = text[start + len] || '';
  return !/[A-Za-z0-9\u4e00-\u9fa5]/.test(before) && !/[A-Za-z0-9]/.test(after);
}

function findFileNames(text: string, dict: Map<string, string>): NameHit[] {
  if (!text || !dict.size) return [];
  const aliases = [...dict.keys()].sort((a, b) => b.length - a.length);
  const hits: NameHit[] = [];
  for (const alias of aliases) {
    const canonical = dict.get(alias) ?? alias;
    let idx = text.indexOf(alias);
    while (idx !== -1) {
      if (alias === canonical || hasAliasBoundary(text, idx, alias.length)) {
        hits.push({ start: idx, end: idx + alias.length, name: canonical, display: alias });
      }
      idx = text.indexOf(alias, idx + alias.length);
    }
  }
  hits.sort((a, b) => a.start - b.start || b.end - a.end);
  const out: NameHit[] = [];
  let last = -1;
  for (const h of hits) {
    if (h.start >= last) {
      out.push(h);
      last = h.end;
    }
  }
  return out;
}

/** 把命中到的文件名替换为可点击链接；同时吃掉包围的反引号，避免落进行内代码块 */
function linkifySources(text: string, dict: Map<string, string>): string {
  const hits = findFileNames(text, dict);
  if (!hits.length) return text;
  let out = '';
  let cursor = 0;
  for (const h of hits) {
    let start = h.start;
    let end = h.end;
    while (start > cursor && '`*_~'.includes(text[start - 1])) start -= 1;
    if (end < text.length && '`*_~'.includes(text[end])) end += 1;
    out += text.slice(cursor, start);
    out += `[${h.display}](preview:${encodeURIComponent(h.name)})`;
    cursor = end;
  }
  out += text.slice(cursor);
  return out;
}

/** 取 code 组件 children 的纯文本 */
function childrenToText(children: React.ReactNode): string {
  if (typeof children === 'string') return children;
  if (Array.isArray(children)) return children.map(childrenToText).join('');
  return '';
}

/** 文件预览返回体 */
interface DocumentPreview {
  fileName: string;
  content: string;
  format: string;
  truncated: boolean;
  source: string;
}

/** 允许作为问答附件的类型：图片 + 文档 */
const ATTACH_ACCEPT =
  '.png,.jpg,.jpeg,.gif,.webp,.bmp,.txt,.md,.csv,.docx,.pdf,.xlsx,.xls,.pptx';
/** 单附件上限，与后端 /attachments 保持一致 */
const MAX_ATTACH_BYTES = 15 * 1024 * 1024;
const MAX_ATTACH_COUNT = 5;

/** 工具调用轨迹（实时事件与历史 trace 共用） */
interface ToolTrace {
  step?: number;
  name?: string;
  args?: string;
  preview?: string;
  result?: string;
  mode?: string;
  reason?: string;
  warn?: string;
  valid?: boolean;
  /** 多 Agent 协作：角色名（调度/检索/撰写/评审） */
  agent?: string;
  /** 多 Agent 协作：事件类型（dispatch / agent_start / agent_end / tool） */
  kind?: string;
  /** 多 Agent 协作：事件文本 */
  text?: string;
  /** 多 Agent 协作：调度决策的下一跳 */
  next?: string;
  /** 命中的企业技能名称 / 版本（历史消息回显用） */
  skillName?: string;
  skillVersion?: string;
}

/** 多 Agent 事件类型 → 中文说明 */
const MA_KIND_LABELS: Record<string, string> = {
  dispatch: '任务分发',
  agent_start: '角色开始',
  agent_end: '角色完成',
  tool: '取证/工具',
  warn: '告警',
};

/** 页面本地消息结构（历史消息 + 流式消息统一渲染） */
interface LocalMessage {
  key: string;
  role: 'user' | 'assistant';
  content: string;
  tools: ToolTrace[];
  /** 用户本轮附带的附件名（仅本地展示） */
  attachments?: string[];
  streaming?: boolean;
  /** 评测轨迹 id（评测模式开启时由后端回传/回填） */
  traceId?: number;
  /** 该轨迹是否已沉淀为用例 */
  promoted?: boolean;
  /** 该轮用户问题（仅 assistant 消息，用于沉淀用例时展示） */
  question?: string;
  /** 本轮命中的企业技能（用于在回答上方显示「已加载技能」标签） */
  skill?: { name: string; version: string };
}

let msgSeq = 0;
const nextKey = () => `msg-${Date.now()}-${msgSeq++}`;

/** 工具名 → 中文说明（未收录的工具按原名展示） */
const TOOL_LABELS: Record<string, string> = {
  search_meter_kb: '检索知识库',
  list_related_files: '查找相关资料文件',
  search_fault_cases: '检索故障案例',
  check_protocol_frame: '校验 DL/T 报文',
  compare_documents: '对比文档内容',
};

const tracePreStyle: React.CSSProperties = {
  fontSize: 12,
  background: '#f6f8fa',
  padding: 8,
  borderRadius: 6,
  maxHeight: 200,
  overflow: 'auto',
  whiteSpace: 'pre-wrap',
  margin: 0,
};

/** 轨迹条目标题：区分分流 / 告警 / 工具调用三种条目 */
function renderTraceLabel(tool: ToolTrace) {
  if (tool.warn) {
    return (
      <Typography.Text type="warning" style={{ fontSize: 12 }}>
        {tool.warn}
      </Typography.Text>
    );
  }
  if (tool.agent) {
    const kindLabel = MA_KIND_LABELS[tool.kind ?? ''] ?? tool.kind ?? '';
    return (
      <Typography.Text style={{ fontSize: 12 }}>
        <ClusterOutlined /> {tool.agent}
        {kindLabel ? ` · ${kindLabel}` : ''}
        {tool.next ? ` → ${tool.next}` : ''}
      </Typography.Text>
    );
  }
  if (tool.mode && !tool.name) {
    const routed = tool.mode === 'rag' ? '直接知识库回答' : 'Agent 深度处理';
    return (
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        已切换为{routed}
        {tool.reason ? `（${tool.reason}）` : ''}
      </Typography.Text>
    );
  }
  const label = TOOL_LABELS[tool.name ?? ''] ?? tool.name ?? '工具调用';
  const illegal = tool.valid === false;
  return (
    <Typography.Text type={illegal ? 'danger' : 'secondary'} style={{ fontSize: 12 }}>
      <ToolOutlined /> {tool.step ? `第 ${tool.step} 步 · ` : ''}
      {label}
      {illegal
        ? ` · 动作非法（${tool.reason ?? '参数不合法'}）`
        : tool.valid === true
          ? ' · 动作合法'
          : ''}
      {tool.preview !== undefined || tool.result !== undefined ? ' · 已完成' : ' · 执行中…'}
    </Typography.Text>
  );
}

/** 轨迹条目内容：优先展示结果，其次入参，最后占位文案 */
function renderTraceContent(tool: ToolTrace) {
  if (tool.warn) {
    return (
      <Typography.Text type="warning" style={{ fontSize: 12 }}>
        {tool.warn}
      </Typography.Text>
    );
  }
  if (tool.agent) {
    return <pre style={tracePreStyle}>{tool.text || '（无内容）'}</pre>;
  }
  if (tool.mode && !tool.name) {
    return (
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        {tool.reason || (tool.mode === 'rag' ? '知识库命中，走纯 RAG 直答' : '知识库未命中，转 Agent 多工具排查')}
      </Typography.Text>
    );
  }
  const text = tool.preview ?? tool.result;
  if (text !== undefined) {
    return <pre style={tracePreStyle}>{text}</pre>;
  }
  if (tool.args) {
    return <pre style={tracePreStyle}>{tool.args}</pre>;
  }
  return (
    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
      工具执行中…
    </Typography.Text>
  );
}

/** 智能问答页：左侧会话列表 + 右侧流式聊天区 */
export default function ChatPage() {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [currentId, setCurrentId] = useState<number | null>(null);
  const [messages, setMessages] = useState<LocalMessage[]>([]);
  const [mode, setMode] = useState<ChatMode>('fast');
  // 评测模式：开启后本轮问答会被记录为评测轨迹，可一键沉淀为回归用例（记住上次选择）
  const [evalMode, setEvalMode] = useState(
    () => localStorage.getItem('chat.evalMode') === '1'
  );
  // 多 Agent 协作模式：开启后本轮问题交给「调度/检索/撰写/评审」多角色协作图处理（记住上次选择）
  const [multi, setMulti] = useState(
    () => localStorage.getItem('chat.multi') === '1'
  );
  const [input, setInput] = useState('');
  const [attachments, setAttachments] = useState<File[]>([]);
  const [sending, setSending] = useState(false);

  // 沉淀用例弹窗
  const [promoteTarget, setPromoteTarget] = useState<LocalMessage | null>(null);
  const [promoteGroup, setPromoteGroup] = useState('通用');
  const [promoteAnswer, setPromoteAnswer] = useState('');
  const [promoteSubmitting, setPromoteSubmitting] = useState(false);

  // 一键评测本次对话（仅管理员）：把当前会话的评测轨迹跑成评测批次
  const navigate = useNavigate();
  const { user } = useAuth();
  const [convReportRunId, setConvReportRunId] = useState<number | null>(null);

  // 来源文件预览
  const [preview, setPreview] = useState<{ fileName: string } | null>(null);
  const [previewContent, setPreviewContent] = useState<DocumentPreview | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [downloading, setDownloading] = useState(false);
  // 已登记文件名别名表：用于识别回答中的来源文件（含空格/括号/反引号/短名也能命中）
  const [fileDict, setFileDict] = useState<Map<string, string>>(new Map());
  const [historyLoading, setHistoryLoading] = useState(false);
  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  // 跟踪当前会话 id（供流式回调判断事件是否仍属于当前会话）
  const currentIdRef = useRef<number | null>(null);
  // 当前进行中的流所属会话 id
  const activeConvIdRef = useRef<number | null>(null);
  // 本轮问题：评测模式下用于回填轨迹 id
  const pendingQuestionRef = useRef<string>('');

  const current = conversations.find((c) => c.id === currentId) ?? null;

  // 加载历史消息并切换到指定会话
  const selectConversation = useCallback(async (conv: Conversation) => {
    // 切换会话时中止上一轮生成：旧流事件与评测轨迹回填不再落到新会话
    if (abortRef.current) {
      abortRef.current.abort();
      abortRef.current = null;
      activeConvIdRef.current = -1;
    }
    setCurrentId(conv.id);
    setMode(conv.mode);
    setHistoryLoading(true);
    try {
      const history = await conversationApi.messages(conv.id);
      setMessages(
        history.map((m) => {
          const traceTools = (m.trace as ToolTrace[]) || [];
          // 从落库轨迹里恢复本轮命中的技能，保证刷新/重进后仍显示「已加载技能」
          const skillEntry = traceTools.find((t) => t.skillName);
          return {
            key: `history-${m.id}`,
            role: m.role,
            content: m.content,
            tools: traceTools,
            skill: skillEntry?.skillName
              ? { name: skillEntry.skillName, version: skillEntry.skillVersion ?? '' }
              : undefined,
          };
        })
      );
    } finally {
      setHistoryLoading(false);
    }
  }, []);

  // 加载会话列表；selectFirst 为 true 时自动选中第一个会话
  const loadConversations = useCallback(
    async (selectFirst: boolean) => {
      const list = await conversationApi.list();
      setConversations(list);
      if (selectFirst) {
        if (list.length > 0) {
          await selectConversation(list[0]);
        } else {
          setCurrentId(null);
          setMessages([]);
        }
      }
    },
    [selectConversation]
  );

  useEffect(() => {
    loadConversations(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // 开关选择写入本地存储，切换页面/刷新后保持
  useEffect(() => {
    localStorage.setItem('chat.evalMode', evalMode ? '1' : '0');
  }, [evalMode]);

  useEffect(() => {
    localStorage.setItem('chat.multi', multi ? '1' : '0');
  }, [multi]);

  // 加载已登记文件名清单（失败不阻塞问答）
  useEffect(() => {
    fileApi
      .names()
      .then((list) => setFileDict(buildAliasMap(list)))
      .catch(() => undefined);
  }, []);

  // 消息变化时滚动到底部
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  // 同步 currentId 到 ref，供流式事件回调读取最新值
  useEffect(() => {
    currentIdRef.current = currentId;
  }, [currentId]);

  // 新建会话并自动选中
  const handleCreate = async () => {
    const conv = await conversationApi.create({ mode });
    setConversations((prev) => [conv, ...prev]);
    setCurrentId(conv.id);
    setMode(conv.mode);
    setMessages([]);
  };

  // 删除会话（即删除该会话的 AI 记忆）
  const handleDelete = async (id: number) => {
    await conversationApi.remove(id);
    const rest = conversations.filter((c) => c.id !== id);
    setConversations(rest);
    if (id === currentId) {
      // 删除的是当前会话：切到第一个，否则空态
      if (rest.length > 0) {
        await selectConversation(rest[0]);
      } else {
        setCurrentId(null);
        setMessages([]);
      }
    }
  };

  // 重命名当前会话
  const handleRename = async (title: string) => {
    if (!current || !title.trim()) return;
    const updated = await conversationApi.update(current.id, {
      title: title.trim(),
    });
    setConversations((prev) =>
      prev.map((c) => (c.id === updated.id ? updated : c))
    );
  };

  // 切换模式并保存到后端
  const handleModeChange = async (value: ChatMode) => {
    setMode(value);
    if (current) {
      const updated = await conversationApi.update(current.id, { mode: value });
      setConversations((prev) =>
        prev.map((c) => (c.id === updated.id ? updated : c))
      );
    }
  };

  /** 更新消息列表中最后一条 assistant 消息 */
  const updateLastAssistant = (updater: (msg: LocalMessage) => LocalMessage) => {
    setMessages((prev) => {
      const next = [...prev];
      for (let i = next.length - 1; i >= 0; i--) {
        if (next[i].role === 'assistant') {
          next[i] = updater(next[i]);
          break;
        }
      }
      return next;
    });
  };

  // 处理 SSE 事件
  const handleEvent = (event: ChatStreamEvent) => {
    // 已切换到其他会话：忽略旧会话的流事件，避免污染新会话消息
    if (
      activeConvIdRef.current !== null &&
      activeConvIdRef.current !== currentIdRef.current
    ) {
      return;
    }
    switch (event.type) {
      case 'route':
        // 路由分流：告知本轮走的是纯 RAG 直答还是 Agent；命中技能时记录技能标签
        updateLastAssistant((m) => ({
          ...m,
          skill: event.skillName
            ? { name: event.skillName, version: event.skillVersion ?? '' }
            : m.skill,
          tools: [
            ...m.tools,
            {
              mode: event.mode,
              reason:
                event.reason ??
                (event.files && event.files.length
                  ? `命中 ${event.files.length} 个文件`
                  : ''),
              skillName: event.skillName,
              skillVersion: event.skillVersion,
            },
          ],
        }));
        break;
      case 'warn':
        message.warning(event.message);
        updateLastAssistant((m) => ({
          ...m,
          tools: [...m.tools, { warn: event.message }],
        }));
        break;
      case 'tool':
        // AI 开始调用工具：追加一条轨迹（含第几步、入参）
        updateLastAssistant((m) => ({
          ...m,
          tools: [
            ...m.tools,
            {
              name: event.name,
              args: event.args,
              step: event.step,
              valid: event.valid,
              reason: event.reason,
            },
          ],
        }));
        break;
      case 'tool_result':
        // 工具返回预览：填充到最近一条未完成的轨迹上
        updateLastAssistant((m) => {
          const tools = [...m.tools];
          const idx = tools.findIndex(
            (t) => t.name && t.preview === undefined && !t.mode && !t.warn
          );
          if (idx >= 0) {
            tools[idx] = { ...tools[idx], preview: event.preview };
          } else {
            tools.push({ name: '工具结果', preview: event.preview });
          }
          return { ...m, tools };
        });
        break;
      case 'ma':
        // 多 Agent 协作事件：调度决策 / 角色起止 / 取证工具，按角色追加到轨迹
        updateLastAssistant((m) => ({
          ...m,
          tools: [
            ...m.tools,
            {
              agent: event.agent,
              kind: event.kind,
              text: event.text,
              next: event.next,
            },
          ],
        }));
        break;
      case 'delta':
        // 回答增量文本，逐字追加
        updateLastAssistant((m) => ({ ...m, content: m.content + event.content }));
        break;
      case 'done':
        updateLastAssistant((m) => ({ ...m, streaming: false }));
        break;
      case 'eval_trace':
        // 评测轨迹已记录：把 traceId 挂到本轮回答上（流可能已因 done 提前结束，缺失时由 send 回填）
        updateLastAssistant((m) => (m.traceId ? m : { ...m, traceId: event.id }));
        break;
      case 'error':
        message.error(event.message || '回答生成失败');
        updateLastAssistant((m) => ({ ...m, streaming: false }));
        break;
    }
  };

  /** 评测模式下：流结束后回填本轮问题对应的轨迹 id（done 事件可能先于轨迹事件到达） */
  const attachLatestTrace = async (question: string) => {
    try {
      const data = await chatEvalApi.list({ page: 1, size: 10 });
      const trace = data.records.find((t) => t.question === question);
      if (!trace) return;
      setMessages((prev) => {
        const next = [...prev];
        for (let i = next.length - 1; i >= 0; i--) {
          if (next[i].role === 'assistant' && !next[i].traceId && !next[i].streaming) {
            next[i] = { ...next[i], traceId: trace.id, promoted: trace.promoted };
            break;
          }
        }
        return next;
      });
    } catch {
      /* 回填失败不影响问答 */
    }
  };

  /** 把评测轨迹沉淀为评测用例 */
  const handlePromote = async () => {
    if (!promoteTarget?.traceId) return;
    setPromoteSubmitting(true);
    try {
      const res = await chatEvalApi.promote({
        traceId: promoteTarget.traceId,
        groupName: promoteGroup || '通用',
        expectedAnswer: promoteAnswer || undefined,
      });
      message.success(`已沉淀为用例 #${res.caseId}（${res.groupName}）`);
      setMessages((prev) =>
        prev.map((m) =>
          m.traceId === promoteTarget.traceId ? { ...m, promoted: true } : m
        )
      );
      setPromoteTarget(null);
      setPromoteAnswer('');
    } catch (e) {
      message.error((e as Error).message || '沉淀用例失败');
    } finally {
      setPromoteSubmitting(false);
    }
  };

  /** 一键评测本次对话：后端把本会话的评测轨迹跑成评测批次 */
  const handleEvalConversation = async () => {
    if (currentId == null) {
      message.warning('请先发送一条消息，再评测本次对话');
      return;
    }
    try {
      const run = await chatEvalApi.evaluateConversation(currentId);
      setConvReportRunId(run.id);
    } catch {
      // 拦截器已提示
    }
  };

  // 发送消息：有附件走 multipart 链路，附件由后端解析后随本轮问题一起参与检索与回答
  const handleSend = async () => {
    const question = input.trim();
    if (!question || sending) return;
    const files = attachments;
    // 多 Agent 协作只区分 fast / deep；auto 统一按 deep 处理
    const sendMode: ChatMode = multi ? (mode === 'auto' ? 'deep' : mode) : mode;

    // 没有会话时先自动创建一个
    let convId = currentId;
    if (convId === null) {
      const conv = await conversationApi.create({
        title: question.slice(0, 20),
        mode,
      });
      setConversations((prev) => [conv, ...prev]);
      setCurrentId(conv.id);
      convId = conv.id;
    }

    setInput('');
    setAttachments([]);
    setSending(true);
    activeConvIdRef.current = convId;
    pendingQuestionRef.current = question;
    // 追加用户消息与 assistant 占位消息
    setMessages((prev) => [
      ...prev,
      {
        key: nextKey(),
        role: 'user',
        content: question,
        tools: [],
        attachments: files.length > 0 ? files.map((f) => f.name) : undefined,
      },
      { key: nextKey(), role: 'assistant', content: '', tools: [], streaming: true, question },
    ]);

    const controller = new AbortController();
    abortRef.current = controller;
    try {
      if (files.length > 0) {
        await chatStreamAttachments(
          { conversationId: convId, question, mode: sendMode, files, evalMode, multi },
          handleEvent,
          controller.signal
        );
      } else {
        await chatStream(
          { conversationId: convId, question, mode: sendMode, evalMode, multi },
          handleEvent,
          controller.signal
        );
      }
    } catch (error) {
      // 主动停止不算错误
      if ((error as Error).name !== 'AbortError') {
        message.error((error as Error).message || '发送失败，请稍后重试');
      }
    } finally {
      // 已切走会话（或主动停止后切换）：本轮结果不再回填到当前消息列表
      const stillCurrent = activeConvIdRef.current === convId;
      if (stillCurrent && evalMode) {
        await attachLatestTrace(question);
      }
      if (stillCurrent) {
        updateLastAssistant((m) => ({ ...m, streaming: false }));
      }
      setSending(false);
      abortRef.current = null;
      // 刷新会话列表（标题/更新时间可能变化），保持当前选中
      conversationApi.list().then(setConversations).catch(() => undefined);
    }
  };

  // 停止生成
  const handleStop = () => {
    abortRef.current?.abort();
  };

  /** 点击回答里的来源文件名：打开该文件全文预览 */
  const openPreview = async (fileName: string) => {
    setPreview({ fileName });
    setPreviewContent(null);
    setPreviewLoading(true);
    try {
      setPreviewContent(await fileApi.documentContent(fileName));
    } catch (e) {
      message.error(`无法预览「${fileName}」：${(e as Error).message}`);
      setPreview(null);
    } finally {
      setPreviewLoading(false);
    }
  };

  /** 下载预览全文为 txt（与检索页下载口径一致） */
  const handleDownloadPreview = () => {
    if (!previewContent?.content) return;
    const blob = new Blob([previewContent.content], {
      type: 'text/plain;charset=utf-8',
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = previewContent.fileName.replace(/\.[^.]+$/, '') + '.txt';
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  };

  // Enter 发送，Shift+Enter 换行
  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  return (
    <div className="chat-page">
      {/* 左侧会话列表 */}
      <div className="chat-sider">
        <div className="chat-sider-header">
          <Button type="primary" block icon={<PlusOutlined />} onClick={handleCreate}>
            新建会话
          </Button>
        </div>
        <div className="chat-conv-list">
          {conversations.map((conv) => (
            <div
              key={conv.id}
              className={`chat-conv-item${conv.id === currentId ? ' active' : ''}`}
              onClick={() => {
                if (conv.id === currentId) return;
                // AI 回答中切换会话：先中断当前流，再切换，避免旧流污染新会话
                if (sending) abortRef.current?.abort();
                selectConversation(conv);
              }}
            >
              <CommentOutlined style={{ marginRight: 8 }} />
              <span className="chat-conv-title">{conv.title}</span>
              <Popconfirm
                title="删除会话将同时删除其 AI 记忆，确定？"
                onConfirm={(e) => {
                  e?.stopPropagation();
                  handleDelete(conv.id);
                }}
                onCancel={(e) => e?.stopPropagation()}
              >
                <Button
                  type="text"
                  size="small"
                  danger
                  icon={<DeleteOutlined />}
                  onClick={(e) => e.stopPropagation()}
                />
              </Popconfirm>
            </div>
          ))}
          {conversations.length === 0 && (
            <Empty
              image={Empty.PRESENTED_IMAGE_SIMPLE}
              description="暂无会话"
              style={{ marginTop: 40 }}
            />
          )}
        </div>
      </div>

      {/* 右侧聊天主区 */}
      <div className="chat-main">
        <div className="chat-header">
          {current ? (
            <Typography.Text
              strong
              style={{ fontSize: 15 }}
              editable={{ onChange: handleRename, tooltip: '点击修改会话标题' }}
            >
              {current.title}
            </Typography.Text>
          ) : (
            <Typography.Text strong style={{ fontSize: 15 }}>
              新的对话
            </Typography.Text>
          )}
          <Space size={12}>
            <Tooltip title="开启后，每轮问答会自动记录评测轨迹，回答下方出现「存为用例」按钮，可一键沉淀为回归用例">
              <Space size={6}>
                <Switch
                  size="small"
                  checked={evalMode}
                  onChange={setEvalMode}
                  disabled={sending}
                />
                <Typography.Text style={{ fontSize: 13 }}>评测模式</Typography.Text>
              </Space>
            </Tooltip>
            <Tooltip title="由调度 Agent 分派任务，检索 Agent 并行取证，撰写 Agent 生成答案，评审 Agent 核查并可退回返工；协作轨迹与答案会实时显示在本对话中，并随会话保存。详细介绍见「多 Agent 协作工作台」。">
              <Space size={6}>
                <ClusterOutlined />
                <Switch
                  size="small"
                  checked={multi}
                  disabled={sending}
                  onChange={(checked) => {
                    setMulti(checked);
                    // 多 Agent 协作不支持附件：开启时清空已选附件，避免带附件进入协作链路
                    if (checked && attachments.length > 0) {
                      setAttachments([]);
                      message.info('已清空附件：多 Agent 协作模式暂不支持附件');
                    }
                  }}
                />
                <Typography.Text style={{ fontSize: 13 }}>多 Agent 协作</Typography.Text>
              </Space>
            </Tooltip>
            <Tooltip title="打开多 Agent 协作工作台：查看工作流拓扑、发起协作、回放历史轨迹">
              <Button
                size="small"
                type="link"
                style={{ padding: 0 }}
                onClick={() => navigate('/agents')}
              >
                协作工作台
              </Button>
            </Tooltip>
            <Segmented
              value={mode}
              onChange={(value) => handleModeChange(value as ChatMode)}
              options={[
                { label: '快速模式', value: 'fast' },
                { label: '智能模式', value: 'auto' },
                { label: '深度模式', value: 'deep' },
              ]}
            />
            {user?.role === 'ADMIN' && (
              <Tooltip title="把本会话在评测模式下记录的问答，一键跑成一次评测批次">
                <Button
                  size="small"
                  icon={<ExperimentOutlined />}
                  onClick={handleEvalConversation}
                  disabled={currentId == null}
                >
                  评测本次对话
                </Button>
              </Tooltip>
            )}
          </Space>
        </div>

        <div className="chat-messages">
          {historyLoading ? (
            <div style={{ textAlign: 'center', paddingTop: 80 }}>
              <Spin tip="加载历史消息…" />
            </div>
          ) : messages.length === 0 ? (
            <Empty
              description="开始提问吧，AI 将基于电表知识库为你解答"
              style={{ marginTop: 80 }}
            />
          ) : (
            messages.map((msg) =>
              msg.role === 'user' ? (
                <div className="msg-row user" key={msg.key}>
                  {msg.attachments && msg.attachments.length > 0 && (
                    <div style={{ marginBottom: 4, textAlign: 'right' }}>
                      <Space wrap>
                        {msg.attachments.map((name) => (
                          <Tag key={name} icon={<PaperClipOutlined />} color="blue">
                            {name}
                          </Tag>
                        ))}
                      </Space>
                    </div>
                  )}
                  <div className="msg-bubble-user">{msg.content}</div>
                </div>
              ) : (
                <div className="msg-row assistant" key={msg.key}>
                  <div style={{ maxWidth: '100%' }}>
                    {/* 技能标签：本轮由某个企业技能驱动时在回答上方醒目标示 */}
                    {msg.skill && (
                      <div className="msg-tools">
                        <Tag color="cyan">
                          已加载技能：{msg.skill.name}
                          {msg.skill.version ? ` v${msg.skill.version}` : ''}
                        </Tag>
                      </div>
                    )}
                    {/* 工具调用轨迹：小字折叠展示在回答上方（实时事件与历史 trace 共用） */}
                    {msg.tools.length > 0 && (
                      <div className="msg-tools">
                        <Collapse
                          ghost
                          size="small"
                          items={msg.tools.map((tool, index) => ({
                            key: index,
                            label: renderTraceLabel(tool),
                            children: renderTraceContent(tool),
                          }))}
                        />
                      </div>
                    )}
                    <div className="msg-bubble-assistant">
                      {msg.content ? (
                        <div
                          className={`markdown-body${msg.streaming ? ' streaming-cursor' : ''}`}
                        >
                          <ReactMarkdown
                            remarkPlugins={[remarkGfm]}
                            urlTransform={(url) => url}
                            components={{
                              a: ({ href, children }) => {
                                if (href && href.startsWith('preview:')) {
                                  const fileName = decodeURIComponent(
                                    href.slice('preview:'.length),
                                  );
                                  return (
                                    <a
                                      className="file-link"
                                      style={{ cursor: 'pointer' }}
                                      onClick={(e) => {
                                        e.preventDefault();
                                        openPreview(fileName);
                                      }}
                                    >
                                      {children}
                                    </a>
                                  );
                                }
                                return (
                                  <a href={href} target="_blank" rel="noreferrer">
                                    {children}
                                  </a>
                                );
                              },
                              // 行内代码 / 代码块内的文件名同样渲染为可点击链接
                              code: ({ node, className, children, ...props }) => {
                                const text = childrenToText(children);
                                const hits = findFileNames(text, fileDict);
                                if (!hits.length) {
                                  return (
                                    <code className={className} {...props}>
                                      {children}
                                    </code>
                                  );
                                }
                                const parts: React.ReactNode[] = [];
                                let cursor = 0;
                                hits.forEach((h, i) => {
                                  if (h.start > cursor) {
                                    parts.push(
                                      <span key={`t-${i}`}>
                                        {text.slice(cursor, h.start)}
                                      </span>,
                                    );
                                  }
                                  parts.push(
                                    <a
                                      key={`a-${i}`}
                                      className="file-link"
                                      style={{ cursor: 'pointer' }}
                                      onClick={(e) => {
                                        e.preventDefault();
                                        openPreview(h.name);
                                      }}
                                    >
                                      {h.display}
                                    </a>,
                                  );
                                  cursor = h.end;
                                });
                                if (cursor < text.length) {
                                  parts.push(<span key="tail">{text.slice(cursor)}</span>);
                                }
                                return (
                                  <code className={className} {...props}>
                                    {parts}
                                  </code>
                                );
                              },
                            }}
                          >
                            {linkifySources(msg.content, fileDict)}
                          </ReactMarkdown>
                        </div>
                      ) : msg.streaming ? (
                        <Typography.Text type="secondary">
                          <Spin size="small" /> 思考中…
                        </Typography.Text>
                      ) : (
                        <Typography.Text type="secondary">（无回答内容）</Typography.Text>
                      )}
                    </div>
                    {evalMode && msg.traceId && !msg.streaming && (
                      <div style={{ marginTop: 6 }}>
                        {msg.promoted ? (
                          <Tag color="green">已沉淀为评测用例</Tag>
                        ) : (
                          <Space size={8}>
                            <Button
                              size="small"
                              type="link"
                              style={{ padding: 0 }}
                              onClick={() => {
                                setPromoteTarget(msg);
                                setPromoteGroup('通用');
                                setPromoteAnswer('');
                              }}
                            >
                              存为用例
                            </Button>
                            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                              已记录评测轨迹 #{msg.traceId}
                            </Typography.Text>
                          </Space>
                        )}
                      </div>
                    )}
                  </div>
                </div>
              )
            )
          )}
          <div ref={bottomRef} />
        </div>

        {/* 底部输入区 */}
        <div className="chat-input-area">
          {attachments.length > 0 && (
            <div style={{ marginBottom: 8 }}>
              <Space wrap>
                {attachments.map((file, index) => (
                  <Tag
                    key={`${file.name}-${index}`}
                    closable
                    onClose={() =>
                      setAttachments((prev) => prev.filter((_, i) => i !== index))
                    }
                    icon={<PaperClipOutlined />}
                  >
                    {file.name}
                  </Tag>
                ))}
              </Space>
            </div>
          )}
          <Input.TextArea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={
              sending
                ? 'AI 正在回答中…'
                : multi
                  ? '多 Agent 协作：输入任务，调度/检索/撰写/评审将协同完成，轨迹实时显示'
                  : '输入问题，Enter 发送，Shift+Enter 换行；可附带图片或文档'
            }
            autoSize={{ minRows: 1, maxRows: 5 }}
            disabled={sending}
          />
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <Upload
              accept={ATTACH_ACCEPT}
              multiple
              showUploadList={false}
              beforeUpload={(file) => {
                if (multi) {
                  message.warning('多 Agent 协作模式暂不支持附件，如需附带资料请关闭该模式');
                  return false;
                }
                if (file.size > MAX_ATTACH_BYTES) {
                  message.error(`「${file.name}」超过 15MB，无法作为附件`);
                  return false;
                }
                if (attachments.length >= MAX_ATTACH_COUNT) {
                  message.error(`最多附带 ${MAX_ATTACH_COUNT} 个文件`);
                  return false;
                }
                setAttachments((prev) => [...prev, file]);
                return false;
              }}
            >
              <Tooltip title={multi ? '多 Agent 协作模式暂不支持附件' : '附带图片或文档'}>
                <Button icon={<PaperClipOutlined />} disabled={sending || multi}>
                  附件
                </Button>
              </Tooltip>
            </Upload>
            {sending ? (
              <Tooltip title="停止生成">
                <Button danger icon={<StopOutlined />} onClick={handleStop}>
                  停止
                </Button>
              </Tooltip>
            ) : (
              <Button
                type="primary"
                icon={<SendOutlined />}
                onClick={handleSend}
                disabled={!input.trim()}
              >
                发送
              </Button>
            )}
          </div>
        </div>
      </div>

      {/* 来源文件预览 */}
      <Modal
        open={!!preview}
        title={
          <Space size={8}>
            <span>{preview?.fileName || '文件预览'}</span>
            {previewContent && (
              <Tag color="blue">{previewContent.format?.toUpperCase?.() || 'TXT'}</Tag>
            )}
          </Space>
        }
        onCancel={() => setPreview(null)}
        width={900}
        destroyOnClose
        footer={
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {previewContent
                ? `${previewContent.content?.length ?? 0} 字符${
                    previewContent.source === 'milvus' ? ' · 来自知识库索引' : ''
                  }`
                : ''}
            </Typography.Text>
            <Space>
              <Button onClick={() => setPreview(null)}>关闭</Button>
              <Button
                type="primary"
                icon={<DownloadOutlined />}
                loading={downloading}
                disabled={!previewContent?.content}
                onClick={handleDownloadPreview}
              >
                下载全文
              </Button>
            </Space>
          </div>
        }
      >
        {previewLoading ? (
          <div style={{ textAlign: 'center', padding: 48 }}>
            <Spin />
          </div>
        ) : previewContent ? (
          <>
            {previewContent.truncated && (
              <Alert
                type="warning"
                showIcon
                message="内容较长，仅显示前 20 万字符"
                style={{ marginBottom: 12 }}
              />
            )}
            <pre
              className="doc-preview-pre"
              style={{
                whiteSpace: 'pre-wrap',
                wordBreak: 'break-word',
                maxHeight: '60vh',
                overflow: 'auto',
                background: '#f7f8fa',
                padding: 16,
                borderRadius: 8,
                margin: 0,
                fontFamily:
                  'Consolas, "Courier New", "Microsoft YaHei", Monaco, monospace',
              }}
            >
              {previewContent.content || '（该文件无法解析为文本）'}
            </pre>
          </>
        ) : null}
      </Modal>

      {/* 评测轨迹沉淀为用例 */}
      <Modal
        open={!!promoteTarget}
        title="存为评测用例"
        onCancel={() => setPromoteTarget(null)}
        onOk={handlePromote}
        confirmLoading={promoteSubmitting}
        okText="沉淀用例"
        destroyOnClose
      >
        <Space direction="vertical" size={12} style={{ width: '100%', marginTop: 12 }}>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            问题：
            <Typography.Text strong>{promoteTarget?.question ?? ''}</Typography.Text>
          </Typography.Text>
          <div>
            <Typography.Text style={{ fontSize: 13 }}>归属分组</Typography.Text>
            <Input
              value={promoteGroup}
              onChange={(e) => setPromoteGroup(e.target.value)}
              placeholder="如：故障类 / 协议类 / 校准规范类 / 安全合规类"
              style={{ marginTop: 4 }}
            />
          </div>
          <div>
            <Typography.Text style={{ fontSize: 13 }}>
              预期标准答案（可选，留空则用本次回答作为回归基线）
            </Typography.Text>
            <Input.TextArea
              value={promoteAnswer}
              onChange={(e) => setPromoteAnswer(e.target.value)}
              autoSize={{ minRows: 3, maxRows: 6 }}
              style={{ marginTop: 4 }}
            />
          </div>
        </Space>
      </Modal>

      <EvalRunReportModal
        runId={convReportRunId}
        title="本次对话评测结果"
        onClose={() => setConvReportRunId(null)}
        onViewReport={() => {
          setConvReportRunId(null);
          navigate('/eval-dashboard');
        }}
      />
    </div>
  );
}