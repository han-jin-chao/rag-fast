import { useNavigate } from 'react-router-dom';
import type { ReactNode } from 'react';
import { Alert, Button, Progress, Statistic, Tag } from 'antd';
import type { TableProps } from 'antd';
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
  ReloadOutlined,
  RobotOutlined,
  TeamOutlined,
  ThunderboltOutlined,
  ToolOutlined,
} from '@ant-design/icons';
import {
  DataTable,
  EmptyState,
  PageContainer,
  SectionCard,
  StatCard,
  StatusTag,
} from '../../components/ui';
import type { StatusTone } from '../../components/ui';
import { statsApi } from '../../api';
import type { Stats } from '../../api/types';
import { useAsync } from '../../lib/useAsync';
import { formatDuration, formatNumber } from '../../lib/format';
import styles from './DashboardMobile.module.css';

/** 健康总览 → 语义色 + 文案 */
const HEALTH_TONE: Record<string, { tone: StatusTone; text: string }> = {
  healthy: { tone: 'success', text: '全部正常' },
  degraded: { tone: 'warning', text: '部分降级' },
  down: { tone: 'error', text: '存在故障' },
  unknown: { tone: 'neutral', text: '状态未知' },
};

type KpiTone = 'brand' | 'success' | 'warning';

interface KpiItem {
  title: string;
  value?: number;
  icon: ReactNode;
  tone: KpiTone;
  path: string;
}

const KPI_TONE_CLASS: Record<KpiTone, string> = {
  brand: styles.kpiBrand,
  success: styles.kpiSuccess,
  warning: styles.kpiWarning,
};

type HealthDetail = NonNullable<Stats['health']>;
type HealthComponent = NonNullable<HealthDetail['components']>[number];

/** 中间件健康明细列定义（移动端自动降级为卡片列表） */
const healthColumns: NonNullable<TableProps<HealthComponent>['columns']> = [
  { title: '组件', dataIndex: 'name', key: 'name' },
  {
    title: '状态',
    dataIndex: 'status',
    key: 'status',
    render: (status: string) => (
      <StatusTag
        tone={status === 'up' ? 'success' : status === 'degraded' ? 'warning' : 'error'}
      >
        {status === 'up' ? '正常' : status === 'degraded' ? '降级' : '故障'}
      </StatusTag>
    ),
  },
  {
    title: '延迟',
    dataIndex: 'latencyMs',
    key: 'latencyMs',
    render: (value: number | null) => (value == null ? '—' : formatDuration(value)),
  },
  { title: '详情', dataIndex: 'detail', key: 'detail' },
];

