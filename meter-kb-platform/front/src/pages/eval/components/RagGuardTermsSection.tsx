import { useState } from 'react';
import { Alert, Button, Input, Space, Tag, message } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { confirmTerms, extractTerms } from '../../../api/guardViz';
import type { TermItem, TermsResult } from '../../../api/guardViz';
import { DataTable, EmptyState, SectionCard, StatusTag } from '../../../components/ui';
import { formatDecimal } from '../../../lib/format';
import RagGuardTermsConfirmModal from './RagGuardTermsConfirmModal';
import { errMsg, sourceTag } from './ragGuardShared';
import type { TermDecision } from './ragGuardShared';
import styles from './RagGuardSections.module.css';

const { TextArea } = Input;

/** 术语列定义：识别结果与确认结果共用 */
const termColumns: ColumnsType<TermItem> = [
  { title: '术语', dataIndex: 'term', width: 180, render: (v: string) => v || '—' },
  { title: '类型', dataIndex: 'kind', width: 120, render: (v: string) => (v ? <Tag>{v}</Tag> : '—') },
  { title: '原文片段', dataIndex: 'matched', width: 140, render: (v: string) => v || '—' },
  {
    title: '置信度',
    dataIndex: 'confidence',
    width: 100,
    render: (v: number | undefined) => (v == null ? '—' : formatDecimal(v, 2)),
  },
  { title: '来源', dataIndex: 'source', width: 120, render: (v: string) => sourceTag(v) },
  {
    title: '状态',
    dataIndex: 'status',
    width: 110,
    render: (v: string) => (v ? <StatusTag tone="neutral">{v}</StatusTag> : '—'),
  },
];

/** 术语识别：文本 → 术语清单 → 人工确认（确认 / 纠正 / 删除）→ 确认结果 */
export default function RagGuardTermsSection() {
  const [text, setText] = useState('');
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<TermsResult | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [decisions, setDecisions] = useState<Record<string, TermDecision>>({});
  const [confirming, setConfirming] = useState(false);
  const [confirmedTerms, setConfirmedTerms] = useState<TermItem[] | null>(null);

  const handleExtract = async () => {
    if (!text.trim()) {
      message.warning('请输入待识别文本');
      return;
    }
    setLoading(true);
    try {
      const data = await extractTerms(text.trim());
      setResult(data);
      setConfirmedTerms(null);
      // 初始化确认动作：默认全部「确认」
      const init: Record<string, TermDecision> = {};
      (data.terms ?? []).forEach((t) => {
        const key = t.term || '';
        init[key] = { action: 'confirm', term: t.term || '' };
      });
      setDecisions(init);
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setLoading(false);
    }
  };

  const handleDecisionChange = (key: string, patch: Partial<TermDecision>) => {
    setDecisions((prev) => ({
      ...prev,
      [key]: { ...(prev[key] ?? { action: 'confirm', term: key }), ...patch },
    }));
  };

  const handleConfirmSubmit = async () => {
    const terms = result?.terms ?? [];
    setConfirming(true);
    try {
      const data = await confirmTerms({ terms, decisions });
      setConfirmedTerms(data.terms ?? []);
      setModalOpen(false);
      message.success('术语确认结果已提交');
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setConfirming(false);
    }
  };

  return (
    <div className={styles.stack}>
      <SectionCard title="术语识别" description="从文本中抽取领域术语，低置信或候选术语需人工确认">
        <div className={styles.form}>
          <TextArea
            rows={3}
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="输入待识别文本，例如：DL/T 645 规约下 Err-02 表示…"
          />
          <Space className={styles.formActions} wrap>
            <Button type="primary" loading={loading} onClick={() => void handleExtract()}>
              识别术语
            </Button>
            {result?.needs_review ? <Button onClick={() => setModalOpen(true)}>确认</Button> : null}
          </Space>
        </div>
      </SectionCard>

      {result ? (
        <>
          <Alert
            type={result.needs_review ? 'warning' : 'success'}
            showIcon
            message={
              result.needs_review
                ? '存在低置信或候选术语，需要人工确认'
                : '术语均为规则高置信命中，无需人工确认'
            }
          />
          <SectionCard title={`识别到 ${result.terms?.length ?? 0} 个术语`}>
            <DataTable<TermItem>
              rowKey={(r) => `${r.term ?? ''}-${r.kind ?? ''}`}
              size="small"
              columns={termColumns}
              dataSource={result.terms ?? []}
              pagination={false}
              emptyText="未识别到术语"
            />
          </SectionCard>
        </>
      ) : (
        <SectionCard>
          <EmptyState title="输入文本后点击「识别术语」" />
        </SectionCard>
      )}

      {confirmedTerms ? (
        <SectionCard title="确认结果">
          <DataTable<TermItem>
            rowKey={(r) => `${r.term ?? ''}-${r.status ?? ''}`}
            size="small"
            columns={termColumns}
            dataSource={confirmedTerms}
            pagination={false}
          />
        </SectionCard>
      ) : null}

      <RagGuardTermsConfirmModal
        open={modalOpen}
        terms={result?.terms ?? []}
        decisions={decisions}
        confirming={confirming}
        onDecisionChange={handleDecisionChange}
        onSubmit={() => void handleConfirmSubmit()}
        onCancel={() => setModalOpen(false)}
      />
    </div>
  );
}
