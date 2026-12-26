import type { ReactNode } from 'react';
import { StatusTag } from '../../../components/ui';
import styles from './RagGuardSections.module.css';

/** 提取接口错误信息 */
export function errMsg(e: unknown): string {
  const err = e as {
    response?: { data?: { detail?: string; message?: string } };
    message?: string;
  };
  return err?.response?.data?.detail || err?.response?.data?.message || err?.message || '请求失败';
}

/** 术语来源标签 */
export function sourceTag(source?: string): ReactNode {
  if (source === 'rule') return <StatusTag tone="info">rule</StatusTag>;
  if (source === 'human') return <StatusTag tone="success">human</StatusTag>;
  return <StatusTag tone="warning">{source || '—'}</StatusTag>;
}

/** 结论 verdict 标签 */
export function verdictTag(verdict?: string): ReactNode {
  if (verdict === 'pass') return <StatusTag tone="success">pass</StatusTag>;
  if (verdict === 'warn') return <StatusTag tone="warning">warn</StatusTag>;
  if (verdict === 'reject') return <StatusTag tone="error">reject</StatusTag>;
  return verdict ? <StatusTag tone="neutral">{verdict}</StatusTag> : <span className={styles.dash}>—</span>;
}

/** 单条术语的确认动作 */
export interface TermDecision {
  action: 'confirm' | 'correct' | 'delete';
  term: string;
}

/** 页签键：桌面 Tabs 与移动分段控件共用 */
export type RagGuardTabKey = 'intent' | 'terms' | 'verify' | 'corpus' | 'compress' | 'rewrite' | 'taxonomy';

/** 页签清单（单一事实源） */
export const RAG_GUARD_TABS: { key: RagGuardTabKey; label: string }[] = [
  { key: 'intent', label: '意图识别' },
  { key: 'terms', label: '术语识别' },
  { key: 'verify', label: '防幻觉校验' },
  { key: 'corpus', label: '语料审核' },
  { key: 'compress', label: '上下文压缩' },
  { key: 'rewrite', label: '查询改写' },
  { key: 'taxonomy', label: '意图体系' },
];
