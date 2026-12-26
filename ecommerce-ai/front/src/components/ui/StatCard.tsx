import type { ReactNode } from 'react';
import { Skeleton } from 'antd';
import styles from './ui.module.css';

interface StatCardProps {
  /** 指标名称 */
  label: ReactNode;
  /** 指标值 */
  value: ReactNode;
  /** 单位，跟随数值显示 */
  unit?: string;
  /** 右上角图标 */
  icon?: ReactNode;
  /** 底部补充说明 */
  footer?: ReactNode;
  /** 加载中显示骨架 */
  loading?: boolean;
  /** 点击回调，传入后卡片可点击 */
  onClick?: () => void;
}

/** 指标卡：KPI 区标准单元，值与标签层级固定 */
export default function StatCard({
  label,
  value,
  unit,
  icon,
  footer,
  loading = false,
  onClick,
}: StatCardProps) {
  if (loading) {
    return (
      <div className={styles.statCard}>
        <Skeleton active paragraph={{ rows: 2 }} />
      </div>
    );
  }

  return (
    <div
      className={styles.statCard}
      onClick={onClick}
      role={onClick ? 'button' : undefined}
      tabIndex={onClick ? 0 : undefined}
      onKeyDown={
        onClick
          ? (event) => {
              if (event.key === 'Enter' || event.key === ' ') {
                event.preventDefault();
                onClick();
              }
            }
          : undefined
      }
    >
      {icon ? <div className={styles.statIcon}>{icon}</div> : null}
      <div className={styles.statLabel}>{label}</div>
      <div className={styles.statValue}>
        {value}
        {unit ? <span className={styles.statUnit}>{unit}</span> : null}
      </div>
      {footer ? <div className={styles.statFooter}>{footer}</div> : null}
    </div>
  );
}
