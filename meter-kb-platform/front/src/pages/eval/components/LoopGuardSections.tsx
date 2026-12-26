import { useCallback, useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { Button, Input, Space, Tag, message } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { DeleteOutlined, PlayCircleOutlined, PlusOutlined, ReloadOutlined } from '@ant-design/icons';
import { getLoopStatus, simulateLoop } from '../../../api/guardViz';
import type {
  LoopAlert,
  LoopGuardConfig,
  LoopSignalResult,
  LoopSimStep,
  LoopStatusResponse,
} from '../../../api/guardViz';
import { DataTable, EmptyState, SectionCard, StatCard, StatusTag } from '../../../components/ui';
import type { StatusTone } from '../../../components/ui';
import { formatDateTime } from '../../../lib/format';
import styles from './LoopGuardSections.module.css';

/* ============================ 共享工具 ============================ */

/** 提取接口错误信息 */
export function errMsg(e: unknown): string {
  const err = e as {
    response?: { data?: { detail?: string; message?: string } };
    message?: string;
  };
  return err?.response?.data?.detail || err?.response?.data?.message || err?.message || '请求失败';
}

/** 解析步骤参数 JSON：空返回 null，非法返回 undefined 表示错误 */
export function parseStepArgs(text: string): Record<string, unknown> | string | null | undefined {
  const raw = (text || '').trim();
  if (!raw) return null;
  try {
    return JSON.parse(raw);
  } catch {
    return undefined;
  }
}

/** 时间戳格式化（后端给的是秒） */
export function fmtTs(ts?: number): string {
  return ts ? formatDateTime(ts * 1000) : '—';
}

/** 单步编辑模型 */
export interface StepDraft {
  key: string;
  tool: string;
  args: string;
  output: string;
}

let stepSeq = 0;
export function newStep(): StepDraft {
  stepSeq += 1;
  return { key: `s${stepSeq}`, tool: '', args: '', output: '' };
}

/** 信号严重度标签：critical → 错误色，其余 → 警告色 */
function severityTag(v?: string): ReactNode {
  if (!v) return <span className={styles.dash}>—</span>;
  const tone: StatusTone = v === 'critical' ? 'error' : 'warning';
  return <StatusTag tone={tone}>{v === 'critical' ? 'critical' : 'warn'}</StatusTag>;
}

/** 信号 kind 标签 */
function kindTag(v?: string): ReactNode {
  return v ? <Tag>{v}</Tag> : <span className={styles.dash}>—</span>;
}

/* ============================ 状态 Hook ============================ */

/** 加载循环防护状态 + 最近告警（配置与告警共用一次请求） */
export function useLoopGuardStatus() {
  const [status, setStatus] = useState<LoopStatusResponse | null>(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setStatus(await getLoopStatus());
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  return { status, loading, reload: load };
}

/* ============================ KPI ============================ */

interface KpiProps {
  config: LoopGuardConfig;
  alertCount: number;
  loading: boolean;
}

/** 顶部 KPI：关键阈值 + 最近告警数 */
export function LoopGuardKpiSection({ config, alertCount, loading }: KpiProps) {
  return (
    <div className={styles.kpiGrid}>
      <StatCard label="max_steps" value={config.max_steps ?? '—'} loading={loading} />
      <StatCard label="max_same_tool" value={config.max_same_tool ?? '—'} loading={loading} />
      <StatCard label="timeout_s" value={config.timeout_s ?? '—'} loading={loading} />
      <StatCard
        label="最近告警数"
        value={alertCount}
        footer={alertCount > 0 ? '存在待处理告警' : '暂无告警'}
        loading={loading}
      />
    </div>
  );
}

/* ============================ 阈值配置 ============================ */

interface ConfigRow {
  key: string;
  name: string;
  field: string;
  value: unknown;
}

const configColumns: ColumnsType<ConfigRow> = [
  { title: '配置项', dataIndex: 'name', width: 220 },
  {
    title: '字段',
    dataIndex: 'field',
    width: 180,
    render: (v: string) => <code className={styles.code}>{v}</code>,
  },
  {
    title: '值',
    dataIndex: 'value',
    render: (v: unknown) => (v === undefined || v === null ? '—' : String(v)),
  },
];

interface ConfigSectionProps {
  config: LoopGuardConfig;
  loading: boolean;
  onReload: () => void;
}

/** 阈值配置：只读展示后端当前生效的死循环阈值 */
export function LoopGuardConfigSection({ config, loading, onReload }: ConfigSectionProps) {
  const rows = useMemo<ConfigRow[]>(
    () => [
      { key: 'enabled', name: '开关', field: 'enabled', value: config.enabled ?? true },
      { key: 'max_steps', name: '最大步数', field: 'max_steps', value: config.max_steps },
      { key: 'max_same_tool', name: '同一工具连续上限', field: 'max_same_tool', value: config.max_same_tool },
      { key: 'max_same_args', name: '相同参数重复上限', field: 'max_same_args', value: config.max_same_args },
      { key: 'timeout_s', name: '超时阈值（秒）', field: 'timeout_s', value: config.timeout_s },
      { key: 'max_output_chars', name: '上下文上限（字符）', field: 'max_output_chars', value: config.max_output_chars },
    ],
    [config],
  );

  return (
    <SectionCard
      title="阈值配置"
      description="以下阈值为后端当前生效值，用于判定死循环信号"
      extra={
        <Button icon={<ReloadOutlined />} loading={loading} onClick={onReload}>
          刷新
        </Button>
      }
    >
      <DataTable<ConfigRow>
        rowKey="key"
        size="small"
        columns={configColumns}
        dataSource={rows}
        pagination={false}
        emptyText="暂无配置"
      />
    </SectionCard>
  );
}

/* ============================ 模拟检测 ============================ */

const signalColumns: ColumnsType<LoopSignalResult> = [
  {
    title: '步',
    dataIndex: 'step',
    width: 60,
    render: (v: number | undefined, r: LoopSignalResult) => v ?? r.signal?.step ?? '—',
  },
  {
    title: 'kind',
    dataIndex: ['signal', 'kind'],
    width: 160,
    render: (v: string) => kindTag(v),
  },
  {
    title: 'severity',
    dataIndex: ['signal', 'severity'],
    width: 120,
    render: (v: string) => severityTag(v),
  },
  { title: 'detail', dataIndex: ['signal', 'detail'], ellipsis: true },
  {
    title: '恢复建议',
    key: 'recovery',
    width: 320,
    render: (_, r: LoopSignalResult) => (
      <Space size={[4, 0]} wrap>
        <StatusTag tone="info">{r.recovery?.action || '—'}</StatusTag>
        <span>{r.recovery?.message || ''}</span>
        {r.abort ? <StatusTag tone="error">中止</StatusTag> : null}
      </Space>
    ),
  },
];

/** 模拟检测：回放若干步骤，观察会触发哪些死循环信号与恢复建议 */
export function LoopGuardSimulateSection() {
  const [steps, setSteps] = useState<StepDraft[]>([newStep()]);
  const [running, setRunning] = useState(false);
  const [signals, setSignals] = useState<LoopSignalResult[] | null>(null);

  const updateStep = (key: string, patch: Partial<StepDraft>) => {
    setSteps((prev) => prev.map((s) => (s.key === key ? { ...s, ...patch } : s)));
  };

  const handleRun = async () => {
    const payload: LoopSimStep[] = [];
    for (const s of steps) {
      const args = parseStepArgs(s.args);
      if (args === undefined) {
        message.error(`第 ${payload.length + 1} 步参数 JSON 解析失败`);
        return;
      }
      payload.push({ tool: s.tool || null, args, output: s.output });
    }
    setRunning(true);
    try {
      const data = await simulateLoop({ steps: payload });
      setSignals(data.signals ?? []);
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setRunning(false);
    }
  };

  return (
    <SectionCard
      title="模拟检测"
      description="逐条回放工具调用，触发 too_many_steps / repeat_tool / repeated_args / no_progress / timeout / context_overflow"
      extra={
        <Space>
          <Button icon={<PlusOutlined />} onClick={() => setSteps((prev) => [...prev, newStep()])}>
            添加步骤
          </Button>
          <Button type="primary" icon={<PlayCircleOutlined />} loading={running} onClick={() => void handleRun()}>
            运行模拟
          </Button>
        </Space>
      }
    >
      <div className={styles.steps}>
        {steps.map((s, idx) => (
          <div key={s.key} className={styles.stepRow}>
            <Tag className={styles.stepIndex}>#{idx + 1}</Tag>
            <Input
              value={s.tool}
              onChange={(e) => updateStep(s.key, { tool: e.target.value })}
              placeholder="tool 名称"
            />
            <Input
              value={s.args}
              onChange={(e) => updateStep(s.key, { args: e.target.value })}
              placeholder='args JSON，如 {"id": 1}'
            />
            <Input
              value={s.output}
              onChange={(e) => updateStep(s.key, { output: e.target.value })}
              placeholder="output 输出文本（相同输出可触发 no_progress）"
            />
            <Button
              danger
              type="text"
              icon={<DeleteOutlined />}
              disabled={steps.length <= 1}
              onClick={() => setSteps((prev) => prev.filter((x) => x.key !== s.key))}
            />
          </div>
        ))}
      </div>

      {signals === null ? (
        <p className={styles.hint}>添加若干步骤后点击「运行模拟」，将展示触发的 signal 与恢复建议。</p>
      ) : signals.length === 0 ? (
        <div className={styles.emptyWrap}>
          <EmptyState title="未触发任何检测信号" />
        </div>
      ) : (
        <div className={styles.tableWrap}>
          <DataTable<LoopSignalResult>
            rowKey={(r) => `${r.step ?? ''}-${r.signal?.kind ?? ''}-${r.signal?.detail ?? ''}`}
            size="small"
            columns={signalColumns}
            dataSource={signals}
            pagination={false}
          />
        </div>
      )}
    </SectionCard>
  );
}

/* ============================ 最近告警 ============================ */

const alertColumns: ColumnsType<LoopAlert> = [
  { title: '时间', dataIndex: 'ts', width: 180, render: (v: number) => fmtTs(v) },
  { title: 'kind', dataIndex: 'kind', width: 160, render: (v: string) => kindTag(v) },
  { title: 'severity', dataIndex: 'severity', width: 120, render: (v: string) => severityTag(v) },
  { title: 'detail', dataIndex: 'detail', ellipsis: true, render: (v: string) => v || '—' },
];

interface AlertsSectionProps {
  alerts: LoopAlert[];
  loading: boolean;
  onReload: () => void;
}

/** 最近告警：后端落盘的死循环告警记录 */
export function LoopGuardAlertsSection({ alerts, loading, onReload }: AlertsSectionProps) {
  return (
    <SectionCard
      title={`最近告警（${alerts.length}）`}
      description="critical 信号会直接中断调用，warn 信号仅记录并给出恢复建议"
      extra={
        <Button icon={<ReloadOutlined />} loading={loading} onClick={onReload}>
          刷新
        </Button>
      }
    >
      {alerts.length === 0 ? (
        <EmptyState title="暂无告警记录" />
      ) : (
        <DataTable<LoopAlert>
          rowKey={(r) => `${r.ts ?? ''}-${r.kind ?? ''}-${r.detail ?? ''}`}
          size="small"
          columns={alertColumns}
          dataSource={alerts}
          pagination={alerts.length > 20 ? { pageSize: 20 } : false}
        />
      )}
    </SectionCard>
  );
}
