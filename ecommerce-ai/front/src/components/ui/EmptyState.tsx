import type { ReactNode } from 'react';
import { Empty } from 'antd';
import { InboxOutlined } from '@ant-design/icons';
import styles from './ui.module.css';

interface EmptyStateProps {
  /** 自定义图标，默认用 antd Empty 插图 */
  icon?: ReactNode;
  /** 主文案 */
  title?: ReactNode;
  /** 补充说明，讲清下一步能做什么 */
  description?: ReactNode;
  /** 主操作 */
  action?: ReactNode;
}

/** 空态：区分"没有数据"与"筛选无结果"，并给出下一步动作 */
export default function EmptyState({ icon, title, description, action }: EmptyStateProps) {
  if (!icon && !title && !description && !action) {
    return <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} />;
  }

  return (
    <div className={styles.empty}>
      <div className={styles.emptyIcon}>{icon ?? <InboxOutlined />}</div>
      <div className={styles.emptyTitle}>{title ?? '暂无数据'}</div>
      {description ? <div className={styles.emptyDescription}>{description}</div> : null}
      {action ? <div className={styles.emptyAction}>{action}</div> : null}
    </div>
  );
}
