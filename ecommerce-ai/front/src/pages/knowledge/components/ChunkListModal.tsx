import { Modal, Skeleton } from 'antd';
import { EmptyState } from '../../../components/ui';
import styles from './ChunkListModal.module.css';

interface ChunkListModalProps {
  open: boolean;
  /** 向量对应的文档片段 */
  chunks: Record<string, unknown>[];
  loading?: boolean;
  onClose: () => void;
}

/** 文档片段列表：向量库展开行「查看文档片段」的弹窗 */
export default function ChunkListModal({
  open,
  chunks,
  loading = false,
  onClose,
}: ChunkListModalProps) {
  return (
    <Modal title="文档片段" open={open} onCancel={onClose} footer={null} width={720}>
      {loading ? (
        <Skeleton active paragraph={{ rows: 4 }} />
      ) : chunks.length > 0 ? (
        <div className={styles.list}>
          {chunks.map((chunk, index) => (
            <div className={styles.item} key={String(chunk.id ?? index)}>
              <span className={styles.index}>#{index + 1}</span>
              <span className={styles.text}>
                {String(chunk.text ?? chunk.content ?? chunk.chunk ?? JSON.stringify(chunk))}
              </span>
            </div>
          ))}
        </div>
      ) : (
        <EmptyState title="暂无片段" description="该文档尚未切分片段，或片段已被清理" />
      )}
    </Modal>
  );
}
