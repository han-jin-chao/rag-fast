import { useEffect, useState } from 'react';
import {
  Button,
  Card,
  Empty,
  Form,
  Input,
  Modal,
  Popconfirm,
  Select,
  Space,
  Table,
  Tabs,
  Tag,
  message,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { PlusOutlined, ReloadOutlined } from '@ant-design/icons';
import { dwApi } from '../api';
import type { DwDaily, DwExport, DwMetric, DwReport, DwReportSeries } from '../api/types';

type MetricForm = {
  metricCode: string;
  metricName: string;
  category?: string;
  unit?: string;
  caliber?: string;
  sourceType?: string;
  sourceRef?: string;
  aggregate?: string;
};

type ReportForm = {
  name: string;
  reportType?: string;
  metricCodes?: string;
  chartType?: string;
};

/** 数据中台：指标口径 / 埋点与日报 / 报表可视化 / 导出记录 */
export default function DataPlatform() {
  // ---------------- 指标 ----------------
  const [metrics, setMetrics] = useState<DwMetric[]>([]);
  const [metricTotal, setMetricTotal] = useState(0);
  const [metricPage, setMetricPage] = useState(1);
  const [metricLoading, setMetricLoading] = useState(false);
  const [metricModal, setMetricModal] = useState(false);
  const [metricEditing, setMetricEditing] = useState<DwMetric | null>(null);
  const [metricForm] = Form.useForm<MetricForm>();

  // ---------------- 埋点 / 日报 ----------------
  const [trackForm] = Form.useForm<Record<string, string>>();
  const [daily, setDaily] = useState<DwDaily[]>([]);
  const [dailyTotal, setDailyTotal] = useState(0);
  const [dailyPage, setDailyPage] = useState(1);
  const [dailyLoading, setDailyLoading] = useState(false);
  const [statDate, setStatDate] = useState('');

  // ---------------- 报表 ----------------
  const [reports, setReports] = useState<DwReport[]>([]);
  const [reportTotal, setReportTotal] = useState(0);
  const [reportPage, setReportPage] = useState(1);
  const [reportModal, setReportModal] = useState(false);
  const [reportEditing, setReportEditing] = useState<DwReport | null>(null);
  const [reportForm] = Form.useForm<ReportForm>();
  const [series, setSeries] = useState<DwReportSeries[]>([]);
  const [building, setBuilding] = useState(false);

  // ---------------- 导出 ----------------
  const [exports, setExports] = useState<DwExport[]>([]);
  const [exportTotal, setExportTotal] = useState(0);
  const [exportPage, setExportPage] = useState(1);

  const loadMetrics = async (p = 1) => {
    setMetricLoading(true);
    try {
      const data = await dwApi.metrics({ page: p, size: 10 });
      setMetrics(data.records);
      setMetricTotal(data.total);
      setMetricPage(p);
    } catch {
      // 拦截器已提示
    } finally {
      setMetricLoading(false);
    }
  };

  const loadDaily = async (p = 1) => {
    setDailyLoading(true);
    try {
      const data = await dwApi.daily({ page: p, size: 10, statDate: statDate || undefined });
      setDaily(data.records);
      setDailyTotal(data.total);
      setDailyPage(p);
    } catch {
      // 拦截器已提示
    } finally {
      setDailyLoading(false);
    }
  };

  const loadReports = async (p = 1) => {
    try {
      const data = await dwApi.reports({ page: p, size: 10 });
      setReports(data.records);
      setReportTotal(data.total);
      setReportPage(p);
    } catch {
      // 拦截器已提示
    }
  };

  const loadExports = async (p = 1) => {
    try {
      const data = await dwApi.exports({ page: p, size: 10 });
      setExports(data.records);
      setExportTotal(data.total);
      setExportPage(p);
    } catch {
      // 拦截器已提示
    }
  };

  useEffect(() => {
    loadMetrics(1);
    loadDaily(1);
    loadReports(1);
    loadExports(1);
  }, []);

  const submitMetric = async () => {
    const values = await metricForm.validateFields();
    try {
      if (metricEditing) {
        await dwApi.updateMetric(metricEditing.id, values);
        message.success('指标已更新');
      } else {
        await dwApi.createMetric(values);
        message.success('指标已创建');
      }
      setMetricModal(false);
      loadMetrics(metricPage);
    } catch {
      // 校验或请求失败
    }
  };

  const submitReport = async () => {
    const values = await reportForm.validateFields();
    try {
      if (reportEditing) {
        await dwApi.updateReport(reportEditing.id, values);
        message.success('报表已更新');
      } else {
        await dwApi.createReport(values);
        message.success('报表已创建');
      }
      setReportModal(false);
      loadReports(reportPage);
    } catch {
      // 校验或请求失败
    }
  };

  const submitTrack = async () => {
    const values = await trackForm.validateFields();
    try {
      let props: Record<string, unknown> = {};
      if (values.props) {
        props = JSON.parse(values.props) as Record<string, unknown>;
      }
      await dwApi.track({
        eventName: values.eventName,
        channel: values.channel,
        sessionId: values.sessionId,
        props,
      });
      message.success('埋点已上报');
      trackForm.resetFields();
      loadDaily(1);
    } catch {
      message.error('埋点上报失败，请检查 props 是否为合法 JSON');
    }
  };

  const buildReport = async () => {
    if (!reports.length) {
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

  const doExport = async () => {
    if (!reports.length) {
      message.warning('请先创建报表');
      return;
    }
    try {
      await dwApi.createExport({ reportId: reports[0].id, name: reports[0].name });
      message.success('导出任务已完成');
      loadExports(1);
    } catch {
      // 拦截器已提示
    }
  };

  const metricColumns: ColumnsType<DwMetric> = [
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
      width: 80,
      render: (v: number) => <Tag color={v === 1 ? 'green' : 'default'}>{v === 1 ? '启用' : '停用'}</Tag>,
    },
    {
      title: '操作',
      key: 'action',
      width: 130,
      render: (_, r) => (
        <Space size={0}>
          <Button
            type="link"
            size="small"
            onClick={() => {
              setMetricEditing(r);
              metricForm.setFieldsValue({
                metricCode: r.metricCode,
                metricName: r.metricName,
                category: r.category,
                unit: r.unit,
                caliber: r.caliber,
                sourceType: r.sourceType,
                sourceRef: r.sourceRef,
                aggregate: r.aggregate,
              });
              setMetricModal(true);
            }}
          >
            编辑
          </Button>
          <Popconfirm title="确认删除该指标？" onConfirm={async () => {
            await dwApi.removeMetric(r.id);
            message.success('已删除');
            loadMetrics(metricPage);
          }}>
            <Button type="link" size="small" danger>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  const reportColumns: ColumnsType<DwReport> = [
    { title: '报表名称', dataIndex: 'name', ellipsis: true },
    { title: '类型', dataIndex: 'reportType', width: 120 },
    { title: '指标', dataIndex: 'metricCodes', width: 180, ellipsis: true },
    { title: '图表', dataIndex: 'chartType', width: 110 },
    {
      title: '操作',
      key: 'action',
      width: 130,
      render: (_, r) => (
        <Space size={0}>
          <Button
            type="link"
            size="small"
            onClick={() => {
              setReportEditing(r);
              reportForm.setFieldsValue({
                name: r.name,
                reportType: r.reportType,
                metricCodes: r.metricCodes,
                chartType: r.chartType,
              });
              setReportModal(true);
            }}
          >
            编辑
          </Button>
          <Popconfirm title="确认删除该报表？" onConfirm={async () => {
            await dwApi.removeReport(r.id);
            message.success('已删除');
            loadReports(reportPage);
          }}>
            <Button type="link" size="small" danger>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  const exportColumns: ColumnsType<DwExport> = [
    { title: '文件名', dataIndex: 'fileName', ellipsis: true },
    { title: '行数', dataIndex: 'rowCount', width: 100 },
    {
      title: '状态',
      dataIndex: 'status',
      width: 110,
      render: (v: string) => <Tag color={v === 'SUCCESS' ? 'green' : 'orange'}>{v ?? '-'}</Tag>,
    },
    { title: '创建时间', dataIndex: 'createTime', width: 190 },
  ];

  return (
    <div>
      <div style={{ marginBottom: 12 }}>
        <span className="page-hero-title">数据中台</span>
      </div>
      <Card className="enterprise-card">
        <Tabs
          items={[
            {
              key: 'metric',
              label: '指标口径',
              children: (
                <>
                  <Space style={{ marginBottom: 12 }}>
                    <Button
                      type="primary"
                      icon={<PlusOutlined />}
                      onClick={() => {
                        setMetricEditing(null);
                        metricForm.resetFields();
                        setMetricModal(true);
                      }}
                    >
                      新建指标
                    </Button>
                  </Space>
                  <Table<DwMetric>
                    rowKey="id"
                    loading={metricLoading}
                    dataSource={metrics}
                    columns={metricColumns}
                    pagination={{
                      current: metricPage,
                      pageSize: 10,
                      total: metricTotal,
                      showTotal: (t) => `共 ${t} 条`,
                      onChange: (p) => loadMetrics(p),
                    }}
                    locale={{ emptyText: <Empty description="暂无指标" /> }}
                  />
                </>
              ),
            },
            {
              key: 'event',
              label: '埋点与日报',
              children: (
                <Space direction="vertical" style={{ width: '100%' }} size="middle">
                  <Card size="small" title="上报埋点">
                    <Form form={trackForm} layout="inline">
                      <Form.Item name="eventName" label="事件名" rules={[{ required: true }]}>
                        <Input placeholder="如 product_view" />
                      </Form.Item>
                      <Form.Item name="channel" label="渠道">
                        <Input placeholder="如 web / app" />
                      </Form.Item>
                      <Form.Item name="sessionId" label="会话ID">
                        <Input placeholder="可选" />
                      </Form.Item>
                      <Form.Item name="props" label="属性JSON">
                        <Input.TextArea rows={1} style={{ width: 260 }} placeholder='{"channel":"web"}' />
                      </Form.Item>
                      <Form.Item>
                        <Button type="primary" onClick={submitTrack}>
                          上报
                        </Button>
                      </Form.Item>
                    </Form>
                  </Card>
                  <Space wrap>
                    <Input
                      placeholder="统计日期 yyyy-MM-dd"
                      value={statDate}
                      onChange={(e) => setStatDate(e.target.value)}
                      style={{ width: 200 }}
                    />
                    <Button onClick={() => loadDaily(1)}>查询日报</Button>
                    <Button
                      icon={<ReloadOutlined />}
                      onClick={async () => {
                        await dwApi.aggregate({ statDate: statDate || undefined });
                        message.success('已按当日重算');
                        loadDaily(1);
                      }}
                    >
                      按当日重算
                    </Button>
                  </Space>
                  <Table<DwDaily>
                    rowKey="id"
                    loading={dailyLoading}
                    dataSource={daily}
                    pagination={{
                      current: dailyPage,
                      pageSize: 10,
                      total: dailyTotal,
                      showTotal: (t) => `共 ${t} 条`,
                      onChange: (p) => loadDaily(p),
                    }}
                    columns={[
                      { title: '日期', dataIndex: 'statDate', width: 130 },
                      { title: '指标', dataIndex: 'metricCode', width: 160 },
                      { title: '维度', dataIndex: 'dimension', width: 110 },
                      { title: '维度值', dataIndex: 'dimValue', width: 130 },
                      { title: '指标值', dataIndex: 'metricValue', width: 110 },
                    ]}
                    locale={{ emptyText: <Empty description="暂无日报数据" /> }}
                  />
                </Space>
              ),
            },
            {
              key: 'report',
              label: '报表与可视化',
              children: (
                <Space direction="vertical" style={{ width: '100%' }} size="middle">
                  <Space wrap>
                    <Button
                      type="primary"
                      icon={<PlusOutlined />}
                      onClick={() => {
                        setReportEditing(null);
                        reportForm.resetFields();
                        setReportModal(true);
                      }}
                    >
                      新建报表
                    </Button>
                    <Button loading={building} onClick={buildReport}>
                      构建报表
                    </Button>
                  </Space>
                  <Table<DwReport>
                    rowKey="id"
                    dataSource={reports}
                    columns={reportColumns}
                    pagination={{
                      current: reportPage,
                      pageSize: 10,
                      total: reportTotal,
                      showTotal: (t) => `共 ${t} 条`,
                      onChange: (p) => loadReports(p),
                    }}
                    locale={{ emptyText: <Empty description="暂无报表" /> }}
                  />
                  {series.length > 0 && (
                    <Card size="small" title="报表数据">
                      {series.map((s) => (
                        <div key={s.metricCode} style={{ marginBottom: 16 }}>
                          <div style={{ fontWeight: 600, marginBottom: 6 }}>
                            {s.metricName || s.metricCode}
                          </div>
                          {s.points.map((pt) => {
                            const max = Math.max(...s.points.map((x) => x.value), 1);
                            return (
                              <div key={pt.date} style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                                <span style={{ width: 96, color: '#8c8c8c' }}>{pt.date}</span>
                                <div
                                  style={{
                                    height: 12,
                                    width: `${Math.round((pt.value / max) * 320)}px`,
                                    background: '#1677ff',
                                    borderRadius: 2,
                                  }}
                                />
                                <span>{pt.value}</span>
                              </div>
                            );
                          })}
                        </div>
                      ))}
                    </Card>
                  )}
                </Space>
              ),
            },
            {
              key: 'export',
              label: '导出记录',
              children: (
                <>
                  <Space style={{ marginBottom: 12 }}>
                    <Button type="primary" onClick={doExport}>
                      导出当前报表
                    </Button>
                  </Space>
                  <Table<DwExport>
                    rowKey="id"
                    dataSource={exports}
                    columns={exportColumns}
                    pagination={{
                      current: exportPage,
                      pageSize: 10,
                      total: exportTotal,
                      showTotal: (t) => `共 ${t} 条`,
                      onChange: (p) => loadExports(p),
                    }}
                    locale={{ emptyText: <Empty description="暂无导出记录" /> }}
                  />
                </>
              ),
            },
          ]}
        />
      </Card>

      <Modal
        title={metricEditing ? '编辑指标' : '新建指标'}
        open={metricModal}
        onCancel={() => setMetricModal(false)}
        onOk={submitMetric}
        destroyOnClose
      >
        <Form form={metricForm} layout="vertical">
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
            <Select
              allowClear
              options={[
                { label: '埋点', value: 'TRACK' },
                { label: '业务表', value: 'TABLE' },
                { label: '外部', value: 'EXTERNAL' },
              ]}
            />
          </Form.Item>
          <Form.Item name="sourceRef" label="来源引用">
            <Input placeholder="表名 / 事件名" />
          </Form.Item>
          <Form.Item name="aggregate" label="聚合方式">
            <Select
              allowClear
              options={[
                { label: '求和', value: 'SUM' },
                { label: '计数', value: 'COUNT' },
                { label: '去重', value: 'DISTINCT' },
                { label: '平均', value: 'AVG' },
              ]}
            />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title={reportEditing ? '编辑报表' : '新建报表'}
        open={reportModal}
        onCancel={() => setReportModal(false)}
        onOk={submitReport}
        destroyOnClose
      >
        <Form form={reportForm} layout="vertical">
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
            <Select
              allowClear
              options={[
                { label: '柱状图', value: 'BAR' },
                { label: '折线图', value: 'LINE' },
                { label: '表格', value: 'TABLE' },
              ]}
            />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}