import { useEffect, useState } from 'react';
import { Alert, Button, Modal, Space, Spin } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { evalApi } from '../../../api';
import type { EvalResultItem, EvalRun } from '../../../api/types';
import { DataTable, EmptyState, StatCard, StatusTag } from '../../../components/ui';
import { formatDecimal, formatPercent } from '../../../lib/format';
import { statusMeta } from '../evalShared';
import styles from './EvalRunReportModal.module.css';

interface Props {
  /** 批次 id；为 null 时弹窗关闭 */
  runId: number | null;
  title?: string;
  onClose: () => void;
  /** 完成后跳转（如去评测中心看完整报告） */
  onViewReport?: () => void;
  viewReportLabel?: string;
}

/** 未通过用例列定义 */
const failedColumns: ColumnsType<EvalResultItem> = [
  { title: '问题', dataIndex: 'question', ellipsis: true },
  { title: '分组', dataIndex: 'groupName', width: 100 },
  {
    title: '召回@K',
    dataIndex: 'recallAtK',
    width: 90,
    render: (v: number | null) => formatDecimal(v, 3),
  },
  {
    title: '幻觉率',
    dataIndex: 'hallucinationRate',
    width: 90,
    render: (v: number | null) => formatDecimal(v, 3),
  },
  { title: '失败原因', dataIndex: 'failReason', ellipsis: true },
];

/**
 * 评测结果弹窗：轮询批次状态，运行中展示进度，完成后用指标卡 + 未通过清单直观呈现。
 * 供「一键评测」与「对话内评测」共用。
 */
export default function EvalRunReportModal({
  runId,
  title,
  onClose,
  onViewReport,
  viewReportLabel = '去评测中心看报告',
}: Props) {
  const [detail, setDetail] = useState<EvalRun | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (runId == null) {
      setDetail(null);
      return;
    }
    let cancelled = false;
    let timer: ReturnType<typeof setInterval> | null = null;
    let first = true;
    const load = async () => {
      if (first) setLoading(true);
      try {
        const d = await evalApi.runDetail(runId);
        if (cancelled) return;
        setDetail(d);
        if (d.status !== 'RUNNING' && timer) {
          clearInterval(timer);
          timer = null;
        }
      } catch {
        if (timer) {
          clearInterval(timer);
          timer = null;
        }
      } finally {
        if (first) {
          first = false;
          setLoading(false);
        }
      }
    };
    void load();
    timer = setInterval(() => {
      void load();
    }, 2000);
    return () => {
      cancelled = true;
      if (timer) clearInterval(timer);
    };
  }, [runId]);

  const running = detail?.status === 'RUNNING';
  const failed = (detail?.results || []).filter((r) => !r.passed);
  const meta = detail ? statusMeta(detail.status) : null;

  return (
    <Modal
      open={runId != null}
      title={title || '评测结果'}
      width={880}
      onCancel={onClose}
      footer={
        <div className={styles.footer}>
          <Space>
            {detail?.status === 'DONE' && onViewReport && (
              <Button type="primary" onClick={onViewReport}>
                {viewReportLabel}
              </Button>
            )}
            <Button onClick={onClose}>{running ? '关闭（后台继续评测）' : '关闭'}</Button>
          </Space>
        </div>
      }
    >
      {loading && !detail ? (
        <div className={styles.center}>
          <Spin />
        </div>
      ) : !detail ? null : running ? (
        <div className={styles.center}>
          <Spin size="large" />
          <div className={styles.runningHint}>
            正在评测 {detail.caseCount} 条用例，通常需要几十秒到几分钟，完成后自动展示结果…
          </div>
        </div>
      ) : detail.status === 'FAILED' ? (
        <Alert type="error" showIcon message="评测失败" description={detail.errorMsg || '请稍后重试'} />
      ) : (
        <Space direction="vertical" size={16} className={styles.fullWidth}>
          <div className={styles.metaRow}>
            {meta ? <StatusTag tone={meta.tone}>{meta.label}</StatusTag> : null}
            <span className={styles.metaText}>
              方案 {detail.planName || '临时执行'} · {detail.mode} · Top-K {detail.k}
            </span>
          </div>

          <div className={styles.metricGrid}>
            <StatCard
              label="通过率"
              value={formatPercent(detail.passRate, 0)}
              footer={`${detail.passCount ?? 0} / ${detail.caseCount} 条通过`}
            />
            <StatCard
              label="平均召回"
              value={formatDecimal(detail.avgRecall, 3)}
              footer={`Recall@${detail.k}`}
            />
            <StatCard label="平均精确率" value={formatDecimal(detail.avgPrecision, 3)} footer="Precision@K" />
            <StatCard
              label="平均引用准确率"
              value={formatDecimal(detail.avgCitation, 3)}
              footer="引用与正文一致"
            />
            <StatCard
              label="平均幻觉率"
              value={formatDecimal(detail.avgHallucination, 3)}
              footer="越低越好"
            />
          </div>

          {failed.length > 0 ? (
            <div>
              <div className={styles.sectionTitle}>未通过问题（{failed.length}）</div>
              <DataTable<EvalResultItem>
                rowKey="id"
                size="small"
                columns={failedColumns}
                dataSource={failed}
                pagination={{ pageSize: 5, showTotal: (t) => `共 ${t} 条` }}
                emptyText={<EmptyState title="没有未通过用例" />}
              />
            </div>
          ) : (
            <Alert type="success" showIcon message="全部用例通过" />
          )}
        </Space>
      )}
    </Modal>
  );
}
