import type { ReactNode } from 'react';
import { Button, Popconfirm, Tag } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import type { EvalTrace } from '../../../api/types';
import { DataTable, EmptyState, SectionCard, StatusTag } from '../../../components/ui';
import { formatDateTime } from '../../../lib/format';
import MobilePager from './MobilePager';
import type { EvalCenterModel } from './useEvalCenter';
import { PAGE_SIZE } from './useEvalCenter';
import styles from './TracesSection.module.css';

interface TracesSectionProps {
  model: EvalCenterModel;
}

/** 轨迹复盘：评分与沉淀为用例 */
export default function TracesSection({ model }: TracesSectionProps) {
  const renderActions = (record: EvalTrace): ReactNode => (
    <div className={styles.rowActions}>
      <Button type="link" size="small" onClick={() => model.openScore(record)}>
        评分
      </Button>
      <Popconfirm title="沉淀为评测用例？" onConfirm={() => void model.promote(record)}>
        <Button type="link" size="small">
          沉淀
        </Button>
      </Popconfirm>
    </div>
  );

  const columns: ColumnsType<EvalTrace> = [
    { title: 'ID', dataIndex: 'id', key: 'id', width: 80 },
    { title: 'Run', dataIndex: 'runId', key: 'runId', width: 90 },
    { title: '问题', dataIndex: 'question', key: 'question', ellipsis: true },
    {
      title: '评分',
      dataIndex: 'score',
      key: 'score',
      width: 90,
      render: (score: number | null) =>
        score == null ? <Tag>未评</Tag> : <StatusTag tone="success">{score}</StatusTag>,
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (status?: string) => <Tag>{status || '-'}</Tag>,
    },
    {
      title: '时间',
      dataIndex: 'createTime',
      key: 'createTime',
      width: 170,
      render: (time?: string) => formatDateTime(time),
    },
    { title: '操作', key: 'action', width: 150, render: (_, record) => renderActions(record) },
  ];

  const renderMobileCard = (record: EvalTrace): ReactNode => (
    <>
      <div className={styles.cardHead}>
        <div className={styles.cardTitle}>#{record.id} · Run {record.runId ?? '-'}</div>
        {record.score == null ? (
          <StatusTag tone="neutral">未评</StatusTag>
        ) : (
          <StatusTag tone="success">{record.score} 分</StatusTag>
        )}
      </div>
      <div className={styles.cardText}>{record.question || '-'}</div>
      <div className={styles.cardMeta}>
        {record.status || '-'} · {formatDateTime(record.createTime)}
      </div>
    </>
  );

  return (
    <SectionCard title="评测轨迹" description="查看评测明细，评分或沉淀为用例">
      <DataTable<EvalTrace>
        rowKey="id"
        columns={columns}
        dataSource={model.traces}
        loading={model.traceLoading}
        pagination={{
          current: model.tracePage,
          pageSize: PAGE_SIZE,
          total: model.traceTotal,
          showTotal: (total) => `共 ${total} 条轨迹`,
          onChange: (next) => void model.loadTraces(next),
        }}
        emptyText={<EmptyState title="暂无评测轨迹" description="执行评测后这里会展示每次调用的轨迹" />}
        mobileTitle={(record) => `#${record.id} · Run ${record.runId ?? '-'}`}
        renderMobileCard={renderMobileCard}
        mobileActions={renderActions}
      />
      <MobilePager
        current={model.tracePage}
        pageSize={PAGE_SIZE}
        total={model.traceTotal}
        onChange={(next) => void model.loadTraces(next)}
      />
    </SectionCard>
  );
}
