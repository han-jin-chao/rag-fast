import { useEffect, useState } from 'react';
import { Alert, Button, Modal, Space, Spin, Table, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { evalApi } from '../api';
import type { EvalResultItem, EvalRun } from '../api/types';

/** 大数字指标卡 */
function MetricCard(props: { label: string; value: string; sub?: string; tone?: string }) {
  return (
    <div
      style={{
        flex: '1 1 140px',
        minWidth: 140,
        padding: '12px 14px',
        border: '1px solid #f0f0f0',
        borderRadius: 8,
        background: '#fbfcfe',
      }}
    >
      <div style={{ fontSize: 12, color: '#8c8c8c' }}>{props.label}</div>
      <div
        style={{
          fontSize: 26,
          fontWeight: 600,
          lineHeight: 1.3,
          color: props.tone || '#1f1f1f',
        }}
      >
        {props.value}
      </div>
      {props.sub && <div style={{ fontSize: 12, color: '#bfbfbf' }}>{props.sub}</div>}
    </div>
  );
}

/** 通过率配色：≥80% 绿、≥60% 橙、其余红 */
function passTone(rate: number | null): string | undefined {
  if (rate == null) return undefined;
  if (rate >= 0.8) return '#389e0d';
  if (rate >= 0.6) return '#d48806';
  return '#cf1322';
}

interface Props {
  /** 批次 id；为 null 时弹窗关闭 */
  runId: number | null;
  title?: string;
  onClose: () => void;
  /** 完成后跳转（如去评测中心看完整报告） */
  onViewReport?: () => void;
  viewReportLabel?: string;
}

/**
 * 评测结果弹窗：轮询批次状态，运行中展示进度，完成后用大数字指标卡 + 未通过清单直观呈现。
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
    load();
    timer = setInterval(load, 2000);
    return () => {
      cancelled = true;
      if (timer) clearInterval(timer);
    };
  }, [runId]);

  const running = detail?.status === 'RUNNING';
  const failed = (detail?.results || []).filter((r) => !r.passed);
  const pct = (v: number | null) => (v == null ? '-' : `${Math.round(v * 100)}%`);
  const num = (v: number | null) => (v == null ? '-' : Number(v).toFixed(3));

  const failedColumns: ColumnsType<EvalResultItem> = [
    { title: '问题', dataIndex: 'question', ellipsis: true },
    { title: '分组', dataIndex: 'groupName', width: 100 },
    {
      title: '召回@K',
      dataIndex: 'recallAtK',
      width: 90,
      render: (v: number | null) => (v == null ? '-' : Number(v).toFixed(3)),
    },
    {
      title: '幻觉率',
      dataIndex: 'hallucinationRate',
      width: 90,
      render: (v: number | null) => (v == null ? '-' : Number(v).toFixed(3)),
    },
    { title: '失败原因', dataIndex: 'failReason', ellipsis: true },
  ];

  return (
    <Modal
      open={runId != null}
      title={title || '评测结果'}
      width={880}
      onCancel={onClose}
      footer={
        <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
          <Space>
            {detail?.status === 'DONE' && onViewReport && (
              <Button type="primary" onClick={onViewReport}>
                {viewReportLabel}
              </Button>
            )}
            <Button onClick={onClose}>
              {running ? '关闭（后台继续评测）' : '关闭'}
            </Button>
          </Space>
        </div>
      }
    >
      {loading && !detail ? (
        <div style={{ textAlign: 'center', padding: 48 }}>
          <Spin />
        </div>
      ) : !detail ? null : running ? (
        <div style={{ textAlign: 'center', padding: 48 }}>
          <Spin size="large" />
          <div style={{ marginTop: 12 }}>
            <Typography.Text type="secondary">
              正在评测 {detail.caseCount} 条用例，通常需要几十秒到几分钟，完成后自动展示结果…
            </Typography.Text>
          </div>
        </div>
      ) : detail.status === 'FAILED' ? (
        <Alert
          type="error"
          showIcon
          message="评测失败"
          description={detail.errorMsg || '请稍后重试'}
        />
      ) : (
        <Space direction="vertical" size={16} style={{ width: '100%' }}>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12 }}>
            <MetricCard
              label="通过率"
              value={pct(detail.passRate)}
              sub={`${detail.passCount ?? 0} / ${detail.caseCount} 条通过`}
              tone={passTone(detail.passRate)}
            />
            <MetricCard label="平均召回" value={num(detail.avgRecall)} sub={`Recall@${detail.k}`} />
            <MetricCard label="平均精确率" value={num(detail.avgPrecision)} sub="Precision@K" />
            <MetricCard
              label="平均引用准确率"
              value={num(detail.avgCitation)}
              sub="引用与正文一致"
            />
            <MetricCard
              label="平均幻觉率"
              value={num(detail.avgHallucination)}
              sub="越低越好"
              tone={detail.avgHallucination != null && detail.avgHallucination > 0.3 ? '#cf1322' : undefined}
            />
          </div>

          {failed.length > 0 ? (
            <div>
              <Typography.Text strong>未通过问题（{failed.length}）</Typography.Text>
              <Table
                rowKey={(r) => String(r.id ?? Math.random())}
                size="small"
                style={{ marginTop: 8 }}
                columns={failedColumns}
                dataSource={failed}
                pagination={{ pageSize: 5, showTotal: (t) => `共 ${t} 条` }}
                locale={{ emptyText: '没有未通过用例' }}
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
