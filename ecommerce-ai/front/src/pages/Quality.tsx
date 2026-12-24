import { useEffect, useState } from 'react';
import {
  Alert,
  Card,
  Col,
  Empty,
  Progress,
  Row,
  Spin,
  Statistic,
  Table,
  Tag,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import {
  ApiOutlined,
  BugOutlined,
  CheckCircleOutlined,
  CloseCircleOutlined,
  DashboardOutlined,
} from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import { getQualitySummary } from '../api/qualityViz';
import type { QualityCi, QualitySummary, QualityViolation } from '../api/qualityViz';

/** 比例转百分数（0-100 的整数） */
function pct(value?: number | null): number {
  const n = Number(value);
  return Number.isFinite(n) ? Math.round(n * 100) : 0;
}

const ciColumns: ColumnsType<QualityCi> = [
  { title: '流水线', dataIndex: 'name', key: 'name' },
  { title: '触发', dataIndex: 'triggers', key: 'triggers' },
  {
    title: '状态',
    dataIndex: 'status',
    key: 'status',
    render: (status: string) => (
      <Tag color={status === 'passing' ? 'green' : status === 'failing' ? 'red' : 'default'}>
        {status || '-'}
      </Tag>
    ),
  },
  {
    title: '配置文件',
    dataIndex: 'file',
    key: 'file',
    render: (file?: string) => file || '-',
  },
];

const violationColumns: ColumnsType<QualityViolation> = [
  { title: '用例', dataIndex: 'id', key: 'id', width: 90 },
  { title: '分组', dataIndex: 'group', key: 'group' },
  { title: '失败原因', dataIndex: 'reason', key: 'reason' },
  {
    title: '指标值',
    dataIndex: 'value',
    key: 'value',
    width: 100,
    render: (v?: number | null) => (v == null ? '-' : Number(v).toFixed(3)),
  },
  {
    title: '阈值',
    dataIndex: 'threshold',
    key: 'threshold',
    width: 100,
    render: (v?: number | null) => (v == null ? '-' : Number(v).toFixed(3)),
  },
];

/** 质量门禁看板：测试 / CI / 评测门禁 / 失败分类可视化 */
export function QualityPage() {
  const [data, setData] = useState<QualitySummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    getQualitySummary()
      .then((summary) => {
        if (alive) setData(summary);
      })
      .catch((err: unknown) => {
        if (alive) setError(err instanceof Error ? err.message : '加载质量门禁数据失败');
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, []);

  if (loading) {
    return (
      <Card className="enterprise-card">
        <Spin />
      </Card>
    );
  }

  if (error || !data) {
    return (
      <Alert
        type="error"
        showIcon
        message="质量门禁数据加载失败"
        description={error || '暂无数据'}
      />
    );
  }

  const { tests, ci, evalGate, failureTaxonomy } = data;
  const gatePassed = evalGate.passed === true;
  const gateLabel = !evalGate.available
    ? '无数据'
    : gatePassed
      ? '通过'
      : '未通过';
  const gateColor = !evalGate.available ? 'default' : gatePassed ? 'green' : 'red';

  const failureOption: EChartsOption = {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    grid: { left: 16, right: 24, top: 24, bottom: 40, containLabel: true },
    xAxis: {
      type: 'category',
      data: failureTaxonomy.map((item) => item.reason),
      axisLabel: { interval: 0 },
    },
    yAxis: { type: 'value', minInterval: 1 },
    series: [
      {
        type: 'bar',
        barMaxWidth: 48,
        data: failureTaxonomy.map((item) => item.count),
        itemStyle: { color: '#ff4d4f', borderRadius: [4, 4, 0, 0] },
      },
    ],
  };

  const gaugeOption: EChartsOption = {
    series: [
      {
        type: 'gauge',
        min: 0,
        max: 100,
        progress: { show: true, width: 14 },
        axisLine: { lineStyle: { width: 14 } },
        axisLabel: { formatter: '{value}' },
        detail: { formatter: '{value}%', fontSize: 22 },
        data: [{ value: pct(evalGate.score) }],
      },
    ],
  };

  const kpis = [
    {
      title: '测试通过率',
      value: pct(tests.passRate),
      suffix: '%',
      icon: <CheckCircleOutlined style={{ color: '#52c41a' }} />,
    },
    {
      title: '评测门禁状态',
      value: gateLabel,
      icon: gatePassed ? (
        <CheckCircleOutlined style={{ color: '#52c41a' }} />
      ) : (
        <CloseCircleOutlined style={{ color: '#ff4d4f' }} />
      ),
    },
    {
      title: 'CI 流水线数',
      value: ci.length,
      icon: <ApiOutlined style={{ color: '#1677ff' }} />,
    },
    {
      title: '失败用例数',
      value: tests.failed,
      icon: <BugOutlined style={{ color: '#fa8c16' }} />,
    },
  ];

  return (
    <div>
      <div style={{ marginBottom: 12 }}>
        <span className="page-hero-title">
          <DashboardOutlined /> 质量门禁看板
        </span>
      </div>

      <Row gutter={[16, 16]}>
        {kpis.map((kpi) => (
          <Col xs={12} sm={12} lg={6} key={kpi.title}>
            <Card className="enterprise-card">
              <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                <div>
                  <div className="stat-label">{kpi.title}</div>
                  <Statistic value={kpi.value} suffix={kpi.suffix} valueStyle={{ fontSize: 24 }} />
                </div>
                <div style={{ fontSize: 28 }}>{kpi.icon}</div>
              </div>
            </Card>
          </Col>
        ))}
      </Row>

      <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
        <Col xs={24} lg={14}>
          <Card title="失败分类" className="enterprise-card">
            {failureTaxonomy.length ? (
              <ReactECharts option={failureOption} style={{ height: 280 }} />
            ) : (
              <Empty description="暂无失败用例" />
            )}
          </Card>
        </Col>
        <Col xs={24} lg={10}>
          <Card title="评测门禁得分" className="enterprise-card">
            {evalGate.available ? (
              <ReactECharts option={gaugeOption} style={{ height: 280 }} />
            ) : (
              <Empty description="暂无评测报告" />
            )}
          </Card>
        </Col>
      </Row>

      <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
        <Col xs={24} lg={10}>
          <Card title="测试通过率" className="enterprise-card">
            <Progress
              type="dashboard"
              percent={pct(tests.passRate)}
              strokeColor={{ '0%': '#ff4d4f', '60%': '#faad14', '100%': '#52c41a' }}
            />
            <div style={{ textAlign: 'center', color: '#8c8c8c' }}>
              {tests.passed}/{tests.total} 通过（{tests.note || '以 CI 为准'}）
            </div>
          </Card>
        </Col>
        <Col xs={24} lg={14}>
          <Card
            title="CI 流水线状态"
            className="enterprise-card"
            extra={<Tag color={gateColor}>门禁 {gateLabel}</Tag>}
          >
            <Table<QualityCi>
              rowKey="name"
              size="small"
              pagination={false}
              dataSource={ci}
              columns={ciColumns}
              locale={{ emptyText: <Empty description="暂无流水线" /> }}
            />
          </Card>
        </Col>
      </Row>

      <Card
        title="门禁违规项"
        className="enterprise-card"
        style={{ marginTop: 16 }}
        extra={
          evalGate.runId ? (
            <Tag>
              {evalGate.datasetId || 'eval'} · {evalGate.runId}
            </Tag>
          ) : null
        }
      >
        <Table<QualityViolation>
          rowKey={(row) => `${row.id ?? ''}-${row.reason ?? ''}`}
          size="small"
          pagination={false}
          dataSource={evalGate.violations}
          columns={violationColumns}
          locale={{ emptyText: <Empty description="暂无违规项（门禁通过）" /> }}
        />
      </Card>
    </div>
  );
}

export default QualityPage;