import { useCallback, useEffect, useRef, useState } from 'react';
import type { KeyboardEvent } from 'react';
import { message } from 'antd';
import { chatEvalApi, conversationApi, fileApi } from '../../../api';
import { chatStream, chatStreamAttachments, type ChatStreamEvent } from '../../../api/chat';
import type { ChatMode, Conversation } from '../../../api/types';
import { useAsync } from '../../../lib/useAsync';
import {
  buildAliasMap,
  nextKey,
  type DocumentPreview,
  type LocalMessage,
  type ToolTrace,
} from './chatShared';

/**
 * 智能问答控制器：会话列表、SSE 流式问答、评测轨迹、来源预览的唯一状态源。
 *
 * 桌面页（ChatPage）与移动页（ChatMobile）共用本 hook，只负责编排与渲染，
 * 流式语义（route / tool / tool_result / ma / delta / done / eval_trace / error）
 * 与原 Chat.tsx 完全一致。
 */
export function useChat() {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [currentId, setCurrentId] = useState<number | null>(null);
  const [messages, setMessages] = useState<LocalMessage[]>([]);
  const [mode, setMode] = useState<ChatMode>('fast');
  // 评测模式：开启后本轮问答会被记录为评测轨迹，可一键沉淀为回归用例（记住上次选择）
  const [evalMode, setEvalMode] = useState(
    () => localStorage.getItem('chat.evalMode') === '1'
  );
  // 多 Agent 协作模式：开启后本轮问题交给「调度/检索/撰写/评审」多角色协作图处理（记住上次选择）
  const [multi, setMulti] = useState(() => localStorage.getItem('chat.multi') === '1');
  const [input, setInput] = useState('');
  const [attachments, setAttachments] = useState<File[]>([]);
  const [sending, setSending] = useState(false);

  // 沉淀用例弹窗
  const [promoteTarget, setPromoteTarget] = useState<LocalMessage | null>(null);
  const [promoteGroup, setPromoteGroup] = useState('通用');
  const [promoteAnswer, setPromoteAnswer] = useState('');
  const [promoteSubmitting, setPromoteSubmitting] = useState(false);

  // 一键评测本次对话（仅管理员）：把当前会话的评测轨迹跑成评测批次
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
  const namesAsync = useAsync(() => fileApi.names(), []);
  useEffect(() => {
    if (namesAsync.data) setFileDict(buildAliasMap(namesAsync.data));
  }, [namesAsync.data]);

  // 消息变化时滚动到底部：仅在用户本来就停在底部附近时跟随。
  // 流式输出期间如果用户上滑看历史，强制拽回底部会打断阅读（移动端尤其明显）。
  useEffect(() => {
    const node = bottomRef.current;
    const scroller = node?.parentElement;
    if (!node) return;
    if (scroller) {
      const distance = scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight;
      if (distance > 240) return;
    }
    node.scrollIntoView({ behavior: 'smooth', block: 'end' });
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
    setConversations((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
  };

  // 切换模式并保存到后端
  const handleModeChange = async (value: ChatMode) => {
    setMode(value);
    if (current) {
      const updated = await conversationApi.update(current.id, { mode: value });
      setConversations((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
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
                (event.files && event.files.length ? `命中 ${event.files.length} 个文件` : ''),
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
        prev.map((m) => (m.traceId === promoteTarget.traceId ? { ...m, promoted: true } : m))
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

  /** 打开「存为用例」弹窗 */
  const openPromote = (msg: LocalMessage) => {
    setPromoteTarget(msg);
    setPromoteGroup('通用');
    setPromoteAnswer('');
  };

  /**
   * 发送一条问题（handleSend / handleRegenerate 共用）。
   * 有附件走 multipart 链路，附件由后端解析后随本轮问题一起参与检索与回答。
   */
  const runQuestion = async (question: string, files: File[]) => {
    if (!question || sending) return;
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

  /** 发送输入框内容 */
  const handleSend = () => runQuestion(input.trim(), attachments);

  /**
   * 重新生成：丢弃最后一条助手回答，用上一轮的问题重跑一次。
   *
   * 只删本地那条 assistant 消息（服务端已落库的原文不动，刷新后以库为准），
   * 复用同一条发送链路，因此路由 / 模式 / 评测开关行为完全一致。
   */
  const handleRegenerate = async () => {
    if (sending) return;
    const lastUser = [...messages].reverse().find((m) => m.role === 'user');
    if (!lastUser?.content) return;
    setMessages((prev) => {
      const next = [...prev];
      for (let i = next.length - 1; i >= 0; i--) {
        if (next[i].role === 'assistant') {
          next.splice(i, 1);
          break;
        }
      }
      return next;
    });
    await runQuestion(lastUser.content, []);
  };

  /** 复制回答全文（回答操作条用） */
  const copyAnswer = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      message.success('已复制到剪贴板');
    } catch {
      message.error('复制失败，请手动选择文本');
    }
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
  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  /** 追加附件（校验在输入区完成） */
  const addAttachment = useCallback((file: File) => {
    setAttachments((prev) => [...prev, file]);
  }, []);

  /** 移除指定附件 */
  const removeAttachment = useCallback((index: number) => {
    setAttachments((prev) => prev.filter((_, i) => i !== index));
  }, []);

  /** 清空全部附件（多 Agent 协作模式开启时） */
  const clearAttachments = useCallback(() => {
    setAttachments([]);
  }, []);

  return {
    // 状态
    conversations,
    currentId,
    current,
    messages,
    mode,
    evalMode,
    setEvalMode,
    multi,
    setMulti,
    input,
    setInput,
    attachments,
    sending,
    historyLoading,
    fileDict,
    bottomRef,
    // 弹窗状态
    preview,
    previewContent,
    previewLoading,
    downloading,
    setPreview,
    promoteTarget,
    setPromoteTarget,
    promoteGroup,
    setPromoteGroup,
    promoteAnswer,
    setPromoteAnswer,
    promoteSubmitting,
    convReportRunId,
    setConvReportRunId,
    // 会话操作
    selectConversation,
    createConversation: handleCreate,
    deleteConversation: handleDelete,
    renameConversation: handleRename,
    changeMode: handleModeChange,
    // 问答操作
    send: handleSend,
    stop: handleStop,
    regenerate: handleRegenerate,
    copyAnswer,
    onKeyDown: handleKeyDown,
    addAttachment,
    removeAttachment,
    clearAttachments,
    openPromote,
    // 预览 / 评测
    openPreview,
    downloadPreview: handleDownloadPreview,
    promote: handlePromote,
    evalConversation: handleEvalConversation,
  };
}
