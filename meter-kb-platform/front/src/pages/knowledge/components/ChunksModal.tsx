import { Alert, Card, Empty, Modal, Space, Tag, Tooltip, Typography } from 'antd';
import type { DocumentChunks } from '../../../api/types';
import styles from './modals.module.css';

interface ChunksModalProps {
  /** 是否打开 */
  open: boolean;
  /** 文件名（弹窗标题） */
  name: string;
  /** 加载中 */
  loading: boolean;
  /** 子母索引结构数据 */
  data: DocumentChunks | null;
  onClose: () => void;
}

/** 子母索引结构弹窗：母块全文 + 下属子块标签，说明「检索命中子块、对话喂母块」 */
export default function ChunksModal({ open, name, loading, data, onClose }: ChunksModalProps) {
  return (
    <Modal
      open={open}
      title={`子母索引结构：${name}`}
      footer={null}
      width={860}
      onCancel={onClose}
    >
      {loading ? (
        <div className={styles.loadingHint}>加载中…</div>
      ) : (
        <Space direction="vertical" size={12} className={styles.fullWidth}>
          <Alert
            type="info"
            showIcon
            message="检索命中「子块」，对话时把所属「母块」（更大上下文）喂给模型"
            description={`共 ${data?.parents.length ?? 0} 个母块 / ${data?.childCount ?? 0} 个子块`}
          />
          <div className={styles.chunkList}>
            {data?.parents.map((parent, index) => (
              <Card
                key={parent.parentId}
                size="small"
                className={styles.chunkCard}
                title={
                  <div className={styles.chunkCardTitle}>
                    <Tag>母块 {index + 1}</Tag>
                    <Typography.Text type="secondary" className={styles.hintText}>
                      {parent.children.length} 个子块
                    </Typography.Text>
                  </div>
                }
              >
                <pre className={styles.chunkText}>{parent.text}</pre>
                <div className={styles.fieldControl}>
                  <Typography.Text type="secondary" className={styles.hintText}>
                    子块：
                  </Typography.Text>
                  <Space size={4} wrap className={styles.presetRow}>
                    {parent.children.map((child) => (
                      <Tooltip key={child.id} title={child.text}>
                        <Tag className={styles.clickableTag}>#{child.index + 1}</Tag>
                      </Tooltip>
                    ))}
                  </Space>
                </div>
              </Card>
            ))}
            {(data?.parents.length ?? 0) === 0 ? (
              <Empty description="该文件尚未生成子母索引，请点击「重建索引」" />
            ) : null}
          </div>
        </Space>
      )}
    </Modal>
  );
}
