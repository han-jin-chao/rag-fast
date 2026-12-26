import { Avatar, Collapse } from 'antd';
import { UserOutlined } from '@ant-design/icons';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import type { TraceEvent } from '../../../api/types';
import TraceList from './TraceList';
import styles from './chat.module.css';

/** 聊天消息（前端展示模型，traces 为已解析的事件数组） */
export interface ChatMsg {
  role: 'user' | 'assistant';
  content: string;
  traces?: TraceEvent[];
}

interface MessageBubbleProps {
  message: ChatMsg;
}

/** 单条消息气泡：用户右对齐纯文本，助手左对齐 Markdown + 引用来源折叠 */
export default function MessageBubble({ message }: MessageBubbleProps) {
  const isUser = message.role === 'user';

  return (
    <div className={`${styles.msgRow} ${isUser ? styles.msgRowUser : styles.msgRowAssistant}`}>
      {!isUser ? <Avatar className={styles.msgAvatar} size="small" icon={<UserOutlined />} /> : null}
      <div className={`${styles.bubble} ${isUser ? styles.bubbleUser : styles.bubbleAssistant}`}>
        {isUser ? (
          <div className={styles.bubbleText}>{message.content}</div>
        ) : (
          <div className={styles.markdown}>
            <ReactMarkdown remarkPlugins={[remarkGfm]}>{message.content || '…'}</ReactMarkdown>
          </div>
        )}
        {message.traces && message.traces.length ? (
          <Collapse
            className={styles.traceCollapse}
            size="small"
            items={[
              {
                key: 'trace',
                label: `工具 / 事件（${message.traces.length}）`,
                children: <TraceList traces={message.traces} />,
              },
            ]}
          />
        ) : null}
      </div>
    </div>
  );
}
