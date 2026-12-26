import type { ReactNode } from 'react';
import { Button, Popconfirm, Progress, Space } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { PlusOutlined, ReloadOutlined } from '@ant-design/icons';
import type { EvalRun } from '../../../api/types';
import { DataTable, EmptyState, SectionCard, StatusTag } from '../../../components/ui';
import type { StatusTone } from '../../../components/ui';
import { formatDateTime } from '../../../lib/format';
import MobilePager from './MobilePager';
import type { EvalCenterModel } from './useEvalCenter';
import { PAGE_SIZE } from './useEvalCenter';
import styles from './RunsSection.module.css';

interface RunsSectionProps {
  model: EvalCenterModel;
}

/** 执行批次状态 → 语义色 */
function runTone(status: EvalRun['status']): StatusTone {
  if (status === 'SUCCESS') return 'success';
  if (status === 'FAILED') return 'error';
  return 'info';
}

/** 执行批次：刷新、发起评测、删除 */
export default function RunsSection({ model }: RunsSectionProps) {
  const renderActions = (record: EvalRun): ReactNode => (
    <Popconfirm title="删除该批次？" onConfirm={() => void model.removeRun(record)}>
      <Button type="link" size="small" danger>
        删除
      </Button>
    </Popconfirm>
  );

  const columns: ColumnsType<EvalRun> = [
    { title: '批次', dataIndex: 'name', key: 'name', ellipsis: true },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 110,
      render: (status: EvalRun['status']) => <StatusTag tone={runTone(status)}>{status}</StatusTag>,
    },
    { title: '用例数', dataIndex: 'caseCount', key: 'caseCount', width: 90 },
    { title: '通过', dataIndex: 'passCount', key: 'passCount', width: 80 },
    {
      title: '通过率',
      dataIndex: 'passRate',
      key: 'passRate',
      width: 140,
      render: (value: number | null) =>
        value == null ? '-' : <Progress percent={Math.round(value)} size="small" />,
    },
    { title: '平均召回', dataIndex: 'avgRecall', key: 'avgRecall', width: 100 },
    {
      title: '创建时间',
      dataIndex: 'createTime',
      key: 'createTime',
      width: 170,
      render: (time?: string) => formatDateTime(time),
    },
    { title: '操作', key: 'action', width: 90, render: (_, record) => renderActions(record) },
  ];

  const renderMobileCard = (record: EvalRun): ReactNode => (
    <>
      <div className={styles.cardHead}>
        <div className={styles.cardTitle}>{record.name}</div>
        <StatusTag tone={runTone(record.status)}>{record.status}</StatusTag>
      </div>
      <div className={styles.cardFields}>
        <div>
          <div className={styles.fieldLabel}>用例数</div>
          <div className={styles.fieldValue}>{record.caseCount ?? '-'}</div>
        </div>
        <div>
          <div className={styles.fieldLabel}>通过</div>
          <div className={styles.fieldValue}>{record.passCount ?? '-'}</div>
        </div>
        <div>
          <div className={styles.fieldLabel}>通过率</div>
          <div className={styles.fieldValue}>
            {record.passRate == null ? '-' : `${Math.round(record.passRate)}%`}
          </div>
        </div>
        <div>
          <div className={styles.fieldLabel}>平均召回</div>
          <div className={styles.fieldValue}>{record.avgRecall ?? '-'}</div>
        </div>
      </div>
      <div className={styles.cardMeta}>{formatDateTime(record.createTime)}</div>
    </>
  );

  return (
    <SectionCard
      title="执行批次"
      description="发起一次评测并查看各批次结果"
      extra={
        <Space>
          <Button icon={<ReloadOutlined />} onClick={() => void model.loadRuns(1)}>
            刷新
          </Button>
          <Button type="primary" icon={<PlusOutlined />} onClick={model.openCreateRun}>
            发起评测
          </Button>
        </Space>
      }
    >
      <DataTable<EvalRun>
        rowKey="id"
        columns={columns}
        dataSource={model.runs}
        loading={model.runLoading}
        pagination={{
          current: model.runPage,
          pageSize: PAGE_SIZE,
          total: model.runTotal,
          showTotal: (total) => `共 ${total} 个批次`,
          onChange: (next) => void model.loadRuns(next),
        }}
        emptyText={<EmptyState title="暂无执行批次" description="点击右上角「发起评测」创建批次" />}
        mobileTitle={(record) => record.name}
        renderMobileCard={renderMobileCard}
        mobileActions={renderActions}
      />
      <MobilePager
        current={model.runPage}
        pageSize={PAGE_SIZE}
        total={model.runTotal}
        onChange={(next) => void model.loadRuns(next)}
      />
    </SectionCard>
  );
}
