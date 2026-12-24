import { useEffect, useMemo, useState } from 'react';
import { Button, Card, Col, Empty, Row, Spin, Statistic, Table, Tag } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { ReloadOutlined } from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import { getBenchmarkResults } from '../api/benchmarkViz';
import type { BenchmarkResults, BenchmarkSeriesItem } from '../api/benchmarkViz';

const columns: ColumnsType<BenchmarkSeriesItem> = [
  { title: '结果文件', dataIndex: 'file', key: 'file' },
  { title: '并发', dataIndex: 'concurrency', key: 'concurrency' },
  { title: '请求数', dataIndex: 'requests', key: 'requests' },
  { title: '成功', dataIndex: 'success', key: 'success' },
  {
    title: '失败',
    dataIndex: 'failed',
    key: 'failed',
    render: (v: number) => (v > 0 ? <Tag color="red">{v}</Tag> : <Tag color="green">0</Tag>),
  },
  { title: 'QPS', dataIndex: 'rps', key: 'rps' },
  { title: '平均(ms)', dataIndex: 'avgMs', key: 'avgMs' },
  { title: 'P50(ms)', dataIndex: 'p50', key: 'p50' },
  { title: 'P95(ms)', dataIndex: 'p95', key: 'p95' },
  { title: 'P99(ms)', dataIndex: 'p99', key: 'p99' },
];

