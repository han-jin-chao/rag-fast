import { Modal } from 'antd';
import styles from './modals.module.css';

interface PreviewModalProps {
  /** 是否打开 */
  open: boolean;
  /** 文件名（弹窗标题） */
  name: string;
  /** 文件全文纯文本 */
  content: string;
  onClose: () => void;
}

/** 文件预览弹窗：等宽展示解析后的纯文本 */
export default function PreviewModal({ open, name, content, onClose }: PreviewModalProps) {
  return (
    <Modal open={open} title={name} footer={null} width={720} onCancel={onClose}>
      <pre className={styles.codeBlock}>{content || '（无内容）'}</pre>
    </Modal>
  );
}
