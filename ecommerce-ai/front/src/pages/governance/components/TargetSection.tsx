import type { ReactNode } from 'react';
import { Button, Col, Form, Input, InputNumber, Modal, Row, Select, Space } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { PlusOutlined } from '@ant-design/icons';
import { DataTable, EmptyState, SectionCard, StatCard } from '../../../components/ui';
import type { AssessTarget } from '../../../api/types';
import { pickNumber } from './assessMeta';
import type { AssessController } from './useAssessController';
import styles from './assessSections.module.css';

interface TargetSectionProps {
  controller: AssessController;
}

/** 目标与评分区块：目标列表 + 评分汇总（右侧） */
export default function TargetSection({ controller }: TargetSectionProps) {
  const columns: ColumnsType<AssessTarget> = [
    { title: '用户ID', dataIndex: 'userId', key: 'userId', width: 100 },
    { title: '指标', dataIndex: 'metricCode', key: 'metricCode' },
    { title: '指标名称', dataIndex: 'metricName', key: 'metricName', ellipsis: true },
    { title: '目标值', dataIndex: 'targetValue', key: 'targetValue', width: 100 },
    {
      title: '实际值',
      dataIndex: 'actualValue',
      key: 'actualValue',
      width: 100,
      render: (value?: number | null) => (value === null || value === undefined ? '-' : value),
    },
    { title: '权重', dataIndex: 'weight', key: 'weight', width: 90 },
    { title: '单位', dataIndex: 'unit', key: 'unit', width: 90 },
  ];

  const renderMobileCard = (row: AssessTarget): ReactNode => (
    <>
      <div className={styles.cardHead}>
        <div className={styles.cardTitle}>{row.metricName || row.metricCode}</div>
        <span className={styles.cardMeta}>用户 {row.userId}</span>
      </div>
      <div className={styles.cardFields}>
        <div>
          <div className={styles.fieldLabel}>指标编码</div>
          <div className={styles.fieldValue}>{row.metricCode}</div>
        </div>
        <div>
          <div className={styles.fieldLabel}>目标值</div>
          <div className={styles.fieldValue}>{row.targetValue ?? '-'}</div>
        </div>
        <div>
          <div className={styles.fieldLabel}>实际值</div>
          <div className={styles.fieldValue}>
            {row.actualValue === null || row.actualValue === undefined ? '-' : row.actualValue}
          </div>
        </div>
        <div>
          <div className={styles.fieldLabel}>权重 / 单位</div>
          <div className={styles.fieldValue}>
            {row.weight ?? '-'} {row.unit ?? ''}
          </div>
        </div>
      </div>
    </>
  );

  const summaryStats = controller.summary
    ? [
        {
          label: '人数',
          value: pickNumber(controller.summary, ['userCount', 'count', 'total', '人数']),
        },
        {
          label: '平均分',
          value: pickNumber(controller.summary, ['avgScore', 'averageScore', 'avg', '平均分']),
        },
        {
          label: '最高分',
          value: pickNumber(controller.summary, ['maxScore', 'max', '最高分']),
        },
        {
          label: '红线人数',
          value: pickNumber(controller.summary, [
            'redLineCount',
            'redLineNum',
            'redLine',
            '红线人数',
          ]),
        },
      ]
    : [];

  return (
    <>
      <Row gutter={[16, 16]}>
        <Col xs={24} lg={16}>
          <SectionCard
            title="目标列表"
            description={`周期内共 ${controller.targets.length} 条目标`}
            extra={
              <Space className={styles.toolbar} size={8} wrap>
                <Select
                  className={styles.periodSelect}
                  placeholder="选择考核周期"
                  value={controller.curPeriodId}
                  onChange={(value: number) => controller.setCurPeriodId(value)}
                  options={controller.periodOptions}
                />
                <Button type="primary" icon={<PlusOutlined />} onClick={controller.openTargetCreate}>
                  新增目标
                </Button>
                <Button onClick={() => controller.setScoreModal(true)}>评分录入</Button>
              </Space>
            }
          >
            <DataTable<AssessTarget>
              rowKey="id"
              columns={columns}
              dataSource={controller.targets}
              loading={controller.targetLoading}
              pagination={false}
              emptyText={
                <EmptyState title="请选择周期后查看目标" description="选择上方考核周期即可加载目标与评分" />
              }
              mobileTitle={(row) => row.metricName || row.metricCode}
              renderMobileCard={renderMobileCard}
            />
          </SectionCard>
        </Col>
        <Col xs={24} lg={8}>
          <SectionCard title="评分汇总" description="当前周期的评分概览">
            {summaryStats.length ? (
              <div className={styles.summaryGrid}>
                {summaryStats.map((item) => (
                  <StatCard key={item.label} label={item.label} value={item.value ?? '-'} />
                ))}
              </div>
            ) : (
              <EmptyState title="暂无评分汇总" description="录入评分后此处展示人数、均分与红线人数" />
            )}
          </SectionCard>
        </Col>
      </Row>

      <Modal
        title="新增目标"
        open={controller.targetModal}
        onCancel={() => controller.setTargetModal(false)}
        onOk={() => void controller.submitTarget()}
        okText="保存"
        destroyOnHidden
      >
        <Form form={controller.targetForm} layout="vertical" preserve={false}>
          <Form.Item
            name="userId"
            label="用户ID"
            rules={[{ required: true, message: '请输入用户ID' }]}
          >
            <InputNumber className={styles.fullWidth} />
          </Form.Item>
          <Form.Item
            name="metricCode"
            label="指标编码"
            rules={[{ required: true, message: '请输入指标编码' }]}
          >
            <Input placeholder="如：salesAmount" />
          </Form.Item>
          <Form.Item name="metricName" label="指标名称">
            <Input placeholder="如：销售额" />
          </Form.Item>
          <Form.Item
            name="targetValue"
            label="目标值"
            rules={[{ required: true, message: '请输入目标值' }]}
          >
            <InputNumber className={styles.fullWidth} />
          </Form.Item>
          <Form.Item name="weight" label="权重">
            <InputNumber className={styles.fullWidth} />
          </Form.Item>
          <Form.Item name="unit" label="单位">
            <Input placeholder="如：元" />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="评分录入"
        open={controller.scoreModal}
        onCancel={() => controller.setScoreModal(false)}
        onOk={() => void controller.submitScore()}
        okText="保存"
        destroyOnHidden
      >
        <Form form={controller.scoreForm} layout="vertical" preserve={false}>
          <Form.Item
            name="userId"
            label="用户ID"
            rules={[{ required: true, message: '请输入用户ID' }]}
          >
            <InputNumber className={styles.fullWidth} />
          </Form.Item>
          <Form.Item
            name="dimension"
            label="评分维度"
            rules={[{ required: true, message: '请输入评分维度' }]}
          >
            <Input placeholder="如：业绩达成" />
          </Form.Item>
          <Form.Item name="score" label="得分" rules={[{ required: true, message: '请输入得分' }]}>
            <InputNumber className={styles.fullWidth} />
          </Form.Item>
          <Form.Item name="weight" label="权重">
            <InputNumber className={styles.fullWidth} />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}
