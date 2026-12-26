import type { ReactNode } from 'react';
import styles from './ui.module.css';

interface SectionCardProps {
  /** 区块标题 */
  title?: ReactNode;
  /** 标题下方小字说明 */
  description?: ReactNode;
  /** 右上角操作区 */
  extra?: ReactNode;
  children: ReactNode;
  /** 内容是否贴边（表格场景用 true，避免双重内边距） */
  flush?: boolean;
  /** 追加类名 */
  className?: string;
  /** 内联样式（仅布局微调场景） */
  style?: React.CSSProperties;
}

/** 区块卡片：统一圆角、描边、阴影与标题层级 */
export default function SectionCard({
  title,
  description,
  extra,
  children,
  flush = false,
  className,
  style,
}: SectionCardProps) {
  const hasHeader = Boolean(title || extra || description);

  return (
    <section className={[styles.card, className].filter(Boolean).join(' ')} style={style}>
      {hasHeader ? (
        <header className={styles.cardHeader}>
          <div className={styles.cardTitleWrap}>
            {title ? <div className={styles.cardTitle}>{title}</div> : null}
            {description ? <div className={styles.cardDescription}>{description}</div> : null}
          </div>
          {extra ? <div className={styles.cardExtra}>{extra}</div> : null}
        </header>
      ) : null}
      <div className={flush ? styles.cardBodyFlush : styles.cardBody}>{children}</div>
    </section>
  );
}
