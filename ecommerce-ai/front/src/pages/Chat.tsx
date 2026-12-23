import { useEffect, useRef, useState } from 'react';
import {
  Avatar,
  Button,
  Card,
  Collapse,
  Empty,
  Input,
  List,
  Popconfirm,
  Segmented,
  Space,
  Spin,
  Switch,
  Tag,
  message,
} from 'antd';
import {
  DeleteOutlined,
  PlusOutlined,
  SendOutlined,
  StopOutlined,
  UserOutlined,
} from '@ant-design/icons';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { conversationApi, streamChat } from '../api';
import type { Conversation, TraceEvent } from '../api/types';

interface ChatMsg {
  role: 'user' | 'assistant';
  content: string;
  traces?: TraceEvent[];
}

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

/** 智能问答：左侧会话列表 + 右侧流式消息 */
export default function Chat() {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [currentId, setCurrentId] = useState<string | null>(null);
  const [mode, setMode] = useState<'fast' | 'deep'>('fast');
  const [multi, setMulti] = useState(false);
  const [msgs, setMsgs] = useState<ChatMsg[]>([]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [listLoading, setListLoading] = useState(false);
  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  const loadConversations = async () => {
    setListLoading(true);
    try {
      const data = await conversationApi.list();
      setConversations(data ?? []);
    } catch {
      // 拦截器已提示
    } finally {
      setListLoading(false);
    }
  };

  const loadMessages = async (id: string) => {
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
  };

  useEffect(() => {
    loadConversations();
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [msgs]);

  const selectConversation = (c: Conversation) => {
    if (c.id === currentId) return;
    setCurrentId(c.id);
    if (c.mode) setMode(c.mode);
    loadMessages(c.id);
  };

  const createConversation = async () => {
    const c = await conversationApi.create({ mode, multi });
    setConversations((prev) => [c, ...prev]);
    setCurrentId(c.id);
    setMsgs([]);
    return c;
  };

  const removeConversation = async (c: Conversation) => {
    await conversationApi.remove(c.id);
    setConversations((prev) => prev.filter((x) => x.id !== c.id));
    if (currentId === c.id) {
      setCurrentId(null);
      setMsgs([]);
    }
  };

  const changeMode = async (v: 'fast' | 'deep') => {
    setMode(v);
    if (currentId) await conversationApi.update(currentId, { mode: v, multi });
  };

  const send = async () => {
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
            setMsgs((prev) =>
              appendTrace(prev, { type: 'event', content: JSON.stringify(p) })
            ),
          onDone: (answer) =>
            setMsgs((prev) =>
              patchLast(prev, (m) => (m.content ? m : { ...m, content: answer }))
            ),
          onError: (m) => message.error(m),
        },
        ctrl.signal
      );
    } catch {
      // 中止或网络异常：已收内容保留
    } finally {
      setSending(false);
      abortRef.current = null;
    }
  };

  const stop = () => {
    abortRef.current?.abort();
    setSending(false);
  };

  return (
    <div>
      <div style={{ marginBottom: 12 }}>
        <span className="page-hero-title">智能问答</span>
      </div>
      <div style={{ display: 'flex', gap: 16, height: 'calc(100vh - 180px)', minHeight: 480 }}>
        {/* 会话列表 */}
        <Card
          className="enterprise-card"
          style={{ width: 280, flex: 'none' }}
          styles={{ body: { padding: 8, height: '100%', overflow: 'auto' } }}
          title={
            <Button
              type="dashed"
              block
              icon={<PlusOutlined />}
              onClick={createConversation}
            >
              新建会话
            </Button>
          }
        >
          <Spin spinning={listLoading}>
            <List
              dataSource={conversations}
              locale={{ emptyText: <Empty description="暂无会话" /> }}
              renderItem={(c) => (
                <List.Item
                  onClick={() => selectConversation(c)}
                  style={{
                    cursor: 'pointer',
                    padding: '8px 12px',
                    borderRadius: 8,
                    background: c.id === currentId ? '#e6f4ff' : undefined,
                  }}
                >
                  <List.Item.Meta
                    title={
                      <Space size={4}>
                        <span
                          style={{
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                            whiteSpace: 'nowrap',
                          }}
                        >
                          {c.title || '新会话'}
                        </span>
                        {c.multi ? <Tag color="purple">多Agent</Tag> : null}
                      </Space>
                    }
                  />
                  <Popconfirm
                    title="删除该会话？"
                    onConfirm={(e) => {
                      e?.stopPropagation();
                      removeConversation(c);
                    }}
                    onCancel={(e) => e?.stopPropagation()}
                  >
                    <DeleteOutlined
                      onClick={(e) => e.stopPropagation()}
                      style={{ color: '#bfbfbf' }}
                    />
                  </Popconfirm>
                </List.Item>
              )}
            />
          </Spin>
        </Card>

        {/* 消息区 */}
        <Card
          className="enterprise-card"
          style={{ flex: 1 }}
          styles={{ body: { display: 'flex', flexDirection: 'column', height: '100%' } }}
        >
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              paddingBottom: 12,
              borderBottom: '1px solid #f0f0f0',
            }}
          >
            <Space>
              <span>模式</span>
              <Segmented
                value={mode}
                options={INPUT_MODES}
                onChange={(v) => changeMode(v as 'fast' | 'deep')}
              />
              <Space size={6}>
                <Switch
                  size="small"
                  checked={multi}
                  onChange={(v) => {
                    setMulti(v);
                    if (currentId) {
                      conversationApi.update(currentId, { mode, multi: v }).catch(() => undefined);
                    }
                  }}
                />
                <span>多 Agent 协作</span>
              </Space>
            </Space>
            {sending ? (
              <Button icon={<StopOutlined />} onClick={stop}>
                停止
              </Button>
            ) : null}
          </div>

          <div style={{ flex: 1, overflow: 'auto', padding: '12px 8px' }}>
            {msgs.length === 0 ? (
              <Empty
                style={{ marginTop: 80 }}
                description={currentId ? '开始提问吧' : '新建或选择会话后开始提问'}
              />
            ) : (
              msgs.map((m, i) => (
                <div
                  key={i}
                  style={{
                    display: 'flex',
                    justifyContent: m.role === 'user' ? 'flex-end' : 'flex-start',
                    marginBottom: 16,
                    gap: 8,
                  }}
                >
                  {m.role === 'assistant' ? (
                    <Avatar icon={<UserOutlined />} style={{ background: '#1677ff', flex: 'none' }} />
                  ) : null}
                  <div
                    style={{
                      maxWidth: '78%',
                      padding: '10px 14px',
                      borderRadius: 12,
                      background: m.role === 'user' ? '#1677ff' : '#fff',
                      color: m.role === 'user' ? '#fff' : '#1f1f1f',
                      boxShadow: '0 2px 8px rgba(0,21,41,.06)',
                    }}
                  >
                    {m.role === 'assistant' ? (
                      <ReactMarkdown remarkPlugins={[remarkGfm]}>
                        {m.content || '…'}
                      </ReactMarkdown>
                    ) : (
                      m.content
                    )}
                    {m.traces && m.traces.length ? (
                      <Collapse
                        size="small"
                        style={{ marginTop: 8, background: '#fafafa' }}
                        items={[
                          {
                            key: 'trace',
                            label: `工具 / 事件（${m.traces.length}）`,
                            children: (
                              <div style={{ maxHeight: 220, overflow: 'auto' }}>
                                {m.traces.map((t, j) => (
                                  <div key={j} style={{ marginBottom: 6 }}>
                                    <Space size={6}>
                                      <Tag color="blue">{t.type || 'event'}</Tag>
                                      {t.agent ? <Tag color="geekblue">{t.agent}</Tag> : null}
                                      {t.name ? <b>{t.name}</b> : null}
                                    </Space>
                                    <pre
                                      style={{
                                        margin: '4px 0 0',
                                        whiteSpace: 'pre-wrap',
                                        fontSize: 12,
                                        color: '#595959',
                                      }}
                                    >
                                      {t.content || JSON.stringify(t.data ?? {})}
                                    </pre>
                                  </div>
                                ))}
                              </div>
                            ),
                          },
                        ]}
                      />
                    ) : null}
                  </div>
                </div>
              ))
            )}
            <div ref={bottomRef} />
          </div>

          <div style={{ paddingTop: 12, borderTop: '1px solid #f0f0f0' }}>
            <Input.TextArea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="输入问题，Enter 发送，Shift+Enter 换行"
              autoSize={{ minRows: 2, maxRows: 5 }}
              disabled={sending}
              onPressEnter={(e) => {
                if (!e.shiftKey) {
                  e.preventDefault();
                  send();
                }
              }}
            />
            <div style={{ marginTop: 8, textAlign: 'right' }}>
              <Button
                type="primary"
                icon={<SendOutlined />}
                onClick={send}
                disabled={!input.trim() || sending}
              >
                发送
              </Button>
            </div>
          </div>
        </Card>
      </div>
    </div>
  );
}