/** 压测结果可视化：商品查询接口（纯内存）本机实测看板 */
export function BenchmarkPage() {
  const [data, setData] = useState<BenchmarkResults | null>(null);
  const [loading, setLoading] = useState(true);

  const load = async () => {
    setLoading(true);
    try {
      const res = await getBenchmarkResults();
      setData(res);
    } catch {
      setData(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const series = data?.series ?? [];
  const summary = data?.summary;
  const scaling = data?.scaling ?? [];

  // 商品查询接口并发梯度：取 POST 成功样本，同并发保留请求数最大者（稳态）
  const gradient = useMemo(() => {
    const product = series.filter((s) => s.file.startsWith('product') && s.failed === 0);
    const byConcurrency = new Map<number, BenchmarkSeriesItem>();
    product.forEach((s) => {
      const prev = byConcurrency.get(s.concurrency);
      if (!prev || s.requests > prev.requests) byConcurrency.set(s.concurrency, s);
    });
    return [...byConcurrency.values()].sort((a, b) => a.concurrency - b.concurrency);
  }, [series]);

  const qpsOption: EChartsOption = {
    tooltip: { trigger: 'axis' },
    grid: { left: 56, right: 24, top: 32, bottom: 32 },
    xAxis: { type: 'category', name: '并发', data: gradient.map((g) => g.concurrency) },
    yAxis: { type: 'value', name: 'QPS' },
    series: [
      {
        name: 'QPS',
        type: 'line',
        smooth: true,
        symbolSize: 8,
        areaStyle: { opacity: 0.15 },
        data: gradient.map((g) => g.rps),
      },
    ],
  };

  const latencyOption: EChartsOption = {
    tooltip: { trigger: 'axis' },
    legend: { data: ['P50', 'P95', 'P99'] },
    grid: { left: 56, right: 24, top: 40, bottom: 32 },
    xAxis: { type: 'category', name: '并发', data: gradient.map((g) => g.concurrency) },
    yAxis: { type: 'value', name: 'ms' },
    series: [
      { name: 'P50', type: 'line', smooth: true, data: gradient.map((g) => g.p50) },
      { name: 'P95', type: 'line', smooth: true, data: gradient.map((g) => g.p95) },
      { name: 'P99', type: 'line', smooth: true, data: gradient.map((g) => g.p99) },
    ],
  };

  const successRateOption: EChartsOption = {
    tooltip: { trigger: 'axis' },
    legend: { data: ['成功率(%)', '失败数'] },
    grid: { left: 56, right: 56, top: 40, bottom: 64 },
    xAxis: {
      type: 'category',
      data: series.map((s) => s.file),
      axisLabel: { rotate: 40, fontSize: 11 },
    },
    yAxis: [
      { type: 'value', name: '成功率%', min: 0, max: 100 },
      { type: 'value', name: '失败数' },
    ],
    series: [
      {
        name: '成功率(%)',
        type: 'bar',
        data: series.map((s) =>
          Number(((s.success / (s.requests || 1)) * 100).toFixed(1)),
        ),
      },
      { name: '失败数', type: 'bar', yAxisIndex: 1, data: series.map((s) => s.failed) },
    ],
  };

  const scalingOption: EChartsOption = {
    tooltip: { trigger: 'axis' },
    grid: { left: 56, right: 24, top: 32, bottom: 32 },
    xAxis: { type: 'category', name: '客户端进程数', data: scaling.map((s) => s.processes) },
    yAxis: { type: 'value', name: '聚合 QPS' },
    series: [
      {
        name: '聚合 QPS',
        type: 'line',
        smooth: true,
        symbolSize: 8,
        areaStyle: { opacity: 0.15 },
        data: scaling.map((s) => s.rps),
      },
    ],
  };

  return (
    <div>
      <div style={{ marginBottom: 12, display: 'flex', justifyContent: 'space-between' }}>
        <div>
          <span className="page-hero-title">压测结果看板</span>
          <div className="stat-sub" style={{ marginTop: 4 }}>
            商品查询接口压测（纯内存，本机实测）
          </div>
        </div>
        <Button icon={<ReloadOutlined />} loading={loading} onClick={load}>
          刷新
        </Button>
      </div>

      {loading ? (
        <Card className="enterprise-card">
          <Spin />
        </Card>
      ) : !data ? (
        <Card className="enterprise-card">
          <Empty description="暂无压测数据" />
        </Card>
      ) : (
        <>
          <Row gutter={[16, 16]}>
            <Col xs={24} sm={8}>
              <Card className="enterprise-card">
                <Statistic title="峰值 QPS" value={summary?.maxRps ?? 0} precision={2} />
              </Card>
            </Col>
            <Col xs={24} sm={8}>
              <Card className="enterprise-card">
                <Statistic title="最佳 P95" value={summary?.bestP95 ?? 0} precision={3} suffix="ms" />
              </Card>
            </Col>
            <Col xs={24} sm={8}>
              <Card className="enterprise-card">
                <Statistic
                  title="总请求数"
                  value={summary?.totalRequests ?? 0}
                  groupSeparator=","
                />
              </Card>
            </Col>
          </Row>

          <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
            <Col xs={24} lg={12}>
              <Card title="QPS 随并发变化" className="enterprise-card">
                {gradient.length ? (
                  <ReactECharts option={qpsOption} style={{ height: 300 }} />
                ) : (
                  <Empty description="暂无商品查询并发数据" />
                )}
              </Card>
            </Col>
            <Col xs={24} lg={12}>
              <Card title="P50 / P95 / P99 随并发变化" className="enterprise-card">
                {gradient.length ? (
                  <ReactECharts option={latencyOption} style={{ height: 300 }} />
                ) : (
                  <Empty description="暂无商品查询并发数据" />
                )}
              </Card>
            </Col>
          </Row>

          <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
            <Col xs={24} lg={14}>
              <Card title="成功率 / 失败数" className="enterprise-card">
                {series.length ? (
                  <ReactECharts option={successRateOption} style={{ height: 320 }} />
                ) : (
                  <Empty description="暂无压测结果" />
                )}
              </Card>
            </Col>
            <Col xs={24} lg={10}>
              <Card title="客户端进程数扩展（瓶颈定位）" className="enterprise-card">
                {scaling.length ? (
                  <ReactECharts option={scalingOption} style={{ height: 320 }} />
                ) : (
                  <Empty description="暂无扩展实验数据" />
                )}
              </Card>
            </Col>
          </Row>

          <Card title="逐条压测结果" className="enterprise-card" style={{ marginTop: 16 }}>
            <Table<BenchmarkSeriesItem>
              rowKey={(r) => r.file}
              size="small"
              pagination={false}
              scroll={{ x: 900 }}
              dataSource={series}
              columns={columns}
              locale={{ emptyText: <Empty description="暂无压测结果" /> }}
            />
          </Card>
        </>
      )}
    </div>
  );
}

export default BenchmarkPage;