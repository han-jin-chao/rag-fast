import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Alert,
  Button,
  Card,
  Col,
  Empty,
  Progress,
  Row,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
} from 'antd';
import {
  ApiOutlined,
  AuditOutlined,
  CheckCircleOutlined,
  CloudServerOutlined,
  CommentOutlined,
  DashboardOutlined,
  DatabaseOutlined,
  FileTextOutlined,
  NodeIndexOutlined,
  RobotOutlined,
  ThunderboltOutlined,
  ToolOutlined,
  TeamOutlined,
  WarningOutlined,
} from '@ant-design/icons';
import { statsApi } from '../api';
import type { Stats } from '../api/types';

const { Text } = Typography;

const HEALTH_META: Record<string, { color: string; text: string }> = {
  healthy: { color: 'success', text: '全部正常' },
  degraded: { color: 'warning', text: '部分降级' },
  down: { color: 'error', text: '存在故障' },
  unknown: { color: 'default', text: '状态未知' },
};

function fmt(n?: number): string {
  return (n ?? 0).toLocaleString('zh-CN');
}

/** 仪表盘：平台总览（规模 / Token / MCP / 向量 / 评测 / 健康） */
export default function DashboardPage() {
  const navigate = useNavigate();
  const [stats, setStats] = useState<Stats | null>(null);
  const [loading, setLoading] = useState(false);

  const load = () => {
    setLoading(true);
    statsApi
      .get()
      .then(setStats)
      .catch(() => setStats(null))
      .finally(() => setLoading(false));
  };
  useEffect(load, []);

  const ov = stats?.overview;
  const token = ov?.token;
  const mcp = ov?.mcp;
  const health = stats?.health;
  const healthMeta = HEALTH_META[health?.overall ?? 'unknown'];
  const quota = stats?.quota;
  const quotaPct =
    quota && quota.quota > 0
      ? Math.min(100, Math.round((quota.used / quota.quota) * 100))
      : 0;

  const kpis = [
    { title: '用户总数', value: stats?.userCount, icon: <TeamOutlined />, color: '#1677ff', path: '/admin/users' },
    { title: '文件总数', value: stats?.fileCount, icon: <FileTextOutlined />, color: '#52c41a', path: '/admin/files' },
    { title: '会话总数', value: stats?.conversationCount, icon: <CommentOutlined />, color: '#722ed1', path: '/chat' },
    { title: '待审核文件', value: stats?.pendingCount, icon: <AuditOutlined />, color: '#fa8c16', path: '/admin/audit' },
    { title: '知识向量块', value: ov?.documents?.chunks, icon: <DatabaseOutlined />, color: '#13c2c2', path: '/admin/kb' },
    { title: '今日 Token', value: token?.today, icon: <ThunderboltOutlined />, color: '#eb2f96', path: '/admin/token' },
    { title: 'Token 调用', value: token?.calls, icon: <ApiOutlined />, color: '#faad14', path: '/admin/token' },
    { title: '评测批次', value: ov?.eval?.runs, icon: <NodeIndexOutlined />, color: '#2f54eb', path: '/eval-dashboard' },
  ];

  const tools = mcp?.tools ?? [];

  return (
    <div>
      <Row gutter={[16, 16]}>
        {/* 平台健康 */}
        <Col xs={24} lg={14}>
          <Card
            title={
              <Space>
                <DashboardOutlined />
                <span>平台运行状态</span>
              </Space>
            }
            loading={loading}
            extra={
              <Button size="small" onClick={load}>
                刷新
              </Button>
            }
          >
            <Space size={16} align="center" wrap>
              <Tag color={healthMeta.color} style={{ fontSize: 14, padding: '4px 12px' }}>
                {healthMeta.text}
              </Tag>
              <Text type="secondary">
                检查时间：{health?.checkedAt ?? '—'}
              </Text>
              {mcp && (
                <Tag color={mcp.connected ? 'success' : 'error'} icon={<CloudServerOutlined />}>
                  MCP {mcp.connected ? '已连接' : '未连接'} · 工具 {tools.length}
                </Tag>
              )}
            </Space>
            {health?.alerts?.length ? (
              <Alert
                style={{ marginTop: 12 }}
                type="warning"
                showIcon
                message={health.alerts.join('；')}
              />
            ) : null}
          </Card>
        </Col>

        {/* 我的配额 */}
        <Col xs={24} lg={10}>
          <Card
            title={
              <Space>
                <ThunderboltOutlined />
                <span>我的 Token 配额</span>
              </Space>
            }
            loading={loading}
          >
            {quota && quota.quota > 0 ? (
              <>
                <Progress
                  percent={quotaPct}
                  status={quotaPct >= 90 ? 'exception' : 'active'}
                  format={(p) => `${p}%`}
                />
                <Space size={16} wrap>
                  <Statistic title="周期配额" value={fmt(quota.quota)} />
                  <Statistic title="已用" value={fmt(quota.used)} />
                  <Statistic title="剩余" value={fmt(quota.remaining)} />
                </Space>
              </>
            ) : (
              <Empty description="未设置配额" image={Empty.PRESENTED_IMAGE_SIMPLE} />
            )}
          </Card>
        </Col>
      </Row>

      {/* KPI 指标行 */}
      <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
        {kpis.map((k) => (
          <Col xs={12} sm={12} lg={6} key={k.title}>
            <Card hoverable loading={loading} onClick={() => navigate(k.path)}>
              <Statistic
                title={k.title}
                value={k.value ?? 0}
                prefix={<span style={{ color: k.color, fontSize: 20 }}>{k.icon}</span>}
              />
            </Card>
          </Col>
        ))}
      </Row>

      <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
        {/* Token 消耗 */}
        <Col xs={24} lg={12}>
          <Card
            title={
              <Space>
                <ThunderboltOutlined />
                <span>Token 消耗</span>
              </Space>
            }
            loading={loading}
            extra={<Button size="small" onClick={() => navigate('/admin/token')}>Token 中台</Button>}
          >
            <Row gutter={[16, 8]}>
              <Col span={8}>
                <Statistic title="今日" value={fmt(token?.today)} />
              </Col>
              <Col span={8}>
                <Statistic title="近 7 天" value={fmt(token?.week)} />
              </Col>
              <Col span={8}>
                <Statistic title="近 30 天" value={fmt(token?.month)} />
              </Col>
            </Row>
            <Row gutter={[16, 8]} style={{ marginTop: 12 }}>
              <Col span={12}>
                <Statistic title="Prompt" value={fmt(token?.prompt)} />
              </Col>
              <Col span={12}>
                <Statistic title="Completion" value={fmt(token?.completion)} />
              </Col>
            </Row>
            <div style={{ marginTop: 12 }}>
              <Text type="secondary">缓存命中率</Text>
              <Progress
                percent={Math.round((token?.cacheHitRate ?? 0) * 100)}
                size="small"
                status="normal"
                format={(p) => `${p}%（命中 ${fmt(token?.cacheHits)} 次）`}
              />
            </div>
          </Card>
        </Col>

        {/* MCP 工具服务 */}
        <Col xs={24} lg={12}>
          <Card
            title={
              <Space>
                <RobotOutlined />
                <span>MCP 工具服务</span>
              </Space>
            }
            loading={loading}
            extra={<Button size="small" onClick={() => navigate('/admin/config')}>配置中心</Button>}
          >
            <Space direction="vertical" style={{ width: '100%' }} size={8}>
              <div>
                <Tag color={mcp?.connected ? 'success' : 'error'}>
                  {mcp?.connected ? '已连接' : '未连接'}
                </Tag>
                <Text type="secondary" style={{ marginLeft: 8 }}>
                  {mcp?.transport ?? '—'} · {mcp?.server ?? '—'}
                </Text>
              </div>
              {mcp?.lastError ? (
                <Alert type="error" showIcon message={mcp.lastError} />
              ) : null}
              {tools.length ? (
                <div>
                  {tools.slice(0, 8).map((t) => (
                    <Tag key={t} icon={<ToolOutlined />} style={{ marginBottom: 4 }}>
                      {t}
                    </Tag>
                  ))}
                  {tools.length > 8 ? (
                    <Tag>+{tools.length - 8} 个工具</Tag>
                  ) : null}
                </div>
              ) : (
                <Empty description="暂无可用工具" image={Empty.PRESENTED_IMAGE_SIMPLE} />
              )}
            </Space>
          </Card>
        </Col>
      </Row>

      <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
        {/* 知识资产 */}
        <Col xs={24} lg={12}>
          <Card
            title={
              <Space>
                <DatabaseOutlined />
                <span>知识资产</span>
              </Space>
            }
            loading={loading}
            extra={<Button size="small" onClick={() => navigate('/admin/kb')}>知识库管理</Button>}
          >
            <Row gutter={[16, 8]}>
              <Col span={8}>
                <Statistic title="入库文件" value={fmt(ov?.documents?.files)} />
              </Col>
              <Col span={8}>
                <Statistic title="向量块" value={fmt(ov?.documents?.chunks)} />
              </Col>
              <Col span={8}>
                <Statistic
                  title="待入库"
                  value={fmt(ov?.documents?.pending)}
                  valueStyle={{ color: (ov?.documents?.pending ?? 0) > 0 ? '#fa8c16' : undefined }}
                />
              </Col>
            </Row>
            {(ov?.documents?.pending ?? 0) > 0 ? (
              <Alert
                style={{ marginTop: 12 }}
                type="warning"
                showIcon
                message={`${ov!.documents!.pending} 个文件尚未完成向量入库`}
                action={
                  <Button size="small" onClick={() => navigate('/admin/kb')}>
                    去处理
                  </Button>
                }
              />
            ) : (
              <div style={{ marginTop: 12 }}>
                <Tag color="success" icon={<CheckCircleOutlined />}>
                  全部文件已完成入库
                </Tag>
              </div>
            )}
          </Card>
        </Col>

        {/* 评测质量 */}
        <Col xs={24} lg={12}>
          <Card
            title={
              <Space>
                <NodeIndexOutlined />
                <span>评测质量</span>
              </Space>
            }
            loading={loading}
            extra={<Button size="small" onClick={() => navigate('/eval-dashboard')}>评测中心</Button>}
          >
            <Row gutter={[16, 8]} align="middle">
              <Col span={12}>
                <Statistic
                  title="累计评测批次"
                  value={fmt(ov?.eval?.runs)}
                />
              </Col>
              <Col span={12}>
                <Progress
                  type="dashboard"
                  percent={Math.round((ov?.eval?.latestPassRate ?? 0) * 100)}
                  status={ov?.eval?.latestPassRate == null ? 'normal' : undefined}
                />
                <div style={{ textAlign: 'center' }}>
                  <Text type="secondary">最近通过率</Text>
                </div>
              </Col>
            </Row>
          </Card>
        </Col>
      </Row>

      {/* 健康组件明细 */}
      {health?.components?.length ? (
        <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
          <Col span={24}>
            <Card title="中间件健康明细" loading={loading}>
              <Table
                rowKey="name"
                size="small"
                pagination={false}
                dataSource={health.components}
                columns={[
                  { title: '组件', dataIndex: 'name' },
                  {
                    title: '状态',
                    dataIndex: 'status',
                    render: (s: string) => (
                      <Tag
                        color={s === 'up' ? 'success' : s === 'degraded' ? 'warning' : 'error'}
                        icon={s === 'up' ? <CheckCircleOutlined /> : <WarningOutlined />}
                      >
                        {s === 'up' ? '正常' : s === 'degraded' ? '降级' : '故障'}
                      </Tag>
                    ),
                  },
                  {
                    title: '延迟',
                    dataIndex: 'latencyMs',
                    render: (v: number | null) => (v == null ? '—' : `${v} ms`),
                  },
                  { title: '详情', dataIndex: 'detail' },
                ]}
              />
            </Card>
          </Col>
        </Row>
      ) : null}
    </div>
  );
}
