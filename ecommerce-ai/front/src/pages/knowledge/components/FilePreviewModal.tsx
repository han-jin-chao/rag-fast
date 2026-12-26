import { useEffect, useRef, useState } from 'react';
import { Drawer, Modal, Skeleton } from 'antd';
import type { FileItem } from '../../../api/types';
import styles from './FilePreviewModal.module.css';

interface FilePreviewModalProps {
  /** 待预览的文件；为 null 表示关闭 */
  file: FileItem | null;
  /** 内容加载器：由调用方决定走 fileApi 还是 searchApi */
  loader: (row: FileItem) => Promise<string>;
  /** 桌面端用弹窗，移动端用底部抽屉 */
  variant?: 'modal' | 'drawer';
  onClose: () => void;
}

/**
 * 文件内容预览：加载态、失败态与「无内容」兜底统一在这里处理。
 * loader 放 ref 中调用，避免调用方内联函数导致重复请求。
 */
export default function FilePreviewModal({
  file,
  loader,
  variant = 'modal',
  onClose,
}: FilePreviewModalProps) {
  const loaderRef = useRef(loader);
  loaderRef.current = loader;

  const [content, setContent] = useState('');
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!file) return undefined;
    let cancelled = false;
    setContent('');
    setLoading(true);
    loaderRef
      .current(file)
      .then((text) => {
        if (cancelled) return;
        setContent(text);
        setLoading(false);
      })
      .catch(() => {
        if (cancelled) return;
        setContent('内容加载失败');
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [file]);

  const title = `预览：${file?.fileName ?? ''}`;
  const body = loading ? (
    <Skeleton active paragraph={{ rows: 6 }} />
  ) : (
    <pre className={styles.content}>{content}</pre>
  );

  if (variant === 'drawer') {
    return (
      <Drawer open={Boolean(file)} onClose={onClose} placement="bottom" height="75%" title={title}>
        {body}
      </Drawer>
    );
  }

  return (
    <Modal open={Boolean(file)} onCancel={onClose} title={title} footer={null} width={720}>
      {body}
    </Modal>
  );
}
