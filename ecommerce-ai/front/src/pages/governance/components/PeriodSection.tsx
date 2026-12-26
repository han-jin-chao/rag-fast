import type { ReactNode } from 'react';
import { Button, Form, Input, Modal, Popconfirm } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { PlusOutlined } from '@ant-design/icons';
import { DataTable, EmptyState, SectionCard, StatusTag } from '../../../components/ui';
import type { AssessPeriod } from '../../../api/types';
import { PERIOD_PAGE_SIZE, periodTone } from './assessMeta';
import type { AssessController } from './useAssessController';
import MobilePager from './MobilePager';
import styles from './assessSections.module.css';

interface PeriodSectionProps {
  controller: AssessController;
}

/** 考核周期区块：周期列表的新建、编辑、删除与分页 */
export default function PeriodSection({ controller }: PeriodSectionProps) {
  const renderActions = (row: AssessPeriod): ReactNode => (
    <div className={styles.rowActions}>
      <Button type="link" size="small" onClick={() => controller.openPeriodEdit(row)}>
        编辑
      </Button>
      <Popconfirm title="确认删除该考核周期？" onConfirm={() => controller.removePeriod(row)}>
        <Button type="link" size="small" danger>
          删除
        </Button>
      </Popconfirm>
    </div>
  );

  const renderMobileActions = (row: AssessPeriod): ReactNode => (
    <div className={styles.cardActions}>
      <Button size="middle" onClick={() => controller.openPeriodEdit(row)}>
        编辑
      </Button>
      <Popconfirm title="确认删除该考核周期？" onConfirm={() => controller.removePeriod(row)}>
        <Button size="middle" danger>
          删除
        </Button>
      </Popconfirm>
    </div>
  );

  const columns: ColumnsType<AssessPeriod> = [
    { title: '名称', dataIndex: 'name', key: 'name', ellipsis: true },
    {
      title: '起止日期',
      key: 'range',
      render: (_, row) => `${row.startDate} ~ ${row.endDate}`,
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 120,
      render: (value?: string) => (
        <StatusTag tone={periodTone(value)}>{value ?? '-'}</StatusTag>
      ),
    },
    { title: '操作', key: 'action', width: 160, render: (_, row) => renderActions(row) },
  ];

  const renderMobileCard = (row: AssessPeriod): ReactNode => (
    <>
      <div className={styles.cardHead}>
        <div className={styles.cardTitle}>{row.name}</div>
        <StatusTag tone={periodTone(row.status)}>{row.status ?? '-'}</StatusTag>
      </div>
      <div className={styles.cardMeta}>
        {row.startDate} ~ {row.endDate}
      </div>
    </>
  );

  return (
    <>
      <SectionCard
        title="考核周期"
        description={`共 ${controller.periodTotal} 个周期`}
        extra={
          <Button
            type="primary"
            className={styles.actionBtn}
            icon={<PlusOutlined />}
            onClick={controller.openPeriodCreate}
          >
            新建周期
          </Button>
        }
      >
        <DataTable<AssessPeriod>
          rowKey="id"
          columns={columns}
          dataSource={controller.periods}
          loading={controller.periodLoading}
          pagination={{
            current: controller.periodPage,
            pageSize: PERIOD_PAGE_SIZE,
            total: controller.periodTotal,
            showTotal: (count: number) => `共 ${count} 条`,
            onChange: (next: number) => controller.setPeriodPage(next),
          }}
          emptyText={
            <EmptyState title="暂无考核周期" description="点击右上角「新建周期」创建第一个考核周期" />
          }
          mobileTitle={(row) => row.name}
          renderMobileCard={renderMobileCard}
          mobileActions={renderMobileActions}
        />
        <MobilePager
          current={controller.periodPage}
          pageSize={PERIOD_PAGE_SIZE}
          total={controller.periodTotal}
          onChange={(next) => controller.setPeriodPage(next)}
        />
      </SectionCard>

      <Modal
        title={controller.editingPeriod ? '编辑考核周期' : '新建考核周期'}
        open={controller.periodModal}
        onCancel={() => controller.setPeriodModal(false)}
        onOk={() => void controller.submitPeriod()}
        okText="保存"
        destroyOnHidden
      >
        <Form form={controller.periodForm} layout="vertical" preserve={false}>
          <Form.Item name="name" label="名称" rules={[{ required: true, message: '请输入名称' }]}>
            <Input placeholder="如：2026年第一季度" />
          </Form.Item>
          <Form.Item
            name="startDate"
            label="开始日期"
            rules={[{ required: true, message: '请输入开始日期' }]}
          >
            <Input placeholder="yyyy-MM-dd" />
          </Form.Item>
          <Form.Item
            name="endDate"
            label="结束日期"
            rules={[{ required: true, message: '请输入结束日期' }]}
          >
            <Input placeholder="yyyy-MM-dd" />
          </Form.Item>
          <Form.Item name="status" label="状态">
            <Input placeholder="如：ACTIVE" />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}
