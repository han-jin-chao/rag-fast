import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Col,
  Empty,
  List,
  Row,
  Select,
  Space,
  Switch,
  Table,
  Tabs,
  Tag,
  Typography,
  message,
} from 'antd';
import { ReloadOutlined, ThunderboltOutlined } from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import type { ColumnsType } from 'antd/es/table';
import { optimizeApi } from '../api';

/** 指标中文名映射 */
const METRIC_LABELS: Record<string, string> = {
  faithfulness: '忠实度',
  answer_relevancy: '答案相关性',
  context_precision: '上下文精确率',
  context_recall: '上下文召回率',
  answer_correctness: '答案正确性',
  bleu: 'BLEU',
  rougeL: 'ROUGE-L',
  citationAccuracy: '引用准确率',
  hallucinationRate: '幻觉率',
  recallAtK: 'Recall@K',
  passRate: '通过率',
};

const metricLabel = (key: string) => METRIC_LABELS[key] || key;

/** 规则级别对应的 Tag 颜色 */
const LEVEL_COLOR: Record<string, string> = {
  high: 'red',
  medium: 'orange',
  low: 'blue',
};

/** 评测中心：仪表盘（趋势 / 雷达 / 分组）+ 用例得分 + 优化中心 */
export default function EvalCenter() {
  const [dashboard, setDashboard] = useState<Record<string, any> | null>(null);
  const [rulesData, setRulesData] = useState<Record<string, any> | null>(null);
  const [loading, setLoading] = useState(false);
  const [suggestions, setSuggestions] = useState<any[]>([]);
  const [suggestLoading, setSuggestLoading] = useState(false);
  const [applyLoading, setApplyLoading] = useState(false);
  const [selectedRules, setSelectedRules] = useState<string[]>([]);
  const [autoEnabled, setAutoEnabled] = useState(false);
  const [autoMode, setAutoMode] = useState<'suggest' | 'apply'>('suggest');

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [dash, rules] = await Promise.all([optimizeApi.dashboard(50), optimizeApi.rules()]);
      setDashboard(dash);
      setRulesData(rules);
      setAutoEnabled(Boolean(rules?.autoOptimize));
      setAutoMode(rules?.autoOptimizeMode === 'apply' ? 'apply' : 'suggest');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const trend: any[] = dashboard?.trend || [];
  const radar: any[] = dashboard?.radar || [];
  const latest = dashboard?.latest || null;
  const cases: any[] = latest?.cases || [];
  const groups: Record<string, any> = dashboard?.groups || {};
  const runCount = dashboard?.runCount ?? 0;

  /** 最新通过率（优先取 latest.summary，其次取趋势最后一个点） */
  const passRate = useMemo(() => {
    const v = latest?.summary?.passRate ?? trend[trend.length - 1]?.passRate;
    return v == null ? null : Math.round(v * 100);
  }, [latest, trend]);

  /** 最新平均分：雷达各指标 avg 的均值 */
  const avgScore = useMemo(() => {
    const vals = radar.map((r) => r.avg).filter((v) => v != null);
    if (vals.length === 0) return null;
    return Math.round((vals.reduce((a, b) => a + b, 0) / vals.length) * 100);
  }, [radar]);

  /** 趋势图中出现的指标（去掉 runId/time/passRate 后按出现顺序去重） */
  const trendMetrics = useMemo(() => {
    const keys: string[] = ['passRate'];
    for (const point of trend) {
      for (const k of Object.keys(point)) {
        if (k === 'runId' || k === 'time' || k === 'passRate') continue;
        if (!keys.includes(k)) keys.push(k);
      }
    }
    return keys;
  }, [trend]);

  /** 趋势折线图配置 */
  const trendOption = useMemo(
    () => ({
      tooltip: { trigger: 'axis' as const },
      legend: { data: trendMetrics.map(metricLabel), top: 0 },
      grid: { left: 44, right: 20, top: 36, bottom: 28 },
      xAxis: {
        type: 'category' as const,
        boundaryGap: false,
        data: trend.map((p) => String(p.time || '').slice(5, 16)),
      },
      yAxis: { type: 'value' as const, min: 0, max: 1 },
      series: trendMetrics.map((m) => ({
        name: metricLabel(m),
        type: 'line' as const,
        smooth: true,
        connectNulls: true,
        data: trend.map((p) => p[m]),
      })),
    }),
    [trend, trendMetrics],
  );

  /** 指标雷达图配置 */
  const radarOption = useMemo(() => {
    const usable = radar.filter((r) => r.avg != null);
    return {
      tooltip: {},
      legend: { data: ['平均', '最低', '最高'], top: 0 },
      radar: {
        indicator: usable.map((r) => ({ name: metricLabel(r.metric), max: 1 })),
        radius: '62%',
        splitNumber: 4,
      },
      series: [
        {
          type: 'radar' as const,
          data: [
            { value: usable.map((r) => r.avg), name: '平均' },
            { value: usable.map((r) => r.min), name: '最低' },
            { value: usable.map((r) => r.max), name: '最高' },
          ],
        },
      ],
    };
  }, [radar]);

  /** 分组通过率柱状图配置 */
  const groupOption = useMemo(() => {
    const names = Object.keys(groups);
    return {
      tooltip: { trigger: 'axis' as const },
      grid: { left: 44, right: 20, top: 24, bottom: 28 },
      xAxis: { type: 'category' as const, data: names },
      yAxis: { type: 'value' as const, min: 0, max: 100, name: '%' },
      series: [
        {
          type: 'bar' as const,
          barMaxWidth: 42,
          itemStyle: { color: '#1677ff', borderRadius: [4, 4, 0, 0] },
          data: names.map((n) => {
            const rate = groups[n]?.passRate;
            return rate == null ? 0 : Math.round(rate * 100);
          }),
        },
      ],
    };
  }, [groups]);

  /** 用例得分表：question + 各指标 + 来源 */
  const caseMetricKeys = useMemo(() => {
    const keys: string[] = [];
    for (const c of cases) {
      for (const k of Object.keys(c.scores || {})) {
        if (!keys.includes(k)) keys.push(k);
      }
    }
    return keys;
  }, [cases]);

  const caseColumns: ColumnsType<any> = [
    { title: '用例ID', dataIndex: 'caseId', width: 90 },
    { title: '问题', dataIndex: 'question', ellipsis: true },
    ...caseMetricKeys.map((k) => ({
      title: metricLabel(k),
      key: `score_${k}`,
      width: 110,
      render: (_: any, r: any) => {
        const v = r.scores?.[k];
        return v == null ? '-' : Number(v).toFixed(3);
      },
    })),
    {
      title: '来源',
      key: 'source',
      width: 120,
      render: (_: any, r: any) => r.source || r.dataset || r.group || '-',
    },
  ];

  const ruleColumns: ColumnsType<any> = [
    { title: '规则ID', dataIndex: 'id', width: 150 },
    { title: '名称', dataIndex: 'name', width: 180 },
    {
      title: '级别',
      dataIndex: 'level',
      width: 90,
      render: (v: string) => <Tag color={LEVEL_COLOR[v] || 'default'}>{v}</Tag>,
    },
    { title: '指标', dataIndex: 'metric', width: 150, render: (v: string) => metricLabel(v) },
    { title: '命中条件', dataIndex: 'condition', width: 200 },
    { title: '原因', dataIndex: 'reason', ellipsis: true },
  ];

  /** 生成优化建议（只读） */
  const handleSuggest = async () => {
    setSuggestLoading(true);
    try {
      const runId = latest?.runId;
      const res = await optimizeApi.suggest(runId ? String(runId) : undefined);
      setSuggestions(res.suggestions || []);
      if ((res.suggestions || []).length === 0) {
        message.info('当前指标未命中任何优化规则');
      } else {
        message.success(`已生成 ${(res.suggestions || []).length} 条优化建议`);
      }
    } catch {
      // 拦截器已提示
    } finally {
      setSuggestLoading(false);
    }
  };

  /** 一键应用：优先应用勾选的规则，未勾选则应用全部 */
  const handleApply = async () => {
    if (suggestions.length === 0) {
      message.warning('请先生成优化建议');
      return;
    }
    const ruleIds = selectedRules.length > 0 ? selectedRules : suggestions.map((s) => s.ruleId);
    setApplyLoading(true);
    try {
      const res = await optimizeApi.apply(latest?.runId ? String(latest.runId) : undefined, ruleIds);
      message.success(`已应用 ${res.applied ?? 0} 条规则，涉及配置段：${(res.savedSections || []).join('、') || '无'}`);
      setSuggestions([]);
      setSelectedRules([]);
      await load();
    } catch {
      // 拦截器已提示
    } finally {
      setApplyLoading(false);
    }
  };

  /** 切换自动优化开关 */
  const handleAutoChange = async (checked: boolean) => {
    setAutoEnabled(checked);
    try {
      await optimizeApi.auto(checked, autoMode);
      message.success(checked ? '已开启自动优化' : '已关闭自动优化');
    } catch {
      setAutoEnabled(!checked);
    }
  };

  /** 切换自动优化模式 */
  const handleModeChange = async (mode: 'suggest' | 'apply') => {
    setAutoMode(mode);
    try {
      await optimizeApi.auto(autoEnabled, mode);
    } catch {
      setAutoMode(mode === 'apply' ? 'suggest' : 'apply');
    }
  };

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card className="enterprise-card">
        <Space direction="vertical" size={4} style={{ width: '100%' }}>
          <div className="page-hero-title">评测中心</div>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            RAGAS 指标趋势、分组质量与评测驱动的自动优化。
          </Typography.Text>
          <div>
            <Button icon={<ReloadOutlined />} onClick={load} loading={loading}>
              刷新
            </Button>
          </div>
        </Space>
      </Card>

      <Row gutter={16}>
        <Col xs={24} sm={12} lg={6}>
          <Card className="enterprise-card" size="small">
            <div className="stat-label">累计评测批次</div>
            <div className="stat-value">{runCount}</div>
            <div className="stat-sub">近 50 次历史批次</div>
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card className="enterprise-card" size="small">
            <div className="stat-label">最新通过率</div>
            <div className="stat-value">{passRate == null ? '-' : `${passRate}%`}</div>
            <div className="stat-sub">最近一次评测</div>
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card className="enterprise-card" size="small">
            <div className="stat-label">最新平均分</div>
            <div className="stat-value">{avgScore == null ? '-' : avgScore}</div>
            <div className="stat-sub">雷达指标均值（百分制）</div>
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card className="enterprise-card" size="small">
            <div className="stat-label">自动优化</div>
            <div className="stat-value" style={{ fontSize: 20 }}>
              {autoEnabled ? (autoMode === 'apply' ? '自动应用' : '仅建议') : '已关闭'}
            </div>
            <div className="stat-sub">评测后按规则处理</div>
          </Card>
        </Col>
      </Row>

      <Row gutter={16}>
        <Col xs={24} lg={12}>
          <Card title="指标趋势" className="enterprise-card">
            {trend.length === 0 ? (
              <Empty description="暂无评测数据" />
            ) : (
              <ReactECharts option={trendOption} style={{ height: 300 }} notMerge />
            )}
          </Card>
        </Col>
        <Col xs={24} lg={12}>
          <Card title="指标雷达" className="enterprise-card">
            {radar.length === 0 ? (
              <Empty description="暂无评测数据" />
            ) : (
              <ReactECharts option={radarOption} style={{ height: 300 }} notMerge />
            )}
          </Card>
        </Col>
      </Row>

      <Card title="分组通过率" className="enterprise-card">
        {Object.keys(groups).length === 0 ? (
          <Empty description="暂无分组数据" />
        ) : (
          <ReactECharts option={groupOption} style={{ height: 280 }} notMerge />
        )}
      </Card>

      <Tabs
        items={[
          {
            key: 'cases',
            label: '用例得分',
            children: (
              <Card className="enterprise-card">
                <Table
                  rowKey={(r: any) => String(r.caseId ?? Math.random())}
                  size="small"
                  loading={loading}
                  columns={caseColumns}
                  dataSource={cases}
                  scroll={{ x: 'max-content' }}
                  pagination={{ pageSize: 10, showTotal: (t) => `共 ${t} 条` }}
                  locale={{ emptyText: <Empty description="暂无用例数据" /> }}
                />
              </Card>
            ),
          },
          {
            key: 'optimize',
            label: '优化中心',
            children: (
              <Space direction="vertical" size={16} style={{ width: '100%' }}>
                <Card
                  className="enterprise-card"
                  title="优化规则"
                  extra={
                    <Space wrap>
                      <Button
                        icon={<ReloadOutlined />}
                        onClick={load}
                        loading={loading}
                      >
                        刷新
                      </Button>
                      <Button
                        type="primary"
                        ghost
                        icon={<ThunderboltOutlined />}
                        loading={suggestLoading}
                        onClick={handleSuggest}
                      >
                        生成建议
                      </Button>
                      <Button
                        type="primary"
                        loading={applyLoading}
                        disabled={suggestions.length === 0}
                        onClick={handleApply}
                      >
                        一键应用{suggestions.length > 0 ? `（${selectedRules.length || suggestions.length} 条）` : ''}
                      </Button>
                    </Space>
                  }
                >
                  <div style={{ marginBottom: 12 }}>
                    <Space>
                      <span>自动优化：</span>
                      <Switch checked={autoEnabled} onChange={handleAutoChange} />
                      <Select
                        size="small"
                        style={{ width: 120 }}
                        value={autoMode}
                        onChange={handleModeChange}
                        options={[
                          { value: 'suggest', label: '仅建议' },
                          { value: 'apply', label: '自动应用' },
                        ]}
                      />
                    </Space>
                  </div>
                  <Table
                    rowKey="id"
                    size="small"
                    loading={loading}
                    columns={ruleColumns}
                    dataSource={rulesData?.rules || []}
                    rowSelection={{
                      type: 'checkbox',
                      selectedRowKeys: selectedRules,
                      onChange: (keys) => setSelectedRules(keys as string[]),
                    }}
                    pagination={false}
                    locale={{ emptyText: <Empty description="暂无规则" /> }}
                  />
                </Card>

                <Card className="enterprise-card" title="优化建议">
                  {suggestions.length === 0 ? (
                    <Empty description="点击「生成建议」查看当前评测命中的优化动作" />
                  ) : (
                    <List
                      dataSource={suggestions}
                      renderItem={(s) => (
                        <List.Item>
                          <List.Item.Meta
                            title={
                              <Space>
                                <span>{s.name}</span>
                                <Tag color={LEVEL_COLOR[s.level] || 'default'}>{s.level}</Tag>
                                <Tag>{metricLabel(s.metric)}</Tag>
                              </Space>
                            }
                            description={
                              <Space direction="vertical" size={4} style={{ width: '100%' }}>
                                <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                                  观测值 {s.observed ?? '-'} / 阈值 {s.threshold ?? '-'} · {s.reason}
                                </Typography.Text>
                                <List
                                  size="small"
                                  dataSource={s.changes || []}
                                  renderItem={(c: any) => (
                                    <List.Item style={{ padding: '2px 0' }}>
                                      <Typography.Text style={{ fontSize: 12 }}>
                                        <Tag>{c.section}{c.mode ? ` · ${c.mode}` : ''}</Tag>
                                        <code>{c.key}</code>：<span style={{ color: '#cf1322' }}>{String(c.old)}</span>
                                        {' → '}
                                        <span style={{ color: '#389e0d' }}>{String(c.new)}</span>
                                        {c.desc ? `（${c.desc}）` : ''}
                                      </Typography.Text>
                                    </List.Item>
                                  )}
                                />
                              </Space>
                            }
                          />
                        </List.Item>
                      )}
                    />
                  )}
                </Card>

                {dashboard?.gateRules && (
                  <Alert
                    type="info"
                    showIcon
                    message="质量门禁规则"
                    description={
                      <span>
                        {Object.entries(dashboard.gateRules)
                          .map(([k, v]: [string, any]) => `${metricLabel(k)} ${v.op} ${v.threshold}`)
                          .join('；')}
                      </span>
                    }
                  />
                )}
              </Space>
            ),
          },
        ]}
      />
    </Space>
  );
}
