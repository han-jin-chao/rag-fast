import { useEffect, useRef, useState } from 'react';
import { Button, Drawer, Segmented, Space, Switch } from 'antd';
import { StopOutlined, UnorderedListOutlined } from '@ant-design/icons';
import type { Conversation } from '../../api/types';
import { EmptyState } from '../../components/ui';
import ChatInput from './components/ChatInput';
import MessageBubble from './components/MessageBubble';
import SessionList from './components/SessionList';
import { useChatController } from './ChatPage';
import styles from './ChatMobile.module.css';

const INPUT_MODES = [
  { label: '快速', value: 'fast' },
  { label: '深度', value: 'deep' },
];

/** 智能问答（移动端）：全屏对话 + 底部输入框，会话收进抽屉 */
export default function ChatMobile() {
  const chat = useChatController();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [chat.msgs]);

  const handleSelect = (c: Conversation) => {
    chat.selectConversation(c);
    setDrawerOpen(false);
  };

  const handleCreate = async () => {
    await chat.createConversation();
    setDrawerOpen(false);
  };

  return (
    <div className={styles.page}>
      <div className={styles.toolbar}>
        <Button
          size="small"
          icon={<UnorderedListOutlined />}
          onClick={() => setDrawerOpen(true)}
          aria-label="打开会话列表"
        >
          会话
        </Button>
        <Segmented
          size="small"
          value={chat.mode}
          options={INPUT_MODES}
          onChange={(v) => chat.changeMode(v as 'fast' | 'deep')}
        />
        <Space size={4}>
          <Switch size="small" checked={chat.multi} onChange={chat.toggleMulti} />
          <span className={styles.toolbarLabel}>多Agent</span>
        </Space>
        {chat.sending ? (
          <Button size="small" icon={<StopOutlined />} onClick={chat.stop}>
            停止
          </Button>
        ) : null}
      </div>

      <div className={styles.messages}>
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

      <ChatInput
        docked
        value={chat.input}
        onChange={chat.setInput}
        onSend={chat.send}
        sending={chat.sending}
        placeholder="输入问题…"
      />

      <Drawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        placement="left"
        width={280}
        title="会话"
      >
        <SessionList
          conversations={chat.conversations}
          currentId={chat.currentId}
          loading={chat.listLoading}
          onSelect={handleSelect}
          onDelete={chat.removeConversation}
          onCreate={handleCreate}
        />
      </Drawer>
    </div>
  );
}
