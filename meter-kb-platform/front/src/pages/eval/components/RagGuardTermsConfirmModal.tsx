import { Input, Modal, Select, Tag } from 'antd';
import type { TermItem } from '../../../api/guardViz';
import type { TermDecision } from './ragGuardShared';
import styles from './RagGuardSections.module.css';

const ACTION_OPTIONS: { value: TermDecision['action']; label: string }[] = [
  { value: 'confirm', label: '确认' },
  { value: 'correct', label: '纠正' },
  { value: 'delete', label: '删除' },
];

interface Props {
  open: boolean;
  /** 待确认术语（来自识别结果） */
  terms: TermItem[];
  /** 每条术语的决策：确认 / 纠正 / 删除 */
  decisions: Record<string, TermDecision>;
  confirming: boolean;
  onDecisionChange: (key: string, patch: Partial<TermDecision>) => void;
  onSubmit: () => void;
  onCancel: () => void;
}

/** 术语人工确认弹窗：低置信或候选术语逐条确认 / 纠正 / 删除 */
export default function RagGuardTermsConfirmModal({
  open,
  terms,
  decisions,
  confirming,
  onDecisionChange,
  onSubmit,
  onCancel,
}: Props) {
  return (
    <Modal
      title="术语人工确认"
      open={open}
      onCancel={onCancel}
      onOk={onSubmit}
      confirmLoading={confirming}
      okText="提交"
      width={720}
      destroyOnHidden
    >
      <div className={styles.confirmList}>
        {terms.map((t) => {
          const key = t.term || '';
          const dec: TermDecision = decisions[key] ?? { action: 'confirm', term: key };
          return (
            <div key={key} className={styles.confirmRow}>
              <div className={styles.confirmTerm}>
                {t.term} <Tag>{t.kind}</Tag>
              </div>
              <Select
                size="small"
                className={styles.confirmSelect}
                value={dec.action}
                onChange={(v: TermDecision['action']) => onDecisionChange(key, { action: v })}
                options={ACTION_OPTIONS}
              />
              <Input
                size="small"
                disabled={dec.action !== 'correct'}
                value={dec.term}
                onChange={(e) => onDecisionChange(key, { term: e.target.value })}
                placeholder="纠正后的术语"
              />
            </div>
          );
        })}
      </div>
    </Modal>
  );
}
