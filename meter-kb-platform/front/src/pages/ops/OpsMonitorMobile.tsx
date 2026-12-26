import { useEffect, useMemo, useState } from 'react';
import { Alert, Progress, Steps } from 'antd';
import ReactECharts from 'echarts-for-react';
import { opsApi } from '../../api';
import { getMetricsSummary } from '../../api/metricsViz';
import type { MetricsSummary } from '../../api/metricsViz';
import { EmptyState, PageContainer, SectionCard, StatCard, StatusTag } from '../../components/ui';
import { formatDecimal, formatNumber, formatPercent } from '../../lib/format';
import {
  OVERALL_META,
  asOpsHealth,
  asOpsOverview,
  asOpsProgress,
  buildErrorRateOption,
  buildLlmCallsOption,
  buildRetrievalOption,
  buildTokenPieOption,
  buildToolCallOption,
  statusMetaOf,
} from './OpsMonitorPage';
import type { OpsHealth, OpsOverview, OpsProgress } from './OpsMonitorPage';
import styles from './ops.module.css';

/** 运维监控（移动端）：组件改卡片列表、指标卡纵向堆叠、图表单列、无横向滚动 */
export default function OpsMonitorMobile() {
  const [health, setHealth] = useState<OpsHealth | null>(null);
  const [progress, setProgress] = useState<OpsProgress | null>(null);
  const [overview, setOverview] = useState<OpsOverview | null>(null);
  const [metrics, setMetrics] = useState<MetricsSummary | null>(null);

  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;

    const tick = async () => {
      try {
        const [h, p, o] = await Promise.all([
          opsApi.health(),
          opsApi.ingestProgress(),
          opsApi.overview(),
        ]);
        if (cancelled) return;
        setHealth(asOpsHealth(h));
        setProgress(asOpsProgress(p));
        setOverview(asOpsOverview(o));
      } catch {
        // 拦截器已提示；保留上一次成功数据，下一轮继续尝试
      }
    };

    void tick();
    timer = window.setInterval(() => {
      void tick();
    }, 3000);
    return () => {
      cancelled = true;
      if (timer) window.clearInterval(timer);
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;

    const tick = async () => {
      try {
        const data = await getMetricsSummary();
        if (cancelled) return;
        setMetrics(data);
      } catch {
        // 网络/服务不可用时静默降级，保留上一次数据，下一轮继续尝试
      }
    };

    void tick();
    timer = window.setInterval(() => {
      void tick();
    }, 5000);
    return () => {
      cancelled = true;
      if (timer) window.clearInterval(timer);
    };
  }, []);

  const overallMeta = OVERALL_META[health?.overall ?? 'healthy'] ?? OVERALL_META.healthy;

  const stageIndexMap: Record<string, number> = {
    idle: 0,
    parse: 0,
    index: 1,
    done: 2,
    error: 2,
  };
  const stage = progress?.stage ?? 'idle';
  const stepCurrent = stageIndexMap[stage] ?? 0;
  const stepStatus =
    stage === 'error' ? 'error' : stage === 'done' ? 'finish' : progress?.running ? 'process' : 'wait';
  const total = progress?.total ?? 0;
  const percent =
    progress && total > 0
      ? Math.min(Math.round(((progress.parsed ?? 0) / total) * 100), 100)
      : stage === 'done'
        ? 100
        : 0;

  const metricsList = metrics?.metrics ?? [];
  const aiAvailable = metrics?.available ?? false;
  const errorRate = metrics?.requests?.errorRate ?? 0;

  const retrievalOption = useMemo(() => buildRetrievalOption(metricsList), [metrics]);
  const llmCallsOption = useMemo(() => buildLlmCallsOption(metricsList), [metrics]);
  const tokenOption = useMemo(() => buildTokenPieOption(metricsList), [metrics]);
  const toolOption = useMemo(() => buildToolCallOption(metricsList), [metrics]);
  const errorRateOption = useMemo(() => buildErrorRateOption(errorRate), [errorRate]);

  return (
    <PageContainer
      title="运维监控"
      description={`全链路健康检查与入库进度，每 3 秒自动刷新。${
        health?.checkedAt ? `最近检查：${health.checkedAt}` : ''
      }`}
      extra={<StatusTag tone={overallMeta.tone}>{overallMeta.label}</StatusTag>}
    >
      <div className={styles.page}>
        {health?.alerts && health.alerts.length > 0 && (
          <SectionCard title="告警" description={`${health.alerts.length} 条异常`}>
            <div className={styles.alertList}>
              {health.alerts.map((a, i) => (
                <Alert key={i} type="error" showIcon message={a} />
              ))}
            </div>
          </SectionCard>
        )}

        <SectionCard title="组件健康" description="各探测项的状态、延迟与详情">
          <div className={styles.componentGrid}>
            {(health?.components ?? []).length === 0 ? (
              <EmptyState title="暂无健康数据" description="等待下一轮探测（每 3 秒）" />
            ) : (
              (health?.components ?? []).map((c) => {
                const meta = statusMetaOf(c.status);
                return (
                  <div className={`${styles.componentCard} ${meta.cardClass}`} key={c.name}>
                    <div className={styles.componentHead}>
                      <span className={styles.componentName}>{c.name}</span>
                      <StatusTag tone={meta.tone}>{meta.label}</StatusTag>
                    </div>
                    <div className={styles.componentMeta}>
                      延迟：{c.latencyMs == null ? '-' : `${formatNumber(c.latencyMs)} ms`}
                    </div>
                    <div className={styles.componentDetail} title={c.detail}>
                      {c.detail}
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </SectionCard>

        <SectionCard title="入库进度" description="解析文档 → 构建索引 → 完成">
          <Steps
            current={stepCurrent}
            status={stepStatus}
            items={[{ title: '解析文档' }, { title: '构建索引' }, { title: '完成' }]}
          />
          <div className={styles.progressHead}>
            <span>
              {progress?.stageText || '空闲'}
              {progress?.running ? '（进行中）' : ''}
            </span>
            <span className={styles.progressMeta}>
              已解析 {formatNumber(progress?.parsed ?? 0)} / {formatNumber(total)}
            </span>
          </div>
          <Progress
            className={styles.progressBar}
            percent={percent}
            status={stage === 'error' ? 'exception' : stage === 'done' ? 'success' : 'active'}
          />
          {progress?.message && <div className={styles.progressMessage}>{progress.message}</div>}
          {progress?.files && progress.files.length > 0 && (
            <div className={styles.fileTags}>
              {progress.files.map((f, i) => (
                <span className={styles.fileTag} key={i}>
                  {typeof f === 'string' ? f : f.fileName || f.name || JSON.stringify(f)}
                </span>
              ))}
            </div>
          )}
        </SectionCard>

        <SectionCard title="平台总览" description="知识库、Token 与评测批次的当前规模">
          <div className={styles.kpiGrid}>
            <StatCard label="文档文件数" value={formatNumber(overview?.documents?.files ?? 0)} />
            <StatCard label="向量块总数" value={formatNumber(overview?.documents?.chunks ?? 0)} />
            <StatCard label="今日 Token" value={formatNumber(overview?.tokens?.today ?? 0)} />
            <StatCard label="评测批次" value={formatNumber(overview?.evalRuns ?? 0)} />
          </div>
        </SectionCard>

        <SectionCard
          title="AI 指标"
          description={`每 5 秒自动刷新${
            metrics?.uptimeSeconds != null ? ` · 运行 ${Math.round(metrics.uptimeSeconds)}s` : ''
          }`}
        >
          {!aiAvailable ? (
            <EmptyState
              title={metrics ? 'Prometheus 指标不可用' : '暂无 AI 指标数据'}
              description={
                metrics ? 'prometheus_client 未安装，服务降级运行' : '等待下一轮采集（每 5 秒）'
              }
            />
          ) : (
            <>
              <div className={styles.kpiGrid}>
                <StatCard
                  label="TTFT P50"
                  value={formatDecimal(metrics?.ttft?.p50 ?? 0, 1)}
                  unit="ms"
                />
                <StatCard
                  label="TTFT P95"
                  value={formatDecimal(metrics?.ttft?.p95 ?? 0, 1)}
                  unit="ms"
                />
                <StatCard
                  label="TTFT 均值"
                  value={formatDecimal(metrics?.ttft?.avg ?? 0, 1)}
                  unit="ms"
                />
                <StatCard
                  label="请求错误率"
                  value={
                    <span className={errorRate > 0.05 ? styles.dangerText : undefined}>
                      {formatPercent(errorRate, 2)}
                    </span>
                  }
                />
              </div>

              <div className={styles.chartGrid}>
                <SectionCard title="检索延迟分布" flush>
                  <ReactECharts className={styles.chart} option={retrievalOption} notMerge />
                </SectionCard>
                <SectionCard title="LLM 调用次数（按模型）" flush>
                  <ReactECharts className={styles.chart} option={llmCallsOption} notMerge />
                </SectionCard>
                <SectionCard title="Token 消耗（按模型）" flush>
                  <ReactECharts className={styles.chart} option={tokenOption} notMerge />
                </SectionCard>
                <SectionCard title="工具调用次数 / 失败" flush>
                  <ReactECharts className={styles.chart} option={toolOption} notMerge />
                </SectionCard>
                <SectionCard title="请求错误率" flush>
                  <ReactECharts className={styles.chart} option={errorRateOption} notMerge />
                </SectionCard>
              </div>
            </>
          )}
        </SectionCard>
      </div>
    </PageContainer>
  );
}
