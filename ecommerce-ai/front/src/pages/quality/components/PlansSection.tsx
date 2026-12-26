import type { ReactNode } from 'react';
import { Button, Popconfirm, Tag } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { PlusOutlined } from '@ant-design/icons';
import type { EvalPlan } from '../../../api/types';
import { DataTable, EmptyState, SectionCard, StatusTag } from '../../../components/ui';
import { formatDateTime } from '../../../lib/format';
import type { EvalCenterModel } from './useEvalCenter';
import styles from './PlansSection.module.css';

interface PlansSectionProps {
  model: EvalCenterModel;
}

/** 评测方案：方案的新建 / 编辑 / 删除 */
export default function PlansSection({ model }: PlansSectionProps) {
  const renderActions = (record: EvalPlan): ReactNode => (
    <div className={styles.rowActions}>
      <Button type="link" size="small" onClick={() => model.openEditPlan(record)}>
        编辑
      </Button>
      <Popconfirm title="删除该方案？" onConfirm={() => void model.removePlan(record)}>
        <Button type="link" size="small" danger>
          删除
        </Button>
      </Popconfirm>
    </div>
  );

  const columns: ColumnsType<EvalPlan> = [
    { title: '方案名', dataIndex: 'name', key: 'name', ellipsis: true },
    { title: '分组', dataIndex: 'groupName', key: 'groupName', width: 160 },
    { title: '用例数', dataIndex: 'caseCount', key: 'caseCount', width: 100 },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 110,
      render: (status?: string) => <Tag>{status || '-'}</Tag>,
    },
    {
      title: '创建时间',
      dataIndex: 'createTime',
      key: 'createTime',
      width: 170,
      render: (time?: string) => formatDateTime(time),
    },
    { title: '操作', key: 'action', width: 140, render: (_, record) => renderActions(record) },
  ];

  const renderMobileCard = (record: EvalPlan): ReactNode => (
    <>
      <div className={styles.cardHead}>
        <div className={styles.cardTitle}>{record.name}</div>
        <StatusTag tone="info">{record.status || '未执行'}</StatusTag>
      </div>
      <div className={styles.cardMeta}>
        分组：{record.groupName || '全部'} · 用例数：{record.caseCount ?? '-'}
      </div>
      <div className={styles.cardMeta}>{formatDateTime(record.createTime)}</div>
    </>
  );

  return (
    <SectionCard
      title="评测方案"
      description="组合用例分组形成可复用的评测方案"
      extra={
        <Button type="primary" icon={<PlusOutlined />} onClick={model.openCreatePlan}>
          新建方案
        </Button>
      }
    >
      <DataTable<EvalPlan>
        rowKey="id"
        columns={columns}
        dataSource={model.plans}
        pagination={false}
        emptyText={<EmptyState title="暂无方案" description="点击右上角「新建方案」创建评测方案" />}
        mobileTitle={(record) => record.name}
        renderMobileCard={renderMobileCard}
        mobileActions={renderActions}
      />
    </SectionCard>
  );
}
