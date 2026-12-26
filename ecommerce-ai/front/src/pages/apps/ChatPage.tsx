import { useCallback, useEffect, useRef, useState } from 'react';
import { Button, Segmented, Space, Switch, message } from 'antd';
import { StopOutlined } from '@ant-design/icons';
import { conversationApi, streamChat } from '../../api';
import type { Conversation, TraceEvent } from '../../api/types';
import { EmptyState, PageContainer } from '../../components/ui';
import ChatInput from './components/ChatInput';
import MessageBubble from './components/MessageBubble';
import type { ChatMsg } from './components/MessageBubble';
import SessionList from './components/SessionList';
import styles from './ChatPage.module.css';

const INPUT_MODES = [
  { label: '快速', value: 'fast' },
  { label: '深度', value: 'deep' },
];

/** 后端历史消息的 trace 为 JSON 字符串，统一解析为事件数组 */
function parseTrace(raw: unknown): TraceEvent[] {
  if (Array.isArray(raw)) return raw as TraceEvent[];
  if (typeof raw !== 'string' || raw.trim() === '') return [];
  try {
    const parsed: unknown = JSON.parse(raw);
    return Array.isArray(parsed) ? (parsed as TraceEvent[]) : [];
  } catch {
    return [];
  }
}

/** 更新最后一条 AI 消息（用于流式增量） */
function patchLast(msgs: ChatMsg[], patch: (m: ChatMsg) => ChatMsg): ChatMsg[] {
  return msgs.map((m, i) => (i === msgs.length - 1 && m.role === 'assistant' ? patch(m) : m));
}

function appendTrace(msgs: ChatMsg[], ev: TraceEvent): ChatMsg[] {
  return patchLast(msgs, (m) => ({ ...m, traces: [...(m.traces ?? []), ev] }));
}

/**
 * 智能问答控制器：会话增删改 + SSE 流式问答 + 停止生成。
 * 桌面与移动端共用，保证两端行为一致；SSE 语义与原页面完全一致。
 */
