import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Col,
  Descriptions,
  Empty,
  Input,
  Row,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
  message,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { PlusOutlined, ReloadOutlined, DeleteOutlined, PlayCircleOutlined } from '@ant-design/icons';
import {
  getLoopStatus,
  simulateLoop,
  type LoopAlert,
  type LoopSignalResult,
  type LoopSimStep,
  type LoopStatusResponse,
} from '../api/guardViz';

const { TextArea } = Input;

/** 提取接口错误信息 */
function errMsg(e: unknown): string {
  const err = e as {
    response?: { data?: { detail?: string; message?: string } };
    message?: string;
  };
  return err?.response?.data?.detail || err?.response?.data?.message || err?.message || '请求失败';
}

/** 解析步骤参数 JSON：空返回 null，非法返回 undefined 表示错误 */
function parseStepArgs(text: string): Record<string, unknown> | string | null | undefined {
  const raw = (text || '').trim();
  if (!raw) return null;
  try {
    return JSON.parse(raw);
  } catch {
    return undefined;
  }
}

/** 时间戳格式化（秒） */
function fmtTs(ts?: number): string {
  if (!ts) return '—';
  try {
    return new Date(ts * 1000).toLocaleString();
  } catch {
    return String(ts);
  }
}

/** 单步编辑模型 */
interface StepDraft {
  key: string;
  tool: string;
  args: string;
  output: string;
}

let stepSeq = 0;
const newStep = (): StepDraft => ({
  key: `s${stepSeq++}`,
  tool: '',
  args: '',
  output: '',
});

