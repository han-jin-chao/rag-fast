import { Button, Empty, Popconfirm, Spin, Tag } from 'antd';
import { DeleteOutlined, PlusOutlined } from '@ant-design/icons';
import type { Conversation } from '../../../api/types';
import styles from './chat.module.css';

interface SessionListProps {
  conversations: Conversation[];
  currentId: string | null;
  loading: boolean;
  onSelect: (conversation: Conversation) => void;
  onDelete: (conversation: Conversation) => void;
  onCreate: () => void;
}

/** 会话列表：新建 + 选中 + 删除，桌面侧栏与移动抽屉共用 */
export default function SessionList({
  conversations,
  currentId,
  loading,
  onSelect,
  onDelete,
  onCreate,
}: SessionListProps) {
  return (
    <div className={styles.sessionList}>
      <Button type="dashed" block icon={<PlusOutlined />} className={styles.newSession} onClick={onCreate}>
        新建会话
      </Button>
      <Spin spinning={loading}>
        {conversations.length === 0 ? (
          <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无会话" />
        ) : (
          <div className={styles.sessionItems}>
            {conversations.map((c) => (
              <div
                key={c.id}
                className={`${styles.sessionItem} ${c.id === currentId ? styles.sessionItemActive : ''}`}
                role="button"
                tabIndex={0}
                onClick={() => onSelect(c)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    onSelect(c);
                  }
                }}
              >
                <div className={styles.sessionMain}>
                  <span className={styles.sessionTitle}>{c.title || '新会话'}</span>
                  {c.multi ? <Tag color="purple">多Agent</Tag> : null}
                </div>
                <Popconfirm
                  title="删除该会话？"
                  onConfirm={(e) => {
                    e?.stopPropagation();
                    onDelete(c);
                  }}
                  onCancel={(e) => e?.stopPropagation()}
                >
                  <DeleteOutlined
                    className={styles.sessionDelete}
                    onClick={(e) => e.stopPropagation()}
                  />
                </Popconfirm>
              </div>
            ))}
          </div>
        )}
      </Spin>
    </div>
  );
}
