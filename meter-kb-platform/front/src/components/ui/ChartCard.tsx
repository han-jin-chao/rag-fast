import type { ReactNode } from 'react';
import { Skeleton } from 'antd';
import styles from './ui.module.css';

interface ChartCardProps {
  /** 图表标题 */
  title: ReactNode;
  /** 右上角工具栏：时间范围、维度切换等 */
  toolbar?: ReactNode;
  /** 图表主体 */
  children: ReactNode;
  /** 加载中显示骨架，避免图表高度塌陷 */
  loading?: boolean;
  /** 主体最小高度 */
  minHeight?: number;
}

/**
 * 图表卡片：标题 + 工具栏 + 图形三段式。
 * 依据 AntV 图表卡片规范，标题与工具栏为必选，时间范围/粒度/维度为可选增强。
 */
export default function ChartCard({
  title,
  toolbar,
  children,
  loading = false,
  minHeight = 240,
}: ChartCardProps) {
  return (
    <section className={styles.card}>
      <div className={styles.cardHeader}>
        <div className={styles.cardTitleWrap}>
          <div className={styles.chartTitle}>{title}</div>
        </div>
        {toolbar ? <div className={styles.chartToolbar}>{toolbar}</div> : null}
      </div>
      <div className={styles.cardBody}>
        <div className={styles.chartBody} style={{ minHeight }}>
          {loading ? <Skeleton active paragraph={{ rows: 6 }} /> : children}
        </div>
      </div>
    </section>
  );
}
