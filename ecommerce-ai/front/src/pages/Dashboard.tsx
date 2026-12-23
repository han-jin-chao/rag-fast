import { useEffect, useState } from 'react';
import {
  Alert,
  Card,
  Col,
  Empty,
  List,
  Row,
  Space,
  Spin,
  Table,
  Tag,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import {
  AuditOutlined,
  FileOutlined,
  MessageOutlined,
  RobotOutlined,
  TeamOutlined,
  ThunderboltOutlined,
} from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import { mcpApi, opsApi, statsApi, tokenApi } from '../api';
import type { HealthStatus, McpTool, TokenDailyPoint } from '../api/types';

type ComponentRow = NonNullable<HealthStatus['components']>[number];

const componentColumns: ColumnsType<ComponentRow> = [
  { title: '组件', dataIndex: 'name', key: 'name' },
  {
    title: '状态',
    dataIndex: 'status',
    key: 'status',
    render: (s: string) => (
      <Tag color={s === 'UP' || s === 'OK' ? 'green' : s === 'DOWN' ? 'red' : 'orange'}>
        {s || '-'}
      </Tag>
    ),
  },
  {
    title: '延迟(ms)',
    dataIndex: 'latencyMs',
    key: 'latencyMs',
    render: (v: number | null) => (v == null ? '-' : v),
  },
  { title: '详情', dataIndex: 'detail', key: 'detail' },
];

function num(v: unknown): number {
  const n = Number(v);
  return Number.isFinite(n) ? n : 0;
}

/** 仪表盘：平台 KPI + Token 趋势 + 运行状态 + MCP 工具 */
export default function Dashboard() {
  const [stats, setStats] = useState<Record<string, unknown>>({});
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [tools, setTools] = useState<McpTool[]>([]);
  const [mcpStatus, setMcpStatus] = useState<Record<string, unknown> | null>(null);
  const [daily, setDaily] = useState<TokenDailyPoint[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.allSettled([
      statsApi.overview(),
      opsApi.health(),
      mcpApi.tools(),
      mcpApi.status(),
      tokenApi.daily({}),
    ]).then(([s, h, t, m, d]) => {
      if (s.status === 'fulfilled') setStats(s.value as Record<string, unknown>);
      if (h.status === 'fulfilled') setHealth(h.value);
      if (t.status === 'fulfilled') setTools(t.value);
      if (m.status === 'fulfilled') setMcpStatus(m.value as unknown as Record<string, unknown>);
      if (d.status === 'fulfilled') setDaily(d.value);
      setLoading(false);
    });
  }, []);

  const kpis = [
    {
      title: '用户数',
      value: num(stats.users ?? stats.userCount),
      icon: <TeamOutlined style={{ color: '#1677ff' }} />,
    },
    {
      title: '会话数',
      value: num(stats.conversations ?? stats.conversationCount),
      icon: <MessageOutlined style={{ color: '#13c2c2' }} />,
    },
    {
      title: '文件数',
      value: num(stats.files ?? stats.fileCount),
      icon: <FileOutlined style={{ color: '#722ed1' }} />,
    },
    {
      title: 'Agent 运行数',
      value: num(stats.agentRuns ?? stats.agentRunCount),
      icon: <RobotOutlined style={{ color: '#eb2f96' }} />,
    },
    {
      title: '待审核',
      value: num(stats.pending ?? stats.pendingFiles),
      icon: <AuditOutlined style={{ color: '#fa8c16' }} />,
    },
    {
      title: '今日 Token',
      value: num(stats.todayTokens ?? stats.todayToken),
      icon: <ThunderboltOutlined style={{ color: '#fadb14' }} />,
    },
  ];

  const trendOption = {
    tooltip: { trigger: 'axis' },
    legend: { data: ['Token', '调用次数'] },
    grid: { left: 48, right: 24, top: 32, bottom: 28 },
    xAxis: { type: 'category', data: daily.map((d) => d.day) },
    yAxis: [{ type: 'value', name: 'Token' }, { type: 'value', name: '次数' }],
    series: [
      {
        name: 'Token',
        type: 'line' as const,
        smooth: true,
        areaStyle: { opacity: 0.15 },
        data: daily.map((d) => d.tokens),
      },
      {
        name: '调用次数',
        type: 'bar' as const,
        yAxisIndex: 1,
        data: daily.map((d) => d.calls),
      },
    ],
  } as EChartsOption;

  return (
    <div>
      <div style={{ marginBottom: 12 }}>
        <span className="page-hero-title">仪表盘</span>
      </div>
      {loading ? (
        <Card className="enterprise-card">
          <Spin />
        </Card>
      ) : (
        <>
          <Row gutter={[16, 16]}>
            {kpis.map((k) => (
              <Col xs={12} sm={8} lg={4} key={k.title}>
                <Card className="enterprise-card">
                  <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                    <div>
                      <div className="stat-label">{k.title}</div>
                      <div className="stat-value">{k.value.toLocaleString()}</div>
                    </div>
                    <div style={{ fontSize: 28 }}>{k.icon}</div>
                  </div>
                </Card>
              </Col>
            ))}
          </Row>

          <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
            <Col xs={24} lg={14}>
              <Card title="Token 用量趋势" className="enterprise-card">
                {daily.length ? (
                  <ReactECharts option={trendOption} style={{ height: 300 }} />
                ) : (
                  <Empty description="暂无用量数据" />
                )}
              </Card>
            </Col>
            <Col xs={24} lg={10}>
              <Card
                title="平台运行状态"
                className="enterprise-card"
                extra={
                  health?.status ? (
                    <Tag color={health.status === 'UP' ? 'green' : 'red'}>{health.status}</Tag>
                  ) : null
                }
              >
                {health?.alerts?.length ? (
                  <Alert
                    type="warning"
                    showIcon
                    message={health.alerts.join('；')}
                    style={{ marginBottom: 12 }}
                  />
                ) : null}
                <Table<ComponentRow>
                  rowKey={(r) => r.name}
                  size="small"
                  pagination={false}
                  dataSource={health?.components ?? []}
                  columns={componentColumns}
                  locale={{ emptyText: <Empty description="暂无组件状态" /> }}
                />
              </Card>
            </Col>
          </Row>

          <Card title="MCP 工具" className="enterprise-card" style={{ marginTop: 16 }}>
            <List
              dataSource={tools}
              locale={{ emptyText: <Empty description="暂无 MCP 工具" /> }}
              renderItem={(t) => (
                <List.Item>
                  <List.Item.Meta
                    title={
                      <Space>
                        <span>{t.name}</span>
                        {/* MCP 连接状态 */}
                        {mcpStatus?.connected ? (
                          <Tag color="green">已连接</Tag>
                        ) : (
                          <Tag color="default">未连接</Tag>
                        )}
                      </Space>
                    }
                    description={t.description || '暂无描述'}
                  />
                </List.Item>
              )}
            />
          </Card>
        </>
      )}
    </div>
  );
}
