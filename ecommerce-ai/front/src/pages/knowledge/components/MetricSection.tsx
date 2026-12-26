import { useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import { Button, Form, Input, Modal, Popconfirm, Select, message } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { PlusOutlined } from '@ant-design/icons';
import { dwApi } from '../../../api';
import type { DwMetric } from '../../../api/types';
import { DataTable, EmptyState, SectionCard, StatusTag } from '../../../components/ui';
import MobilePager from './MobilePager';
import styles from './sections.module.css';

/** 每页条数：与后端默认分页一致 */
const PAGE_SIZE = 10;

/** 指标表单值：编码与名称为必填。用 type 而非 interface，使其可隐式索引到 Record<string, unknown> */
type MetricFormValues = {
  metricCode: string;
  metricName: string;
  category?: string;
  unit?: string;
  caliber?: string;
  sourceType?: string;
  sourceRef?: string;
  aggregate?: string;
};

const SOURCE_TYPE_OPTIONS = [
  { label: '埋点', value: 'TRACK' },
  { label: '业务表', value: 'TABLE' },
  { label: '外部', value: 'EXTERNAL' },
];

const AGGREGATE_OPTIONS = [
  { label: '求和', value: 'SUM' },
  { label: '计数', value: 'COUNT' },
  { label: '去重', value: 'DISTINCT' },
  { label: '平均', value: 'AVG' },
];

interface MetricSectionProps {
  /** 增删改后刷新页面级概览计数 */
  onChanged?: () => void;
}

/** 指标口径：指标定义的新建、编辑与删除（桌面与移动共用，移动端表格降级为卡片） */
export default function MetricSection({ onChanged }: MetricSectionProps) {
  const [metrics, setMetrics] = useState<DwMetric[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<DwMetric | null>(null);
  const [form] = Form.useForm<MetricFormValues>();

  const load = async (nextPage = 1) => {
    setLoading(true);
    try {
      const data = await dwApi.metrics({ page: nextPage, size: PAGE_SIZE });
      setMetrics(data.records);
      setTotal(data.total);
      setPage(nextPage);
    } catch {
      // 拦截器已提示
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load(1);
  }, []);

  const openCreate = () => {
    setEditing(null);
    form.resetFields();
    setModalOpen(true);
  };

  const openEdit = (record: DwMetric) => {
    setEditing(record);
    form.setFieldsValue({
      metricCode: record.metricCode,
      metricName: record.metricName,
      category: record.category,
      unit: record.unit,
      caliber: record.caliber,
      sourceType: record.sourceType,
      sourceRef: record.sourceRef,
      aggregate: record.aggregate,
    });
    setModalOpen(true);
  };

  const submit = async () => {
    const values = await form.validateFields().catch(() => null);
    if (!values) return;
    try {
      if (editing) {
        await dwApi.updateMetric(editing.id, values);
        message.success('指标已更新');
      } else {
        await dwApi.createMetric(values);
        message.success('指标已创建');
      }
      setModalOpen(false);
      onChanged?.();
      await load(page);
    } catch {
      // 校验或请求失败
    }
  };

  const remove = async (id: number) => {
    try {
      await dwApi.removeMetric(id);
      message.success('已删除');
      onChanged?.();
      await load(page);
    } catch {
      // 拦截器已提示
    }
  };

  const renderActions = (record: DwMetric): ReactNode => (
    <div className={styles.rowActions}>
      <Button type="link" size="small" onClick={() => openEdit(record)}>
        编辑
      </Button>
      <Popconfirm title="确认删除该指标？" onConfirm={() => void remove(record.id)}>
        <Button type="link" size="small" danger>
          删除
        </Button>
      </Popconfirm>
    </div>
  );

  const columns: ColumnsType<DwMetric> = [
    { title: '指标编码', dataIndex: 'metricCode', width: 150 },
    { title: '指标名称', dataIndex: 'metricName', width: 160 },
    { title: '分类', dataIndex: 'category', width: 110 },
    { title: '单位', dataIndex: 'unit', width: 80 },
    { title: '口径说明', dataIndex: 'caliber', ellipsis: true },
    { title: '来源', dataIndex: 'sourceType', width: 110 },
    { title: '聚合', dataIndex: 'aggregate', width: 100 },
    {
      title: '状态',
      dataIndex: 'enabled',
      width: 90,
      render: (value: number | undefined) =>
        value === 1 ? (
          <StatusTag tone="success">启用</StatusTag>
        ) : (
          <StatusTag tone="neutral">停用</StatusTag>
        ),
    },
    { title: '操作', key: 'action', width: 140, render: (_, record) => renderActions(record) },
  ];

  const renderMobileCard = (record: DwMetric): ReactNode => (
    <>
      <div className={styles.cardHead}>
        <div>
          <div className={styles.cardTitle}>{record.metricName || record.metricCode}</div>
          <div className={styles.cardMeta}>
            {record.metricCode} · {record.category || '未分类'} · {record.unit || '无单位'}
          </div>
        </div>
        {record.enabled === 1 ? (
          <StatusTag tone="success">启用</StatusTag>
        ) : (
          <StatusTag tone="neutral">停用</StatusTag>
        )}
      </div>
      {record.caliber ? <div className={styles.cardText}>{record.caliber}</div> : null}
      <div className={styles.cardFields}>
        <div>
          <div className={styles.fieldLabel}>来源</div>
          <div className={styles.fieldValue}>{record.sourceType || '-'}</div>
        </div>
        <div>
          <div className={styles.fieldLabel}>聚合</div>
          <div className={styles.fieldValue}>{record.aggregate || '-'}</div>
        </div>
        <div>
          <div className={styles.fieldLabel}>来源引用</div>
          <div className={styles.fieldValue}>{record.sourceRef || '-'}</div>
        </div>
      </div>
    </>
  );

  return (
    <>
      <SectionCard
        title="指标口径"
        description="定义指标编码、口径与聚合方式，供埋点日报与报表引用"
        extra={
          <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
            新建指标
          </Button>
        }
      >
        <DataTable<DwMetric>
          rowKey="id"
          columns={columns}
          dataSource={metrics}
          loading={loading}
          pagination={{
            current: page,
            pageSize: PAGE_SIZE,
            total,
            showTotal: (t) => `共 ${t} 条`,
            onChange: (next) => void load(next),
          }}
          emptyText={<EmptyState title="暂无指标" description="点击右上角「新建指标」录入第一个口径" />}
          mobileTitle={(record) => record.metricName || record.metricCode}
          renderMobileCard={renderMobileCard}
          mobileActions={renderActions}
        />
        <MobilePager
          current={page}
          pageSize={PAGE_SIZE}
          total={total}
          onChange={(next) => void load(next)}
        />
      </SectionCard>

      <Modal
        title={editing ? '编辑指标' : '新建指标'}
        open={modalOpen}
        onCancel={() => setModalOpen(false)}
        onOk={() => void submit()}
        okText="保存"
        destroyOnHidden
      >
        <Form form={form} layout="vertical" preserve={false}>
          <Form.Item name="metricCode" label="指标编码" rules={[{ required: true }]}>
            <Input placeholder="如 sales_amount" />
          </Form.Item>
          <Form.Item name="metricName" label="指标名称" rules={[{ required: true }]}>
            <Input placeholder="如 销售额" />
          </Form.Item>
          <Form.Item name="category" label="分类">
            <Input placeholder="如 销售 / 客服" />
          </Form.Item>
          <Form.Item name="unit" label="单位">
            <Input placeholder="如 元 / 次" />
          </Form.Item>
          <Form.Item name="caliber" label="口径说明">
            <Input.TextArea rows={3} placeholder="指标定义、统计范围、计算方式" />
          </Form.Item>
          <Form.Item name="sourceType" label="来源类型">
            <Select allowClear options={SOURCE_TYPE_OPTIONS} />
          </Form.Item>
          <Form.Item name="sourceRef" label="来源引用">
            <Input placeholder="表名 / 事件名" />
          </Form.Item>
          <Form.Item name="aggregate" label="聚合方式">
            <Select allowClear options={AGGREGATE_OPTIONS} />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}
