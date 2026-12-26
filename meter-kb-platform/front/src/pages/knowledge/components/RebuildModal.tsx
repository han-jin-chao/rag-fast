import { useEffect, useState } from 'react';
import { Input, Modal, Space, Typography } from 'antd';
import styles from './modals.module.css';

interface RebuildModalProps {
  /** 是否打开 */
  open: boolean;
  /** 提交中 */
  submitting: boolean;
  onClose: () => void;
  /** 确认重建：返回用户填写的版本号（可能为空字符串，由页面决定自动生成） */
  onConfirm: (version: string) => void;
}

/** 重建索引弹窗：可填新版本号，留空由后端自动生成 */
export default function RebuildModal({ open, submitting, onClose, onConfirm }: RebuildModalProps) {
  const [version, setVersion] = useState('');

  // 关闭后清空输入，避免下次打开残留
  useEffect(() => {
    if (!open) setVersion('');
  }, [open]);

  return (
    <Modal
      title="重建索引（新版本）"
      open={open}
      onCancel={onClose}
      onOk={() => onConfirm(version)}
      confirmLoading={submitting}
      okText="开始重建"
      destroyOnClose
    >
      <Space direction="vertical" size={12} className={styles.fullWidth}>
        <Typography.Text type="secondary" className={styles.hintText}>
          新版本将全量构建索引，完成后原子切换为活跃版本，旧版本保留可回滚。
        </Typography.Text>
        <div>
          <Typography.Text className={styles.fieldLabel}>版本号（可选）</Typography.Text>
          <Input
            value={version}
            onChange={(event) => setVersion(event.target.value)}
            placeholder="留空则自动生成版本号"
            className={styles.fieldControl}
          />
        </div>
      </Space>
    </Modal>
  );
}