export function useChatController() {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [currentId, setCurrentId] = useState<string | null>(null);
  const [mode, setMode] = useState<'fast' | 'deep'>('fast');
  const [multi, setMulti] = useState(false);
  const [msgs, setMsgs] = useState<ChatMsg[]>([]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [listLoading, setListLoading] = useState(false);
  const abortRef = useRef<AbortController | null>(null);

  const loadConversations = useCallback(async () => {
    setListLoading(true);
    try {
      const data = await conversationApi.list();
      setConversations(data ?? []);
    } catch {
      // 拦截器已提示
    } finally {
      setListLoading(false);
    }
  }, []);

  const loadMessages = useCallback(async (id: string) => {
    try {
      const list = await conversationApi.messages(id);
      setMsgs(
        list.map((m) => ({
          role: m.role === 'assistant' ? 'assistant' : 'user',
          content: m.content,
          traces: parseTrace(m.trace),
        }))
      );
    } catch {
      setMsgs([]);
    }
  }, []);

  useEffect(() => {
    void loadConversations();
  }, [loadConversations]);

  const selectConversation = useCallback(
    (c: Conversation) => {
      if (c.id === currentId) return;
      setCurrentId(c.id);
      if (c.mode) setMode(c.mode);
      void loadMessages(c.id);
    },
    [currentId, loadMessages]
  );

  const createConversation = useCallback(async () => {
    const c = await conversationApi.create({ mode, multi });
    setConversations((prev) => [c, ...prev]);
    setCurrentId(c.id);
    setMsgs([]);
    return c;
  }, [mode, multi]);

  const removeConversation = useCallback(
    async (c: Conversation) => {
      await conversationApi.remove(c.id);
      setConversations((prev) => prev.filter((x) => x.id !== c.id));
      if (currentId === c.id) {
        setCurrentId(null);
        setMsgs([]);
      }
    },
    [currentId]
  );

  const changeMode = useCallback(
    async (v: 'fast' | 'deep') => {
      setMode(v);
      if (currentId) await conversationApi.update(currentId, { mode: v, multi });
    },
    [currentId, multi]
  );

  const toggleMulti = useCallback(
    (v: boolean) => {
      setMulti(v);
      if (currentId) {
        conversationApi.update(currentId, { mode, multi: v }).catch(() => undefined);
      }
    },
    [currentId, mode]
  );

  const send = useCallback(async () => {
    const question = input.trim();
    if (!question || sending) return;
    let threadId = currentId;
    if (!threadId) {
      try {
        const c = await createConversation();
        threadId = c.id;
      } catch {
        return;
      }
    }
    setMsgs((prev) => [
      ...prev,
      { role: 'user', content: question },
      { role: 'assistant', content: '', traces: [] },
    ]);
    setInput('');
    setSending(true);
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    try {
      await streamChat(
        { question, thread_id: threadId ?? undefined, mode, multi },
        {
          onToken: (t) =>
            setMsgs((prev) => patchLast(prev, (m) => ({ ...m, content: m.content + t }))),
          onTool: (name, content) =>
            setMsgs((prev) => appendTrace(prev, { type: 'tool', name, content })),
          onEvent: (p) =>
            setMsgs((prev) => appendTrace(prev, { type: 'event', content: JSON.stringify(p) })),
          onDone: (answer) =>
            setMsgs((prev) => patchLast(prev, (m) => (m.content ? m : { ...m, content: answer }))),
          onError: (m) => {
            message.error(m);
            // 错误必须落到气泡里：只弹 toast 的话，用户看到的是一条内容为空的回答（「…」）
            setMsgs((prev) =>
              patchLast(prev, (msg) => (msg.content ? msg : { ...msg, content: `⚠️ ${m}` })),
            );
          },
        },
        ctrl.signal
      );
    } catch {
      // 中止或网络异常：已收内容保留
    } finally {
      setSending(false);
      abortRef.current = null;
    }
  }, [input, sending, currentId, mode, multi, createConversation]);

  const stop = useCallback(() => {
    abortRef.current?.abort();
    setSending(false);
  }, []);

  return {
    conversations,
    currentId,
    mode,
    multi,
    msgs,
    input,
    sending,
    listLoading,
    setInput,
    selectConversation,
    createConversation,
    removeConversation,
    changeMode,
    toggleMulti,
    send,
    stop,
  };
}

/** 智能问答（桌面）：左侧会话列表 + 右侧流式消息 */
export default function ChatPage() {
  const chat = useChatController();
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [chat.msgs]);

  return (
    <PageContainer title="智能问答" description="多 Agent 流式问答，支持引用来源与协作模式">
      <div className={styles.layout}>
        <aside className={styles.sessionPane}>
          <SessionList
            conversations={chat.conversations}
            currentId={chat.currentId}
            loading={chat.listLoading}
            onSelect={chat.selectConversation}
            onDelete={chat.removeConversation}
            onCreate={chat.createConversation}
          />
        </aside>

        <section className={styles.chatPane}>
          <header className={styles.chatHeader}>
            <div className={styles.headerLeft}>
              <span className={styles.headerLabel}>模式</span>
              <Segmented
                value={chat.mode}
                options={INPUT_MODES}
                onChange={(v) => chat.changeMode(v as 'fast' | 'deep')}
              />
              <Space size={6}>
                <Switch size="small" checked={chat.multi} onChange={chat.toggleMulti} />
                <span className={styles.headerLabel}>多 Agent 协作</span>
              </Space>
            </div>
            {chat.sending ? (
              <Button icon={<StopOutlined />} onClick={chat.stop}>
                停止
              </Button>
            ) : null}
          </header>

          <div className={styles.messageList}>
            {chat.msgs.length === 0 ? (
              <div className={styles.emptyWrap}>
                <EmptyState
                  title={chat.currentId ? '开始提问吧' : '新建或选择会话后开始提问'}
                  description="回答支持 Markdown 与引用来源折叠查看"
                />
              </div>
            ) : (
              chat.msgs.map((m, i) => <MessageBubble key={i} message={m} />)
            )}
            <div ref={bottomRef} />
          </div>

          <div className={styles.composerWrap}>
            <ChatInput
              value={chat.input}
              onChange={chat.setInput}
              onSend={chat.send}
              sending={chat.sending}
            />
          </div>
        </section>
      </div>
    </PageContainer>
  );
}
