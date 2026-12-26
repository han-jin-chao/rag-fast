import { useEffect, useMemo, useState } from 'react';
import { Alert, Button } from 'antd';
import { ReloadOutlined } from '@ant-design/icons';
import { getRecentTraces } from '../../api/traceViz';
import type { TraceRecentResult } from '../../api/traceViz';
import { EmptyState, PageContainer, SectionCard, StatCard, StatusTag } from '../../components/ui';
import { formatDateTime, formatDecimal, formatDuration, formatNumber } from '../../lib/format';
import { useAsync } from '../../lib/useAsync';
import { buildSpanGroups, computeTraceKpi } from './TracePage';
import styles from './TraceMobile.module.css';

/**
 * Agent 调用轨迹（移动端）：指标卡堆叠、轨迹列表改卡片、调用树改分步时间线。
 * 触控目标 ≥44px，无横向滚动；业务口径与桌面页共用 computeTraceKpi / buildSpanGroups。
 */
export default function TraceMobile() {
  const { data, loading, error, reload } = useAsync<TraceRecentResult>(() => getRecentTraces(20));
  const [selected, setSelected] = useState(0);

  const traces = data?.traces ?? [];
  const sample = !!data?.sample;
  const current = traces[selected];

  useEffect(() => {
    setSelected(0);
  }, [data]);

  const kpi = useMemo(() => computeTraceKpi(traces), [traces]);
  const groups = useMemo(() => buildSpanGroups(current), [current]);

  return (
    <PageContainer
      title="Agent 调用轨迹"
      description="最近 Agent 调用的耗时、token 与工具调用状态。"
      extra={
        <Button
          className={styles.refreshBtn}
          icon={<ReloadOutlined />}
          loading={loading}
          onClick={reload}
        >
          刷新
        </Button>
      }
    >
      <div className={styles.page}>
        {sample ? (
          <Alert
            type="info"
            showIcon
            message="当前为评测 run 生成的样例轨迹，接入真实埋点后展示真实调用数据。"
          />
        ) : null}
        {error ? (
          <Alert type="error" showIcon message="轨迹加载失败" description={error.message} />
        ) : null}

        <div className={styles.kpiStack}>
          <StatCard
            label="平均耗时"
            value={formatNumber(kpi.avgDur)}
            unit="ms"
            footer="最近轨迹的平均整轮耗时"
            loading={loading}
          />
          <StatCard
            label="工具调用成功率"
            value={formatDecimal(kpi.toolRate, 1)}
            unit="%"
            footer="tool 步骤的成功占比"
            loading={loading}
          />
          <StatCard
            label="平均 Token"
            value={formatNumber(kpi.avgTokens)}
            footer="model 步骤的平均 token"
            loading={loading}
          />
        </div>

        <SectionCard title="调用列表" description="点击任一轨迹查看分步时间线">
          {traces.length === 0 ? (
            <EmptyState
              title="暂无轨迹数据"
              description="触发一次智能问答后，这里会展示最近的调用轨迹。"
            />
          ) : (
            <div className={styles.traceList}>
              {traces.map((t, i) => {
                const active = i === selected;
                const label = `${
                  t.startedAt ? formatDateTime(t.startedAt) : `轨迹 ${i + 1}`
                } · ${formatDuration(t.durationMs)}`;
                return (
                  <button
                    key={`${t.runId || 'trace'}-${i}`}
                    type="button"
                    className={[styles.traceCard, active ? styles.traceCardActive : '']
                      .filter(Boolean)
                      .join(' ')}
                    aria-pressed={active}
                    onClick={() => setSelected(i)}
                  >
                    <span className={styles.traceMeta}>{label}</span>
                    <span className={styles.traceQuestion}>{t.question}</span>
                  </button>
                );
              })}
            </div>
          )}
        </SectionCard>

        <SectionCard title="分步时间线">
          {!current ? (
            <EmptyState title="暂无轨迹数据" />
          ) : groups.length === 0 ? (
            <EmptyState title="该轨迹没有子步骤" />
          ) : (
            <div className={styles.timeline}>
              {groups.map((group) => (
                <div key={group.key} className={styles.timelineItem}>
                  <span className={styles.timelineDot} />
                  <div className={styles.timelineBody}>
                    <div className={styles.spanName}>{group.spanName}</div>
                    {group.rows.length === 0 ? (
                      <div className={styles.stepEmpty}>无子步骤</div>
                    ) : (
                      group.rows.map((row) => (
                        <div key={row.key} className={styles.stepRow}>
                          <div className={styles.stepHead}>
                            <StatusTag tone={row.kind === 'tool' ? 'warning' : 'info'} dot={false}>
                              {row.kind}
                            </StatusTag>
                            <span className={styles.stepStat}>
                              {row.step} · {formatDuration(row.latency)}
                            </span>
                            {row.tokens != null ? (
                              <span className={styles.stepStat}>{formatNumber(row.tokens)} tok</span>
                            ) : null}
                            {row.ok === undefined ? null : (
                              <StatusTag tone={row.ok ? 'success' : 'error'}>
                                {row.ok ? '成功' : '失败'}
                              </StatusTag>
                            )}
                          </div>
                          {row.tool !== '-' ? (
                            <div className={styles.stepTool}>tool: {row.tool}</div>
                          ) : null}
                        </div>
                      ))
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </SectionCard>
      </div>
    </PageContainer>
  );
}