/** 平台总览（移动端）：单列卡片流，一屏一主题 */
export default function DashboardMobile() {
  const navigate = useNavigate();
  const { data: stats, loading, error, reload } = useAsync<Stats>(() => statsApi.get());

  const ov = stats?.overview;
  const token = ov?.token;
  const mcp = ov?.mcp;
  const health = stats?.health;
  const healthMeta = HEALTH_TONE[health?.overall ?? 'unknown'] ?? HEALTH_TONE.unknown;
  const quota = stats?.quota;
  const quotaPct =
    quota && quota.quota > 0 ? Math.min(100, Math.round((quota.used / quota.quota) * 100)) : 0;

  const kpis: KpiItem[] = [
    { title: '用户总数', value: stats?.userCount, icon: <TeamOutlined />, tone: 'brand', path: '/admin/users' },
    { title: '文件总数', value: stats?.fileCount, icon: <FileTextOutlined />, tone: 'success', path: '/admin/files' },
    { title: '会话总数', value: stats?.conversationCount, icon: <CommentOutlined />, tone: 'brand', path: '/chat' },
    { title: '待审核文件', value: stats?.pendingCount, icon: <AuditOutlined />, tone: 'warning', path: '/admin/audit' },
    { title: '知识向量块', value: ov?.documents?.chunks, icon: <DatabaseOutlined />, tone: 'brand', path: '/admin/kb' },
    { title: '今日 Token', value: token?.today, icon: <ThunderboltOutlined />, tone: 'warning', path: '/admin/token' },
    { title: 'Token 调用', value: token?.calls, icon: <ApiOutlined />, tone: 'brand', path: '/admin/token' },
    { title: '评测批次', value: ov?.eval?.runs, icon: <NodeIndexOutlined />, tone: 'brand', path: '/eval-dashboard' },
  ];

  const tools = mcp?.tools ?? [];
  const pendingDocs = ov?.documents?.pending ?? 0;

  return (
    <PageContainer
      title="平台总览"
      extra={
        <Button
          size="large"
          className={styles.refreshBtn}
          icon={<ReloadOutlined />}
          onClick={reload}
          loading={loading}
        >
          刷新
        </Button>
      }
    >
      {error ? (
        <Alert type="error" showIcon message={error.message} className={styles.alertGap} />
      ) : null}

      <div className={styles.stack}>
        {/* 平台健康 */}
        <SectionCard
          title={
            <span className={styles.titleWithIcon}>
              <DashboardOutlined />
              <span>平台运行状态</span>
            </span>
          }
        >
          <div className={styles.healthRow}>
            <StatusTag tone={healthMeta.tone}>{healthMeta.text}</StatusTag>
            {mcp ? (
              <StatusTag tone={mcp.connected ? 'success' : 'error'}>
                <CloudServerOutlined />
                {` MCP ${mcp.connected ? '已连接' : '未连接'} · 工具 ${tools.length}`}
              </StatusTag>
            ) : null}
          </div>
          <div className={styles.metaText}>检查时间：{health?.checkedAt ?? '—'}</div>
          {health?.alerts?.length ? (
            <Alert
              className={styles.alertGap}
              type="warning"
              showIcon
              message={health.alerts.join('；')}
            />
          ) : null}
        </SectionCard>

        {/* 我的配额 */}
        <SectionCard
          title={
            <span className={styles.titleWithIcon}>
              <ThunderboltOutlined />
              <span>我的 Token 配额</span>
            </span>
          }
        >
          {quota && quota.quota > 0 ? (
            <>
              <Progress
                percent={quotaPct}
                status={quotaPct >= 90 ? 'exception' : 'active'}
                format={(p) => `${p}%`}
              />
              <div className={styles.metricGrid3}>
                <Statistic title="周期配额" value={formatNumber(quota.quota)} />
                <Statistic title="已用" value={formatNumber(quota.used)} />
                <Statistic title="剩余" value={formatNumber(quota.remaining)} />
              </div>
            </>
          ) : (
            <EmptyState title="未设置配额" />
          )}
        </SectionCard>

        {/* KPI 指标：两列卡片，整卡可点 */}
        <div className={styles.kpiGrid}>
          {kpis.map((k) => (
            <StatCard
              key={k.title}
              label={k.title}
              value={formatNumber(k.value)}
              icon={<span className={KPI_TONE_CLASS[k.tone]}>{k.icon}</span>}
              loading={loading}
              onClick={() => navigate(k.path)}
            />
          ))}
        </div>

        {/* Token 消耗 */}
        <SectionCard
          title={
            <span className={styles.titleWithIcon}>
              <ThunderboltOutlined />
              <span>Token 消耗</span>
            </span>
          }
        >
          <div className={styles.metricGrid3}>
            <Statistic title="今日" value={formatNumber(token?.today)} />
            <Statistic title="近 7 天" value={formatNumber(token?.week)} />
            <Statistic title="近 30 天" value={formatNumber(token?.month)} />
          </div>
          <div className={styles.metricGrid2}>
            <Statistic title="Prompt" value={formatNumber(token?.prompt)} />
            <Statistic title="Completion" value={formatNumber(token?.completion)} />
          </div>
          <div className={styles.progressBlock}>
            <div className={styles.progressLabel}>缓存命中率</div>
            <Progress
              percent={Math.round((token?.cacheHitRate ?? 0) * 100)}
              size="small"
              status="normal"
              format={(p) => `${p}%（命中 ${formatNumber(token?.cacheHits)} 次）`}
            />
          </div>
          <Button
            size="large"
            block
            className={styles.actionBtn}
            onClick={() => navigate('/admin/token')}
          >
            Token 中台
          </Button>
        </SectionCard>

        {/* MCP 工具服务 */}
        <SectionCard
          title={
            <span className={styles.titleWithIcon}>
              <RobotOutlined />
              <span>MCP 工具服务</span>
            </span>
          }
        >
          <div className={styles.healthRow}>
            <StatusTag tone={mcp?.connected ? 'success' : 'error'}>
              {mcp?.connected ? '已连接' : '未连接'}
            </StatusTag>
          </div>
          <div className={styles.metaText}>
            {mcp?.transport ?? '—'} · {mcp?.server ?? '—'}
          </div>
          {mcp?.lastError ? (
            <Alert className={styles.alertGap} type="error" showIcon message={mcp.lastError} />
          ) : null}
          {tools.length ? (
            <div className={styles.toolList}>
              {tools.slice(0, 8).map((t) => (
                <Tag key={t} className={styles.toolTag} icon={<ToolOutlined />}>
                  {t}
                </Tag>
              ))}
              {tools.length > 8 ? (
                <Tag className={styles.toolTag}>+{tools.length - 8} 个工具</Tag>
              ) : null}
            </div>
          ) : (
            <EmptyState title="暂无可用工具" />
          )}
          <Button
            size="large"
            block
            className={styles.actionBtn}
            onClick={() => navigate('/admin/config')}
          >
            配置中心
          </Button>
        </SectionCard>

        {/* 知识资产 */}
        <SectionCard
          title={
            <span className={styles.titleWithIcon}>
              <DatabaseOutlined />
              <span>知识资产</span>
            </span>
          }
        >
          <div className={styles.metricGrid3}>
            <Statistic title="入库文件" value={formatNumber(ov?.documents?.files)} />
            <Statistic title="向量块" value={formatNumber(ov?.documents?.chunks)} />
            <Statistic
              title="待入库"
              className={pendingDocs > 0 ? styles.pendingValue : undefined}
              value={formatNumber(ov?.documents?.pending)}
            />
          </div>
          {pendingDocs > 0 ? (
            <Alert
              className={styles.alertGap}
              type="warning"
              showIcon
              message={`${pendingDocs} 个文件尚未完成向量入库`}
            />
          ) : (
            <div className={styles.alertGap}>
              <StatusTag tone="success">
                <CheckCircleOutlined />
                <span> 全部文件已完成入库</span>
              </StatusTag>
            </div>
          )}
          <Button
            size="large"
            block
            className={styles.actionBtn}
            onClick={() => navigate('/admin/kb')}
          >
            知识库管理
          </Button>
        </SectionCard>

        {/* 评测质量 */}
        <SectionCard
          title={
            <span className={styles.titleWithIcon}>
              <NodeIndexOutlined />
              <span>评测质量</span>
            </span>
          }
        >
          <div className={styles.evalStack}>
            <Statistic title="累计评测批次" value={formatNumber(ov?.eval?.runs)} />
            <div className={styles.evalGauge}>
              <Progress
                type="dashboard"
                percent={Math.round((ov?.eval?.latestPassRate ?? 0) * 100)}
                status={ov?.eval?.latestPassRate == null ? 'normal' : undefined}
              />
              <div className={styles.centerText}>最近通过率</div>
            </div>
          </div>
          <Button
            size="large"
            block
            className={styles.actionBtn}
            onClick={() => navigate('/eval-dashboard')}
          >
            评测中心
          </Button>
        </SectionCard>

        {/* 健康组件明细：移动端为卡片列表 */}
        {health?.components?.length ? (
          <SectionCard title="中间件健康明细">
            <DataTable<HealthComponent>
              rowKey="name"
              size="small"
              pagination={false}
              columns={healthColumns}
              dataSource={health.components}
            />
          </SectionCard>
        ) : null}
      </div>
    </PageContainer>
  );
}