/** 循环防护中心：阈值配置、模拟检测、最近告警 */
export default function LoopGuardPage() {
  const [status, setStatus] = useState<LoopStatusResponse | null>(null);
  const [loading, setLoading] = useState(false);

  const [steps, setSteps] = useState<StepDraft[]>([newStep()]);
  const [running, setRunning] = useState(false);
  const [signals, setSignals] = useState<LoopSignalResult[] | null>(null);

  /** 加载状态 + 最近告警 */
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
    load();
  }, [load]);

  const config = status?.config ?? {};
  const alerts = status?.recentAlerts ?? [];

  /** 阈值配置表数据 */
  const configRows = useMemo(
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

  const configColumns: ColumnsType<{ key: string; name: string; field: string; value: unknown }> = [
    { title: '配置项', dataIndex: 'name', width: 220 },
    { title: '字段', dataIndex: 'field', width: 180, render: (v: string) => <Typography.Text code>{v}</Typography.Text> },
    {
      title: '值',
      dataIndex: 'value',
      render: (v: unknown) => (v === undefined || v === null ? '—' : String(v)),
    },
  ];

  /** 更新某一步 */
  const updateStep = (key: string, patch: Partial<StepDraft>) => {
    setSteps((prev) => prev.map((s) => (s.key === key ? { ...s, ...patch } : s)));
  };

  /** 运行模拟 */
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

  /** 信号表格列 */
  const signalColumns: ColumnsType<LoopSignalResult> = [
    { title: '步', dataIndex: 'step', width: 60, render: (v: number | undefined, r) => v ?? r.signal?.step ?? '—' },
    {
      title: 'kind',
      dataIndex: ['signal', 'kind'],
      width: 160,
      render: (v: string) => (v ? <Tag color="volcano">{v}</Tag> : '—'),
    },
    {
      title: 'severity',
      dataIndex: ['signal', 'severity'],
      width: 110,
      render: (v: string) =>
        v === 'critical' ? <Tag color="red">critical</Tag> : <Tag color="orange">warn</Tag>,
    },
    { title: 'detail', dataIndex: ['signal', 'detail'], ellipsis: true },
    {
      title: '恢复建议',
      key: 'recovery',
      width: 320,
      render: (_, r) => (
        <Space size={[4, 0]} wrap>
          <Tag color="blue">{r.recovery?.action || '—'}</Tag>
          <span>{r.recovery?.message || ''}</span>
          {r.abort ? <Tag color="red">中止</Tag> : null}
        </Space>
      ),
    },
  ];

  /** 告警表格列 */
  const alertColumns: ColumnsType<LoopAlert> = [
    { title: '时间', dataIndex: 'ts', width: 180, render: (v: number) => fmtTs(v) },
    { title: 'kind', dataIndex: 'kind', width: 160, render: (v: string) => (v ? <Tag color="volcano">{v}</Tag> : '—') },
    {
      title: 'severity',
      dataIndex: 'severity',
      width: 110,
      render: (v: string) =>
        v === 'critical' ? <Tag color="red">critical</Tag> : <Tag color="orange">warn</Tag>,
    },
    { title: 'detail', dataIndex: 'detail', ellipsis: true, render: (v: string) => v || '—' },
  ];

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      {/* 顶部说明 */}
      <Card className="enterprise-card">
        <Space direction="vertical" size={4} style={{ width: '100%' }}>
          <div className="page-hero-title">循环防护中心</div>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            死循环检测与恢复：步数 / 重复工具 / 重复参数 / 无进展 / 超时 / 上下文溢出六类信号。
          </Typography.Text>
        </Space>
      </Card>

      <Alert
        type="info"
        showIcon
        message="六类检测"
        description="too_many_steps / repeat_tool / repeated_args / no_progress / timeout / context_overflow：critical 直接中断，warn 仅记录并给出恢复建议。"
      />

      {/* KPI */}
      <Row gutter={[16, 16]}>
        <Col xs={24} sm={12} lg={6}>
          <Card className="enterprise-card" size="small">
            <Statistic title="max_steps" value={config.max_steps ?? '—'} />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card className="enterprise-card" size="small">
            <Statistic title="max_same_tool" value={config.max_same_tool ?? '—'} />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card className="enterprise-card" size="small">
            <Statistic title="timeout_s" value={config.timeout_s ?? '—'} />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card className="enterprise-card" size="small">
            <Statistic
              title="最近告警数"
              value={alerts.length}
              valueStyle={{ color: alerts.length > 0 ? '#faad14' : undefined }}
            />
          </Card>
        </Col>
      </Row>

      {/* 阈值配置 */}
      <Card
        title="阈值配置"
        className="enterprise-card"
        extra={
          <Button icon={<ReloadOutlined />} loading={loading} onClick={load}>
            刷新
          </Button>
        }
      >
        <Table
          rowKey="key"
          size="small"
          columns={configColumns}
          dataSource={configRows}
          pagination={false}
          locale={{ emptyText: '暂无配置' }}
        />
      </Card>

      {/* 模拟检测 */}
      <Card
        title="模拟检测"
        className="enterprise-card"
        extra={
          <Space>
            <Button icon={<PlusOutlined />} onClick={() => setSteps((prev) => [...prev, newStep()])}>
              添加步骤
            </Button>
            <Button type="primary" icon={<PlayCircleOutlined />} loading={running} onClick={handleRun}>
              运行模拟
            </Button>
          </Space>
        }
      >
        <Space direction="vertical" size={8} style={{ width: '100%' }}>
          {steps.map((s, idx) => (
            <Row key={s.key} gutter={8} align="top">
              <Col flex="0 0 auto">
                <Tag style={{ marginTop: 4 }}>#{idx + 1}</Tag>
              </Col>
              <Col xs={24} md={5}>
                <Input
                  value={s.tool}
                  onChange={(e) => updateStep(s.key, { tool: e.target.value })}
                  placeholder="tool 名称"
                />
              </Col>
              <Col xs={24} md={8}>
                <Input
                  value={s.args}
                  onChange={(e) => updateStep(s.key, { args: e.target.value })}
                  placeholder='args JSON，如 {"id": 1}'
                />
              </Col>
              <Col xs={24} md={9}>
                <Input
                  value={s.output}
                  onChange={(e) => updateStep(s.key, { output: e.target.value })}
                  placeholder="output 输出文本（相同输出可触发 no_progress）"
                />
              </Col>
              <Col flex="0 0 auto">
                <Button
                  danger
                  type="text"
                  icon={<DeleteOutlined />}
                  disabled={steps.length <= 1}
                  onClick={() => setSteps((prev) => prev.filter((x) => x.key !== s.key))}
                />
              </Col>
            </Row>
          ))}
        </Space>

        {signals === null ? (
          <Typography.Text type="secondary" style={{ fontSize: 12, display: 'block', marginTop: 12 }}>
            添加若干步骤后点击「运行模拟」，将展示触发的 signal 与恢复建议。
          </Typography.Text>
        ) : signals.length === 0 ? (
          <Empty style={{ marginTop: 12 }} description="未触发任何检测信号" />
        ) : (
          <div style={{ marginTop: 16 }}>
            <Table
              rowKey={(r, i) => `${r.step}-${r.signal?.kind}-${i}`}
              size="small"
              columns={signalColumns}
              dataSource={signals}
              pagination={false}
              scroll={{ x: 'max-content' }}
            />
          </div>
        )}
      </Card>

      {/* 最近告警 */}
      <Card
        title="最近告警"
        className="enterprise-card"
        extra={
          <Button icon={<ReloadOutlined />} loading={loading} onClick={load}>
            刷新
          </Button>
        }
      >
        {alerts.length === 0 ? (
          <Empty description="暂无告警记录" />
        ) : (
          <Table
            rowKey={(r, i) => `${r.ts}-${r.kind}-${i}`}
            size="small"
            columns={alertColumns}
            dataSource={alerts}
            pagination={alerts.length > 20 ? { pageSize: 20 } : false}
            scroll={{ x: 'max-content' }}
          />
        )}
      </Card>
    </Space>
  );
}
