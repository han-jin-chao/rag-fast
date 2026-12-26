import type { ReactNode } from 'react';
import styles from './ui.module.css';

export type StatusTone = 'success' | 'warning' | 'error' | 'info' | 'neutral';

const toneClass: Record<StatusTone, string> = {
  success: styles.statusSuccess,
  warning: styles.statusWarning,
  error: styles.statusError,
  info: styles.statusInfo,
  neutral: styles.statusNeutral,
};

interface StatusTagProps {
  /** 语义色 */
  tone?: StatusTone;
  /** 文案 */
  children: ReactNode;
  /** 是否显示状态点 */
  dot?: boolean;
}

/** 状态标签：全站状态色唯一入口，禁止页面自己配颜色 */
export default function StatusTag({ tone = 'neutral', children, dot = true }: StatusTagProps) {
  return (
    <span className={`${styles.statusTag} ${toneClass[tone]}`}>
      {dot ? <span className={styles.statusDot} /> : null}
      {children}
    </span>
  );
}
