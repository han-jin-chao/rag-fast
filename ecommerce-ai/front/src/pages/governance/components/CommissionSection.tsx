import type { ReactNode } from 'react';
import { Button, InputNumber, Select, Space } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { DataTable, EmptyState, SectionCard, StatusTag } from '../../../components/ui';
import type { AssessCommission } from '../../../api/types';
import { commissionTone } from './assessMeta';
import type { AssessController } from './useAssessController';
import styles from './assessSections.module.css';

interface CommissionSectionProps {
  controller: AssessController;
}

/** 提成核算区块：选择周期与用户后按基本工资核算绩效提成 */
export default function CommissionSection({ controller }: CommissionSectionProps) {
  const columns: ColumnsType<AssessCommission> = [
    { title: '用户ID', dataIndex: 'userId', key: 'userId', width: 100 },
    { title: '基本工资', dataIndex: 'baseAmount', key: 'baseAmount', width: 120 },
    { title: '绩效系数', dataIndex: 'perfFactor', key: 'perfFactor', width: 120 },
    { title: '提成', dataIndex: 'commission', key: 'commission', width: 120 },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 120,
      render: (value?: string) => (
        <StatusTag tone={commissionTone(value)}>{value ?? '-'}</StatusTag>
      ),
    },
  ];

  const renderMobileCard = (row: AssessCommission): ReactNode => (
    <>
      <div className={styles.cardHead}>
        <div className={styles.cardTitle}>用户 {row.userId}</div>
        <StatusTag tone={commissionTone(row.status)}>{row.status ?? '-'}</StatusTag>
      </div>
      <div className={styles.cardFields}>
        <div>
          <div className={styles.fieldLabel}>基本工资</div>
          <div className={styles.fieldValue}>{row.baseAmount ?? '-'}</div>
        </div>
        <div>
          <div className={styles.fieldLabel}>绩效系数</div>
          <div className={styles.fieldValue}>{row.perfFactor ?? '-'}</div>
        </div>
        <div>
          <div className={styles.fieldLabel}>提成</div>
          <div className={styles.fieldValue}>{row.commission ?? '-'}</div>
        </div>
      </div>
    </>
  );

  return (
    <SectionCard
      title="提成核算"
      description="按考核周期与用户核算绩效提成"
      extra={
        <Space className={styles.toolbar} size={8} wrap>
          <Select
            className={styles.periodSelect}
            placeholder="选择考核周期"
            value={controller.commissionPeriodId}
            onChange={(value: number) => controller.setCommissionPeriodId(value)}
            options={controller.periodOptions}
          />
          <InputNumber
            className={styles.numberInput}
            placeholder="用户ID"
            value={controller.commissionUserId}
            onChange={(value) => controller.setCommissionUserId(value === null ? null : Number(value))}
          />
          <InputNumber
            className={styles.numberInput}
            placeholder="基本工资"
            value={controller.commissionBase}
            onChange={(value) => controller.setCommissionBase(Number(value ?? 0))}
          />
          <Button type="primary" loading={controller.commissionLoading} onClick={controller.runCommission}>
            核算
          </Button>
        </Space>
      }
    >
      <DataTable<AssessCommission>
        rowKey="id"
        columns={columns}
        dataSource={controller.commissionRows}
        loading={controller.commissionLoading}
        pagination={false}
        emptyText={<EmptyState title="选择周期与用户后点击核算" description="核算结果将展示在此" />}
        mobileTitle={(row) => `用户 ${row.userId}`}
        renderMobileCard={renderMobileCard}
      />
    </SectionCard>
  );
}
