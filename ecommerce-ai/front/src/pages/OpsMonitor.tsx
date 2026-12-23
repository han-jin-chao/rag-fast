import { useEffect, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Col,
  Descriptions,
  Empty,
  List,
  Row,
  Space,
  Table,
  Tag,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { ReloadOutlined } from '@ant-design/icons';
import { mcpApi, opsApi } from '../api';
import type { HealthStatus, IngestStatus, McpStatus, McpTool } from '../api/types';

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
  { title: '详情', dataIndex: 'detail', key: 'detail', ellipsis: true },
];

/** 运维监控：健康检查 / 组件状态 / 入库进度 / MCP，每 3s 轮询 */
export default function OpsMonitor() {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [ingest, setIngest] = useState<IngestStatus | null>(null);
  const [overview, setOverview] = useState<Record<string, unknown> | null>(null);
  const [mcp, setMcp] = useState<McpStatus | null>(null);
  const [tools, setTools] = useState<McpTool[]>([]);
  const [loading, setLoading] = useState(false);

  const load = async (manual = false) => {
    if (manual) setLoading(true);
    const [h, ing, ov, ms, tl] = await Promise.allSettled([
      opsApi.health(),
      opsApi.ingestProgress(),
      opsApi.overview(),
      mcpApi.status(),
      mcpApi.tools(),
    ]);
    if (h.status === 'fulfilled') setHealth(h.value);
    if (ing.status === 'fulfilled') setIngest(ing.value);
    if (ov.status === 'fulfilled') setOverview(ov.value as Record<string, unknown>);
    if (ms.status === 'fulfilled') setMcp(ms.value);
    if (tl.status === 'fulfilled') setTools(tl.value);
    if (manual) setLoading(false);
  };

  useEffect(() => {
    load();
    const timer = window.setInterval(() => load(), 3000);
    return () => window.clearInterval(timer);
  }, []);

  return (
    <div>
      <div style={{ marginBottom: 12, display: 'flex', justifyContent: 'space-between' }}>
        <span className="page-hero-title">运维监控</span>
        <Space>
          <span style={{ color: '#8c8c8c', fontSize: 12 }}>每 3 秒自动刷新</span>
          <Button icon={<ReloadOutlined />} loading={loading} onClick={() => load(true)}>
            立即刷新
          </Button>
        </Space>
      </div>

      {health?.alerts?.length ? (
        <Alert
          type="warning"
          showIcon
          message={health.alerts.join('；')}
          style={{ marginBottom: 12 }}
        />
      ) : null}

      <Row gutter={[16, 16]}>
        <Col xs={24} lg={12}>
          <Card className="enterprise-card" title="平台健康">
            <Space align="center" size={12}>
              <Tag
                color={health?.status === 'UP' ? 'green' : health?.status ? 'red' : 'default'}
                style={{ fontSize: 16, padding: '4px 12px' }}
              >
                {health?.status || '未知'}
              </Tag>
              <span className="stat-sub">
                {health?.checkedAt ? `检查时间 ${health.checkedAt}` : '等待首次检查'}
              </span>
            </Space>
            <div style={{ marginTop: 12 }}>
              <Table<ComponentRow>
                rowKey={(r) => r.name}
                size="small"
                pagination={false}
                dataSource={health?.components ?? []}
                columns={componentColumns}
                locale={{ emptyText: <Empty description="暂无组件状态" /> }}
              />
            </div>
          </Card>
        </Col>
        <Col xs={24} lg={12}>
          <Card className="enterprise-card" title="入库进度">
            <Space align="center" size={12}>
              <Tag color={ingest?.running ? 'processing' : 'default'}>
                {ingest?.running ? '入库中' : '空闲'}
              </Tag>
              <span className="stat-sub">{ingest?.lastTime ? `上次 ${ingest.lastTime}` : '暂无记录'}</span>
            </Space>
            <pre
              style={{
                marginTop: 12,
                maxHeight: 200,
                overflow: 'auto',
                background: '#fafafa',
                padding: 12,
                borderRadius: 8,
                fontSize: 12,
              }}
            >
              {ingest?.lastResult ? JSON.stringify(ingest.lastResult, null, 2) : '暂无入库结果'}
            </pre>
          </Card>
          <Card className="enterprise-card" title="MCP 状态" style={{ marginTop: 16 }}>
            <Descriptions column={1} size="small">
              <Descriptions.Item label="连接状态">
                {mcp ? (
                  <Tag color={mcp.connected ? 'green' : 'red'}>
                    {mcp.connected ? '已连接' : '未连接'}
                  </Tag>
                ) : (
                  '-'
                )}
              </Descriptions.Item>
              <Descriptions.Item label="传输方式">{mcp?.transport || '-'}</Descriptions.Item>
              <Descriptions.Item label="服务">{mcp?.server || '-'}</Descriptions.Item>
              <Descriptions.Item label="工具数">{tools.length}</Descriptions.Item>
              {mcp?.lastError ? (
                <Descriptions.Item label="最近错误">
                  <span style={{ color: '#cf1322' }}>{mcp.lastError}</span>
                </Descriptions.Item>
              ) : null}
            </Descriptions>
          </Card>
        </Col>
      </Row>

      <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
        <Col xs={24} lg={14}>
          <Card title="MCP 工具列表" className="enterprise-card">
            <List
              dataSource={tools}
              locale={{ emptyText: <Empty description="暂无 MCP 工具" /> }}
              renderItem={(t) => (
                <List.Item>
                  <List.Item.Meta title={t.name} description={t.description || '暂无描述'} />
                </List.Item>
              )}
            />
          </Card>
        </Col>
        <Col xs={24} lg={10}>
          <Card title="运维概览" className="enterprise-card">
            {overview && Object.keys(overview).length ? (
              <Descriptions column={1} size="small" bordered>
                {Object.entries(overview).map(([k, v]) => (
                  <Descriptions.Item label={k} key={k}>
                    {typeof v === 'object' && v !== null ? JSON.stringify(v) : String(v ?? '-')}
                  </Descriptions.Item>
                ))}
              </Descriptions>
            ) : (
              <Empty description="暂无概览数据" />
            )}
          </Card>
        </Col>
      </Row>
    </div>
  );
}
