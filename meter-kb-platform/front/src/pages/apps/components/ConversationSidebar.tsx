import { Button, Empty, Popconfirm } from 'antd';
import { CommentOutlined, DeleteOutlined, PlusOutlined } from '@ant-design/icons';
import type { Conversation } from '../../../api/types';
import styles from '../Chat.module.css';

interface ConversationSidebarProps {
  conversations: Conversation[];
  currentId: number | null;
  onSelect: (conv: Conversation) => void;
  onCreate: () => void;
  onDelete: (id: number) => void;
}

/**
 * 会话列表侧栏：桌面端作为左侧栏，移动端收进抽屉。
 * 只负责列表渲染与交互回调，不持有状态。
 */
export default function ConversationSidebar({
  conversations,
  currentId,
  onSelect,
  onCreate,
  onDelete,
}: ConversationSidebarProps) {
  return (
    <>
      <div className={styles.siderHeader}>
        <Button type="primary" block icon={<PlusOutlined />} onClick={onCreate}>
          新建会话
        </Button>
      </div>
      <div className={styles.convList}>
        {conversations.map((conv) => (
          <div
            key={conv.id}
            className={`${styles.convItem}${conv.id === currentId ? ` ${styles.convItemActive}` : ''}`}
            onClick={() => {
              if (conv.id === currentId) return;
              onSelect(conv);
            }}
          >
            <CommentOutlined className={styles.convIcon} />
            <span className={styles.convTitle}>{conv.title}</span>
            <Popconfirm
              title="删除会话将同时删除其 AI 记忆，确定？"
              onConfirm={(e) => {
                e?.stopPropagation();
                onDelete(conv.id);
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
          <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无会话" className={styles.convEmpty} />
        )}
      </div>
    </>
  );
}
