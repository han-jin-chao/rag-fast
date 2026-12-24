import { useEffect, useMemo, useState } from 'react';
import {
  Badge,
  Button,
  Card,
  Col,
  Divider,
  Empty,
  Progress,
  Row,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { ReloadOutlined } from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import {
  getQualitySummary,
  type QualityCi,
  type QualityGateViolation,
  type QualitySummary,
} from '../api/qualityViz';

const PRIMARY = '#1677ff';
const DANGER = '#ff4d4f';
const SUCCESS = '#52c41a';

/** 质量门禁可视化：单测 / CI / 评测门禁 / 失败分类一屏总览 */
export default function QualityPage() {
  const [data, setData] = useState<QualitySummary | null>(null);
  const [loading, setLoading] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      setData(await getQualitySummary());
    } catch {
      // 请求异常由拦截器/调用方兜底，这里保持上次数据
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const tests = data?.tests;
  const gate = data?.evalGate;
  const ci = data?.ci ?? [];
  const taxonomy = data?.failureTaxonomy ?? [];

  /** 失败用例数：按失败分类聚合结果求和（复合原因会拆分计数） */
  const failedCases = useMemo(
    () => taxonomy.reduce((sum, item) => sum + item.count, 0),
    [taxonomy],
  );

  const passRatePct = tests ? Math.round(tests.passRate * 100) : 0;
  const gateScore = gate?.score ?? null;
  const gatePassed = Boolean(gate?.passed);

  /** 失败分类柱状图 */
  const failureOption = useMemo(
    () => ({
      tooltip: { trigger: 'axis' as const },
      grid: { left: 48, right: 24, top: 24, bottom: 32 },
      xAxis: {
        type: 'category' as const,
        data: taxonomy.map((i) => i.reason),
        axisLabel: { interval: 0, fontSize: 11 },
      },
      yAxis: { type: 'value' as const, minInterval: 1, name: '条' },
      series: [
        {
          type: 'bar' as const,
          barMaxWidth: 48,
          itemStyle: { color: DANGER, borderRadius: [4, 4, 0, 0] },
          label: { show: true, position: 'top' as const },
          data: taxonomy.map((i) => i.count),
        },
      ],
    }),
    [taxonomy],
  );

  /** 评测门禁得分仪表盘 */
  const gateOption = useMemo(
    () => ({
      series: [
        {
          type: 'gauge' as const,
          min: 0,
          max: 100,
          radius: '94%',
          progress: { show: true, width: 12 },
          axisLine: { lineStyle: { width: 12 } },
          axisTick: { show: false },
          splitLine: { length: 10, distance: 2 },
          axisLabel: { distance: 16, fontSize: 10 },
          pointer: { length: '56%', width: 4 },
          anchor: { show: true, size: 10 },
          title: { fontSize: 12, offsetCenter: [0, '30%'] },
          detail: {
            fontSize: 22,
            offsetCenter: [0, '64%'],
            formatter: (v: number) => `${v}%`,
          },
          data: [
            {
              value: Math.round((gateScore ?? 0) * 100),
              name: gateScore == null ? '暂无评测' : '门禁得分',
            },
          ],
        },
      ],
    }),
    [gateScore],
  );

  const ciColumns: ColumnsType<QualityCi> = [
    { title: '流水线', dataIndex: 'name', width: 140 },
    {
      title: '状态',
      dataIndex: 'status',
      width: 110,
      render: (v: string) => (
        <Badge
          status={v === 'passing' ? 'success' : v === 'failing' ? 'error' : 'processing'}
          text={v === 'passing' ? '通过' : v === 'failing' ? '失败' : v}
        />
      ),
    },
    { title: '触发条件', dataIndex: 'triggers' },
  ];

  const violationColumns: ColumnsType<QualityGateViolation> = [
    { title: '指标', dataIndex: 'metric', width: 180 },
    { title: '条件', dataIndex: 'op', width: 80 },
    { title: '阈值', dataIndex: 'threshold', width: 90 },
    {
      title: '实测值',
      dataIndex: 'actual',
      width: 100,
      render: (v: number | null) => (v == null ? '-' : Number(v).toFixed(3)),
    },
    {
      title: '权重',
      dataIndex: 'weight',
      width: 80,
      render: (v?: number) => (v == null ? '-' : v),
    },
  ];

  const maxSuite = Math.max(1, ...(tests?.suites ?? []).map((s) => s.count));

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card className="enterprise-card">
        <Space direction="vertical" size={4} style={{ width: '100%' }}>
          <div className="page-hero-title">质量门禁看板</div>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            单元测试 / CI 流水线 / 评测门禁 / 失败分类四维度质量信号总览。
          </Typography.Text>
          <div>
            <Button
              icon={<ReloadOutlined />}
              loading={loading}
              onClick={load}
              size="small"
            >
              刷新
            </Button>
          </div>
        </Space>
      </Card>

      <Row gutter={[16, 16]}>
        <Col xs={24} sm={12} lg={6}>
          <Card className="enterprise-card" size="small">
            <Statistic
              title="测试通过率"
              value={passRatePct}
              suffix="%"
              precision={0}
              valueStyle={{ color: passRatePct >= 100 ? SUCCESS : PRIMARY }}
            />
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {tests ? `${tests.passed}/${tests.total} 通过` : '暂无数据'}
            </Typography.Text>
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card className="enterprise-card" size="small">
            <Statistic
              title="评测门禁状态"
              value={gate ? (gatePassed ? '通过' : '未通过') : '—'}
              valueStyle={{ color: gatePassed ? SUCCESS : DANGER }}
            />
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              最近一次评测 run
            </Typography.Text>
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card className="enterprise-card" size="small">
            <Statistic title="CI 流水线数" value={ci.length} suffix="条" />
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              GitHub Actions
            </Typography.Text>
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card className="enterprise-card" size="small">
            <Statistic
              title="失败用例数"
              value={failedCases}
              suffix="条"
              valueStyle={{ color: failedCases > 0 ? DANGER : SUCCESS }}
            />
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              评测未通过用例
            </Typography.Text>
          </Card>
        </Col>
      </Row>

      <Row gutter={[16, 16]}>
        <Col xs={24} lg={14}>
          <Card title="失败分类" className="enterprise-card">
            {taxonomy.length === 0 ? (
              <ReactECharts
                option={{
                  title: { text: '通过 / 失败', left: 'center', top: 6, textStyle: { fontSize: 13, fontWeight: 500 } },
                  tooltip: { trigger: 'item', formatter: '{b}: {c} ({d}%)' },
                  legend: { bottom: 0 },
                  series: [
                    {
                      type: 'pie',
                      radius: ['45%', '70%'],
                      center: ['50%', '48%'],
                      avoidLabelOverlap: true,
                      itemStyle: { borderRadius: 6, borderColor: '#fff', borderWidth: 2 },
                      label: { show: true, formatter: '{b}\n{c}' },
                      data: [
                        { value: tests?.passed ?? 0, name: '通过', itemStyle: { color: SUCCESS } },
                        { value: tests?.failed ?? 0, name: '失败', itemStyle: { color: DANGER } },
                      ],
                    },
                  ],
                }}
                style={{ height: 280 }}
                notMerge
              />
            ) : (
              <ReactECharts option={failureOption} style={{ height: 280 }} notMerge />
            )}
          </Card>
        </Col>
        <Col xs={24} lg={10}>
          <Card title="评测门禁得分" className="enterprise-card">
            <ReactECharts option={gateOption} style={{ height: 280 }} notMerge />
          </Card>
        </Col>
      </Row>

      <Row gutter={[16, 16]}>
        <Col xs={24} lg={12}>
          <Card title="测试通过率" className="enterprise-card">
            <Progress
              percent={passRatePct}
              status={passRatePct >= 100 ? 'success' : 'active'}
              strokeColor={PRIMARY}
            />
            <Divider style={{ margin: '12px 0' }} />
            <Typography.Text strong>测试套件分布</Typography.Text>
            <Space direction="vertical" size={6} style={{ width: '100%', marginTop: 12 }}>
              {(tests?.suites ?? []).map((s) => (
                <div key={s.name}>
                  <Space style={{ justifyContent: 'space-between', width: '100%' }}>
                    <Typography.Text style={{ fontSize: 12 }}>{s.name}</Typography.Text>
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                      {s.count} 例
                    </Typography.Text>
                  </Space>
                  <Progress
                    percent={Math.round((s.count / maxSuite) * 100)}
                    showInfo={false}
                    size="small"
                    strokeColor={PRIMARY}
                  />
                </div>
              ))}
              {(tests?.suites ?? []).length === 0 && (
                <Typography.Text type="secondary">暂无套件数据</Typography.Text>
              )}
            </Space>
          </Card>
        </Col>
        <Col xs={24} lg={12}>
          <Card title="CI 流水线状态" className="enterprise-card">
            <Table
              rowKey="name"
              size="small"
              columns={ciColumns}
              dataSource={ci}
              pagination={false}
              locale={{ emptyText: '暂无流水线' }}
            />
          </Card>
        </Col>
      </Row>

      <Card
        title="评测门禁违规项"
        className="enterprise-card"
        extra={
          <Tag color={gatePassed ? 'green' : 'red'}>
            {gate ? (gatePassed ? '门禁通过' : `违规 ${gate.violations.length} 项`) : '无评测数据'}
          </Tag>
        }
      >
        <Table
          rowKey="metric"
          size="small"
          columns={violationColumns}
          dataSource={gate?.violations ?? []}
          pagination={false}
          locale={{ emptyText: '暂无违规项' }}
        />
      </Card>
    </Space>
  );
}