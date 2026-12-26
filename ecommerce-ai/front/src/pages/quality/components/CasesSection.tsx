import type { ReactNode } from 'react';
import { Button, Popconfirm, Select, Switch } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { PlusOutlined } from '@ant-design/icons';
import type { EvalCase } from '../../../api/types';
import { DataTable, EmptyState, SectionCard, StatusTag } from '../../../components/ui';
import { formatDateTime } from '../../../lib/format';
import MobilePager from './MobilePager';
import type { EvalCenterModel } from './useEvalCenter';
import { PAGE_SIZE } from './useEvalCenter';
import styles from './CasesSection.module.css';

interface CasesSectionProps {
  model: EvalCenterModel;
}

/** 用例集：分组筛选 + 新建 / 编辑 / 启停 / 删除 */
export default function CasesSection({ model }: CasesSectionProps) {
  const renderActions = (record: EvalCase): ReactNode => (
    <div className={styles.rowActions}>
      <Button type="link" size="small" onClick={() => model.openEditCase(record)}>
        编辑
      </Button>
      <Popconfirm title="删除该用例？" onConfirm={() => void model.removeCase(record)}>
        <Button type="link" size="small" danger>
          删除
        </Button>
      </Popconfirm>
    </div>
  );

  const columns: ColumnsType<EvalCase> = [
    { title: '分组', dataIndex: 'groupName', key: 'groupName', width: 140 },
    { title: '问题', dataIndex: 'question', key: 'question', ellipsis: true },
    { title: '期望答案', dataIndex: 'expectedAnswer', key: 'expectedAnswer', ellipsis: true },
    {
      title: '启用',
      dataIndex: 'enabled',
      key: 'enabled',
      width: 90,
      render: (value: number, record) => (
        <Switch
          size="small"
          checked={!!value}
          onChange={(checked) => void model.toggleCase(record, checked)}
        />
      ),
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

  const renderMobileCard = (record: EvalCase): ReactNode => (
    <>
      <div className={styles.cardHead}>
        <div className={styles.cardTitle}>{record.groupName || '未分组'}</div>
        {record.enabled ? (
          <StatusTag tone="success">启用</StatusTag>
        ) : (
          <StatusTag tone="neutral">停用</StatusTag>
        )}
      </div>
      <div className={styles.cardText}>{record.question}</div>
      {record.expectedAnswer ? (
        <div className={styles.cardMeta}>期望：{record.expectedAnswer}</div>
      ) : null}
      <div className={styles.cardMeta}>{formatDateTime(record.createTime)}</div>
    </>
  );

  return (
    <SectionCard
      title="用例集"
      description="维护评测用例，可按分组筛选"
      extra={
        <Button type="primary" icon={<PlusOutlined />} onClick={model.openCreateCase}>
          新建用例
        </Button>
      }
    >
      <div className={styles.filter}>
        <span className={styles.filterLabel}>分组</span>
        <Select
          className={styles.filterSelect}
          value={model.groupName}
          onChange={(value) => model.setGroupName(value)}
          options={[
            { label: '全部分组', value: '' },
            ...model.groups.map((group) => ({ label: group, value: group })),
          ]}
        />
      </div>
      <DataTable<EvalCase>
        rowKey="id"
        columns={columns}
        dataSource={model.cases}
        loading={model.caseLoading}
        pagination={{
          current: model.casePage,
          pageSize: PAGE_SIZE,
          total: model.caseTotal,
          showTotal: (total) => `共 ${total} 条用例`,
          onChange: (next) => void model.loadCases(next),
        }}
        emptyText={<EmptyState title="暂无用例" description="点击右上角「新建用例」录入第一条用例" />}
        mobileTitle={(record) => record.groupName || '未分组'}
        renderMobileCard={renderMobileCard}
        mobileActions={renderActions}
      />
      <MobilePager
        current={model.casePage}
        pageSize={PAGE_SIZE}
        total={model.caseTotal}
        onChange={(next) => void model.loadCases(next)}
      />
    </SectionCard>
  );
}
