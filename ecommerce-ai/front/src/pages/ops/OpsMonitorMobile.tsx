import { Alert, Button, Descriptions } from 'antd';
import { ReloadOutlined } from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import {
  ChartCard,
  DataTable,
  EmptyState,
  PageContainer,
  SectionCard,
  StatCard,
  StatusTag,
} from '../../components/ui';
import { formatNumber, formatPercent } from '../../lib/format';
import {
  buildErrorRateOption,
  buildLatencyOption,
  buildLlmOption,
  buildToolOption,
  componentColumns,
  deriveAiMetricViews,
  fmtMs,
  healthTone,
  useAiMetrics,
  useOpsMonitorData,
} from './OpsMonitorPage';
import type { ComponentRow } from './OpsMonitorPage';
import styles from './OpsMonitorMobile.module.css';

/** 移动端图表高度：单列布局下压缩到 240，避免首屏被图表占满 */
const CHART_HEIGHT = 240;

/**
 * 运维监控（移动端）。
 * 与桌面端共用同一批数据 hook 与图表口径，差异只在：
 * 区块纵向单列堆叠、指标卡纵向堆叠、触控目标抬高到 44px、图表单列并旋转横轴标签。
 */
export default function OpsMonitorMobile() {
  const { health, ingest, overview, mcp, tools, loading, refresh } = useOpsMonitorData();
  const summary = useAiMetrics();
  const views = deriveAiMetricViews(summary);
  const uptime = views.uptimeSeconds;

  return (
    <PageContainer
      className={styles.page}
      title="运维监控"
      description="健康探测、组件状态与 AI 指标，每 3 秒自动刷新。"
      extra={
        <Button icon={<ReloadOutlined />} loading={loading} onClick={refresh}>
          立即刷新
        </Button>
      }
    >
      <div className={styles.body}>
        {health?.alerts?.length ? (
          <Alert
            type="warning"
            showIcon
            message={health.alerts.join('；')}
            className={styles.alert}
          />
        ) : null}

        <SectionCard
          title="平台健康"
          description={health?.checkedAt ? `检查时间 ${health.checkedAt}` : '等待首次检查'}
          extra={
            <StatusTag tone={healthTone(health?.status)}>{health?.status || '未知'}</StatusTag>
          }
        >
          <DataTable<ComponentRow>
            rowKey={(r) => r.name}
            size="small"
            pagination={false}
            dataSource={health?.components ?? []}
            columns={componentColumns}
            emptyText="暂无组件状态"
          />
        </SectionCard>

        <SectionCard
          title="入库进度"
          description={ingest?.lastTime ? `上次 ${ingest.lastTime}` : '暂无记录'}
          extra={
            <StatusTag tone={ingest?.running ? 'info' : 'neutral'}>
              {ingest?.running ? '入库中' : '空闲'}
            </StatusTag>
          }
        >
          <pre className={styles.jsonBlock}>
            {ingest?.lastResult ? JSON.stringify(ingest.lastResult, null, 2) : '暂无入库结果'}
          </pre>
        </SectionCard>

        <SectionCard title="MCP 状态">
          <Descriptions column={1} size="small">
            <Descriptions.Item label="连接状态">
              {mcp ? (
                <StatusTag tone={mcp.connected ? 'success' : 'error'}>
                  {mcp.connected ? '已连接' : '未连接'}
                </StatusTag>
              ) : (
                '-'
              )}
            </Descriptions.Item>
            <Descriptions.Item label="传输方式">{mcp?.transport || '-'}</Descriptions.Item>
            <Descriptions.Item label="服务">{mcp?.server || '-'}</Descriptions.Item>
            <Descriptions.Item label="工具数">{tools.length}</Descriptions.Item>
            {mcp?.lastError ? (
              <Descriptions.Item label="最近错误">
                <span className={styles.errorText}>{mcp.lastError}</span>
              </Descriptions.Item>
            ) : null}
          </Descriptions>
        </SectionCard>

        <SectionCard title="MCP 工具">
          {tools.length ? (
            <div className={styles.list}>
              {tools.map((t) => (
                <div className={styles.listItem} key={t.name}>
                  <div className={styles.listName}>{t.name}</div>
                  <div className={styles.listDesc}>{t.description || '暂无描述'}</div>
                </div>
              ))}
            </div>
          ) : (
            <EmptyState title="暂无 MCP 工具" />
          )}
        </SectionCard>

        <SectionCard title="运维概览">
          {overview && Object.keys(overview).length ? (
            <Descriptions column={1} size="small" bordered>
              {Object.entries(overview).map(([key, value]) => (
                <Descriptions.Item label={key} key={key}>
                  <span className={styles.overviewValue}>
                    {typeof value === 'object' && value !== null
                      ? JSON.stringify(value)
                      : String(value ?? '-')}
                  </span>
                </Descriptions.Item>
              ))}
            </Descriptions>
          ) : (
            <EmptyState title="暂无概览数据" />
          )}
        </SectionCard>

        <section className={styles.metrics}>
          <div className={styles.metricsHeader}>
            <h2 className={styles.metricsTitle}>AI 指标</h2>
            <span className={styles.metricsHint}>
              每 5 秒自动刷新 · uptime {uptime != null ? `${Math.round(uptime)}s` : '-'}
            </span>
          </div>

          {/* 指标卡纵向堆叠：竖屏下横向两列会把数值挤成两行 */}
          <div className={styles.kpiGrid}>
            <StatCard label="TTFT P50" value={fmtMs(views.ttft?.p50)} />
            <StatCard label="TTFT P95" value={fmtMs(views.ttft?.p95)} />
            <StatCard label="TTFT 样本数" value={formatNumber(views.ttft?.count ?? 0)} />
            <StatCard label="请求错误率" value={formatPercent(views.errorRate, 2)} />
          </div>

          <div className={styles.chartGrid}>
            <ChartCard title="检索延迟分布" minHeight={CHART_HEIGHT}>
              {views.hasLat ? (
                <ReactECharts
                  option={buildLatencyOption(views, { compact: true })}
                  notMerge
                  style={{ height: CHART_HEIGHT }}
                />
              ) : (
                <div className={styles.chartEmpty}>
                  <EmptyState title="暂无检索延迟数据" />
                </div>
              )}
            </ChartCard>

            <ChartCard title="LLM 调用 / Token（按模型）" minHeight={CHART_HEIGHT}>
              {views.hasLlm ? (
                <ReactECharts
                  option={buildLlmOption(views, { compact: true })}
                  notMerge
                  style={{ height: CHART_HEIGHT }}
                />
              ) : (
                <div className={styles.chartEmpty}>
                  <EmptyState title="暂无 LLM 调用数据" />
                </div>
              )}
            </ChartCard>

            <ChartCard title="工具调用 / 失败" minHeight={CHART_HEIGHT}>
              {views.hasTool ? (
                <ReactECharts
                  option={buildToolOption(views, { compact: true })}
                  notMerge
                  style={{ height: CHART_HEIGHT }}
                />
              ) : (
                <div className={styles.chartEmpty}>
                  <EmptyState title="暂无工具调用数据" />
                </div>
              )}
            </ChartCard>

            <ChartCard title="请求错误率" minHeight={CHART_HEIGHT}>
              <ReactECharts
                option={buildErrorRateOption(views.errorRate)}
                notMerge
                style={{ height: CHART_HEIGHT }}
              />
              <div className={styles.gaugeFooter}>
                请求 {views.req?.total ?? 0} · 错误 {views.req?.errors ?? 0}
              </div>
            </ChartCard>
          </div>
        </section>
      </div>
    </PageContainer>
  );
}
