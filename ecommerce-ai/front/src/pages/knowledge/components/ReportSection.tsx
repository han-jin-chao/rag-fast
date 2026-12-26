import { useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import { Button, Form, Input, Modal, Popconfirm, Select, message } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { PlusOutlined, ThunderboltOutlined } from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import { dwApi } from '../../../api';
import type { DwReport, DwReportSeries } from '../../../api/types';
import { DataTable, EmptyState, SectionCard } from '../../../components/ui';
import { brand } from '../../../theme/tokens';
import MobilePager from './MobilePager';
import styles from './sections.module.css';

/** 每页条数：与后端默认分页一致 */
const PAGE_SIZE = 10;

/** 报表表单值：名称为必填，指标编码多个用逗号分隔。用 type 而非 interface，使其可隐式索引到 Record<string, unknown> */
type ReportFormValues = {
  name: string;
  reportType?: string;
  metricCodes?: string;
  chartType?: string;
};

const CHART_TYPE_OPTIONS = [
  { label: '柱状图', value: 'BAR' },
  { label: '折线图', value: 'LINE' },
  { label: '表格', value: 'TABLE' },
];

/** 单个指标的时序柱状图：横轴日期、纵轴指标值 */
function buildSeriesOption(series: DwReportSeries): EChartsOption {
  return {
    color: [brand.primary],
    tooltip: { trigger: 'axis' },
    grid: { left: 48, right: 16, top: 24, bottom: 32 },
    xAxis: {
      type: 'category',
      data: series.points.map((point) => point.date),
      axisLabel: { fontSize: 11 },
    },
    yAxis: { type: 'value' },
    series: [
      {
        name: series.metricName || series.metricCode,
        type: 'bar',
        barMaxWidth: 28,
        data: series.points.map((point) => point.value),
      },
    ],
  };
}

interface ReportSectionProps {
  /** 增删改后刷新页面级概览计数 */
  onChanged?: () => void;
}

/** 报表与可视化：报表的新建 / 编辑 / 删除，以及构建后的按指标时序图 */
export default function ReportSection({ onChanged }: ReportSectionProps) {
  const [reports, setReports] = useState<DwReport[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<DwReport | null>(null);
  const [form] = Form.useForm<ReportFormValues>();
  const [series, setSeries] = useState<DwReportSeries[]>([]);
  const [building, setBuilding] = useState(false);

  const load = async (nextPage = 1) => {
    setLoading(true);
    try {
      const data = await dwApi.reports({ page: nextPage, size: PAGE_SIZE });
      setReports(data.records);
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

  const openEdit = (record: DwReport) => {
    setEditing(record);
    form.setFieldsValue({
      name: record.name,
      reportType: record.reportType,
      metricCodes: record.metricCodes,
      chartType: record.chartType,
    });
    setModalOpen(true);
  };

  const submit = async () => {
    const values = await form.validateFields().catch(() => null);
    if (!values) return;
    try {
      if (editing) {
        await dwApi.updateReport(editing.id, values);
        message.success('报表已更新');
      } else {
        await dwApi.createReport(values);
        message.success('报表已创建');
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
      await dwApi.removeReport(id);
      message.success('已删除');
      onChanged?.();
      await load(page);
    } catch {
      // 拦截器已提示
    }
  };

  const buildReport = async () => {
    if (reports.length === 0) {
      message.warning('请先创建报表');
      return;
    }
    setBuilding(true);
    try {
      const data = await dwApi.buildReport({ reportId: reports[0].id });
      setSeries(data.items ?? []);
    } catch {
      // 拦截器已提示
    } finally {
      setBuilding(false);
    }
  };

  const renderActions = (record: DwReport): ReactNode => (
    <div className={styles.rowActions}>
      <Button type="link" size="small" onClick={() => openEdit(record)}>
        编辑
      </Button>
      <Popconfirm title="确认删除该报表？" onConfirm={() => void remove(record.id)}>
        <Button type="link" size="small" danger>
          删除
        </Button>
      </Popconfirm>
    </div>
  );

  const columns: ColumnsType<DwReport> = [
    { title: '报表名称', dataIndex: 'name', ellipsis: true },
    { title: '类型', dataIndex: 'reportType', width: 120 },
    { title: '指标', dataIndex: 'metricCodes', width: 180, ellipsis: true },
    { title: '图表', dataIndex: 'chartType', width: 110 },
    { title: '操作', key: 'action', width: 140, render: (_, record) => renderActions(record) },
  ];

  const renderMobileCard = (record: DwReport): ReactNode => (
    <>
      <div className={styles.cardHead}>
        <div className={styles.cardTitle}>{record.name}</div>
      </div>
      <div className={styles.cardMeta}>
        {record.reportType || '未标注类型'} · {record.chartType || '未指定图表'}
      </div>
      <div className={styles.cardFields}>
        <div>
          <div className={styles.fieldLabel}>指标编码</div>
          <div className={styles.fieldValue}>{record.metricCodes || '-'}</div>
        </div>
      </div>
    </>
  );

  return (
    <div className={styles.stack}>
      <SectionCard
        title="报表与可视化"
        description="把指标编码组合成报表，构建后按时序图查看"
        extra={
          <div className={styles.rowActions}>
            <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
              新建报表
            </Button>
            <Button icon={<ThunderboltOutlined />} loading={building} onClick={() => void buildReport()}>
              构建报表
            </Button>
          </div>
        }
      >
        <DataTable<DwReport>
          rowKey="id"
          columns={columns}
          dataSource={reports}
          loading={loading}
          pagination={{
            current: page,
            pageSize: PAGE_SIZE,
            total,
            showTotal: (t) => `共 ${t} 条`,
            onChange: (next) => void load(next),
          }}
          emptyText={<EmptyState title="暂无报表" description="点击「新建报表」配置指标与图表类型" />}
          mobileTitle={(record) => record.name}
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

      {series.length > 0 ? (
        <SectionCard title="报表数据" description="构建结果按指标分时序展示">
          <div className={styles.chartGrid}>
            {series.map((item) => (
              <div className={styles.chartItem} key={item.metricCode}>
                <div className={styles.chartTitle}>{item.metricName || item.metricCode}</div>
                <ReactECharts className={styles.chart} option={buildSeriesOption(item)} notMerge />
              </div>
            ))}
          </div>
        </SectionCard>
      ) : null}

      <Modal
        title={editing ? '编辑报表' : '新建报表'}
        open={modalOpen}
        onCancel={() => setModalOpen(false)}
        onOk={() => void submit()}
        okText="保存"
        destroyOnHidden
      >
        <Form form={form} layout="vertical" preserve={false}>
          <Form.Item name="name" label="报表名称" rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Form.Item name="reportType" label="报表类型">
            <Input placeholder="如 日报 / 月报" />
          </Form.Item>
          <Form.Item name="metricCodes" label="指标编码" tooltip="多个用逗号分隔">
            <Input placeholder="sales_amount,order_count" />
          </Form.Item>
          <Form.Item name="chartType" label="图表类型">
            <Select allowClear options={CHART_TYPE_OPTIONS} />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
