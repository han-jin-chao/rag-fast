import { useEffect, useMemo, useState } from 'react';
import {
  Button,
  Card,
  Col,
  Empty,
  Row,
  Space,
  Statistic,
  Table,
  Typography,
} from 'antd';
import { LineChartOutlined, ReloadOutlined, ThunderboltOutlined } from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import type { ColumnsType } from 'antd/es/table';
import { getBenchmarkResults } from '../api/benchmarkViz';
import type { BenchmarkResults, BenchmarkSeriesItem } from '../api/benchmarkViz';

/** 成功率（%），无请求时按 0 处理 */
function successRate(item: BenchmarkSeriesItem): number {
  if (!item.requests) return 0;
  const success = item.success ?? item.requests - (item.failed ?? 0);
  return Math.round((success / item.requests) * 1000) / 10;
}

/** 数值格式化：null 显示占位符 */
function fmtNum(v: number | null | undefined, digits = 2): string {
  return v == null ? '-' : Number(v).toFixed(digits);
}

/** 压测结果可视化：检索接口压测（fast 模式，本机实测）看板 */
export function BenchmarkPage() {
  const [data, setData] = useState<BenchmarkResults | null>(null);
  const [loading, setLoading] = useState(false);

  const load = () => {
    setLoading(true);
    getBenchmarkResults()
      .then(setData)
      .catch(() => setData(null))
      .finally(() => setLoading(false));
  };

  useEffect(load, []);

  const series = data?.series ?? [];
  const summary = data?.summary;
  const hasData = series.length > 0;

  /** QPS 随并发变化折线图 */
  const qpsOption = useMemo<EChartsOption>(
    () => ({
      tooltip: { trigger: 'axis' },
      grid: { left: 48, right: 20, top: 32, bottom: 36 },
      xAxis: {
        type: 'category',
        name: '并发',
        boundaryGap: false,
        data: series.map((s) => String(s.concurrency)),
      },
      yAxis: { type: 'value', name: 'QPS' },
      series: [
        {
          name: 'QPS',
          type: 'line',
          smooth: true,
          symbolSize: 8,
          areaStyle: {},
          data: series.map((s) => s.rps),
        },
      ],
    }),
    [series],
  );

  /** P50 / P95 / P99 随并发变化折线图 */
  const latencyOption = useMemo<EChartsOption>(
    () => ({
      tooltip: { trigger: 'axis', valueFormatter: (v) => `${v} ms` },
      legend: { data: ['P50', 'P95', 'P99'], top: 0 },
      grid: { left: 56, right: 20, top: 40, bottom: 36 },
      xAxis: {
        type: 'category',
        name: '并发',
        boundaryGap: false,
        data: series.map((s) => String(s.concurrency)),
      },
      yAxis: { type: 'value', name: 'ms' },
      series: [
        { name: 'P50', type: 'line', smooth: true, data: series.map((s) => s.p50) },
        { name: 'P95', type: 'line', smooth: true, data: series.map((s) => s.p95) },
        { name: 'P99', type: 'line', smooth: true, data: series.map((s) => s.p99) },
      ],
    }),
    [series],
  );

  /** 成功率 / 失败数柱状图（双 Y 轴） */
  const successOption = useMemo<EChartsOption>(
    () => ({
      tooltip: { trigger: 'axis' },
      legend: { data: ['成功率', '失败数'], top: 0 },
      grid: { left: 56, right: 56, top: 44, bottom: 64 },
      xAxis: {
        type: 'category',
        data: series.map((s) => s.file),
        axisLabel: { rotate: 28, fontSize: 10 },
      },
      yAxis: [
        { type: 'value', name: '成功率(%)', min: 0, max: 100 },
        { type: 'value', name: '失败数', minInterval: 1 },
      ],
      series: [
        {
          name: '成功率',
          type: 'bar',
          barMaxWidth: 40,
          itemStyle: { color: '#52c41a', borderRadius: [4, 4, 0, 0] },
          data: series.map(successRate),
        },
        {
          name: '失败数',
          type: 'bar',
          yAxisIndex: 1,
          barMaxWidth: 24,
          itemStyle: { color: '#ff4d4f', borderRadius: [4, 4, 0, 0] },
          data: series.map((s) => s.failed),
        },
      ],
    }),
    [series],
  );

  const columns: ColumnsType<BenchmarkSeriesItem> = [
    { title: '结果文件', dataIndex: 'file', ellipsis: true, width: 200 },
    { title: '并发', dataIndex: 'concurrency', width: 80 },
    { title: '请求数', dataIndex: 'requests', width: 90 },
    { title: '成功', dataIndex: 'success', width: 80, render: (v: number | null) => v ?? '-' },
    { title: '失败', dataIndex: 'failed', width: 80, render: (v: number | null) => v ?? '-' },
    {
      title: '成功率',
      key: 'rate',
      width: 100,
      render: (_, r) => `${successRate(r)}%`,
    },
    { title: 'RPS', dataIndex: 'rps', width: 90, render: (v: number | null) => fmtNum(v) },
    { title: '平均(ms)', dataIndex: 'avgMs', width: 100, render: (v: number | null) => fmtNum(v) },
    { title: 'P50(ms)', dataIndex: 'p50', width: 100, render: (v: number | null) => fmtNum(v) },
    { title: 'P95(ms)', dataIndex: 'p95', width: 100, render: (v: number | null) => fmtNum(v) },
    { title: 'P99(ms)', dataIndex: 'p99', width: 100, render: (v: number | null) => fmtNum(v) },
  ];

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      {/* 顶部说明 */}
      <Card className="enterprise-card">
        <Space direction="vertical" size={4} style={{ width: '100%' }}>
          <div className="page-hero-title">压测结果可视化</div>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            检索接口压测（fast 模式，本机实测）
          </Typography.Text>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            对 /search 检索接口施加不同并发，统计吞吐（QPS）与延迟分位（P50/P95/P99），
            用于评估知识库检索在并发场景下的性能表现。
          </Typography.Text>
        </Space>
      </Card>

      {/* KPI 卡 */}
      <Row gutter={16}>
        <Col xs={24} sm={8}>
          <Card className="enterprise-card" size="small" loading={loading}>
            <div className="stat-label">峰值 QPS</div>
            <div className="stat-value">{summary ? fmtNum(summary.maxRps) : '-'}</div>
            <div className="stat-sub">各并发档位中的最高吞吐</div>
          </Card>
        </Col>
        <Col xs={24} sm={8}>
          <Card className="enterprise-card" size="small" loading={loading}>
            <div className="stat-label">最佳 P95</div>
            <div className="stat-value">
              {summary ? `${fmtNum(summary.bestP95)} ms` : '-'}
            </div>
            <div className="stat-sub">各并发档位中的最低 P95 延迟</div>
          </Card>
        </Col>
        <Col xs={24} sm={8}>
          <Card className="enterprise-card" size="small" loading={loading}>
            <div className="stat-label">总请求数</div>
            <div className="stat-value">
              {summary ? summary.totalRequests.toLocaleString('zh-CN') : '-'}
            </div>
            <div className="stat-sub">全部压测档位累计请求</div>
          </Card>
        </Col>
      </Row>

      {/* QPS 折线图 */}
      <Card
        className="enterprise-card"
        title={
          <Space>
            <LineChartOutlined />
            <span>QPS 随并发变化</span>
          </Space>
        }
        extra={
          <Button icon={<ReloadOutlined />} onClick={load} loading={loading}>
            刷新
          </Button>
        }
      >
        {hasData ? (
          <ReactECharts option={qpsOption} style={{ height: 320 }} notMerge />
        ) : (
          <Empty description="暂无压测数据" />
        )}
      </Card>

      {/* 延迟分位折线图 */}
      <Card
        className="enterprise-card"
        title={
          <Space>
            <LineChartOutlined />
            <span>P50 / P95 / P99 随并发变化</span>
          </Space>
        }
      >
        {hasData ? (
          <ReactECharts option={latencyOption} style={{ height: 320 }} notMerge />
        ) : (
          <Empty description="暂无压测数据" />
        )}
      </Card>

      {/* 成功率 / 失败数柱状图 */}
      <Card
        className="enterprise-card"
        title={
          <Space>
            <ThunderboltOutlined />
            <span>成功率 / 失败数</span>
          </Space>
        }
      >
        {hasData ? (
          <ReactECharts option={successOption} style={{ height: 320 }} notMerge />
        ) : (
          <Empty description="暂无压测数据" />
        )}
      </Card>

      {/* 逐条结果表格 */}
      <Card className="enterprise-card" title={`逐条压测结果（${series.length}）`}>
        <Table
          rowKey="file"
          size="small"
          loading={loading}
          columns={columns}
          dataSource={series}
          pagination={false}
          scroll={{ x: 'max-content' }}
          locale={{ emptyText: <Empty description="暂无压测数据" /> }}
        />
      </Card>
    </Space>
  );
}

export default BenchmarkPage;