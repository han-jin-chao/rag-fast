import { useState } from 'react';
import { Alert, Button, Select, Space, Switch, message } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { ReloadOutlined, ThunderboltOutlined } from '@ant-design/icons';
import { optimizeApi } from '../../../api';
import type { EvalOptimizeChange, EvalOptimizeSuggestion } from '../../../api/types';
import { DataTable, EmptyState, SectionCard, StatusTag } from '../../../components/ui';
import { asEvalApplyResult, asEvalSuggestResult, levelTone, metricLabel } from '../evalShared';
import type { EvalDashboard, EvalRule, EvalRulesData } from '../evalShared';
import styles from './EvalOptimizeSection.module.css';

interface Props {
  dashboard: EvalDashboard | null;
  rulesData: EvalRulesData | null;
  loading: boolean;
  autoEnabled: boolean;
  autoMode: 'suggest' | 'apply';
  onReload: () => Promise<void>;
  onAutoChange: (checked: boolean) => Promise<void>;
  onModeChange: (mode: 'suggest' | 'apply') => Promise<void>;
}

/** 优化中心：规则表 + 生成建议 + 一键应用 + 自动优化开关 */
export default function EvalOptimizeSection({
  dashboard,
  rulesData,
  loading,
  autoEnabled,
  autoMode,
  onReload,
  onAutoChange,
  onModeChange,
}: Props) {
  const [suggestions, setSuggestions] = useState<EvalOptimizeSuggestion[]>([]);
  const [suggestLoading, setSuggestLoading] = useState(false);
  const [applyLoading, setApplyLoading] = useState(false);
  const [selectedRules, setSelectedRules] = useState<string[]>([]);

  /** 生成优化建议（只读） */
  const handleSuggest = async () => {
    setSuggestLoading(true);
    try {
      const runId = dashboard?.latest?.runId;
      const res = asEvalSuggestResult(await optimizeApi.suggest(runId ? String(runId) : undefined));
      const list = res.suggestions || [];
      setSuggestions(list);
      if (list.length === 0) {
        message.info('当前指标未命中任何优化规则');
      } else {
        message.success(`已生成 ${list.length} 条优化建议`);
      }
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
    const ruleIds =
      selectedRules.length > 0
        ? selectedRules
        : suggestions.map((s) => s.ruleId).filter((x): x is string => Boolean(x));
    setApplyLoading(true);
    try {
      const res = asEvalApplyResult(
        await optimizeApi.apply(dashboard?.latest?.runId ? String(dashboard.latest.runId) : undefined, ruleIds),
      );
      message.success(
        `已应用 ${res.applied ?? 0} 条规则，涉及配置段：${(res.savedSections || []).join('、') || '无'}`,
      );
      setSuggestions([]);
      setSelectedRules([]);
      await onReload();
    } finally {
      setApplyLoading(false);
    }
  };

  const ruleColumns: ColumnsType<EvalRule> = [
    { title: '规则ID', dataIndex: 'id', width: 150 },
    { title: '名称', dataIndex: 'name', width: 180 },
    {
      title: '级别',
      dataIndex: 'level',
      width: 90,
      render: (v: string) => <StatusTag tone={levelTone(v)}>{v}</StatusTag>,
    },
    { title: '指标', dataIndex: 'metric', width: 150, render: (v: string) => metricLabel(v) },
    { title: '命中条件', dataIndex: 'condition', width: 200 },
    { title: '原因', dataIndex: 'reason', ellipsis: true },
  ];

  const gateRules = dashboard?.gateRules;

  return (
    <div className={styles.section}>
      <SectionCard
        title="优化规则"
        description="评测结果命中规则后生成建议，可一键应用或开启自动优化"
        extra={
          <Space wrap>
            <Button icon={<ReloadOutlined />} onClick={() => void onReload()} loading={loading}>
              刷新
            </Button>
            <Button
              type="primary"
              ghost
              icon={<ThunderboltOutlined />}
              loading={suggestLoading}
              onClick={() => void handleSuggest()}
            >
              生成建议
            </Button>
            <Button
              type="primary"
              loading={applyLoading}
              disabled={suggestions.length === 0}
              onClick={() => void handleApply()}
            >
              一键应用{suggestions.length > 0 ? `（${selectedRules.length || suggestions.length} 条）` : ''}
            </Button>
          </Space>
        }
      >
        <div className={styles.autoBar}>
          <Space>
            <span className={styles.metaText}>自动优化：</span>
            <Switch checked={autoEnabled} onChange={(v) => void onAutoChange(v)} />
            <Select
              size="small"
              className={styles.modeSelect}
              value={autoMode}
              onChange={(v) => void onModeChange(v)}
              options={[
                { value: 'suggest', label: '仅建议' },
                { value: 'apply', label: '自动应用' },
              ]}
            />
          </Space>
        </div>

        <DataTable<EvalRule>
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
          emptyText={<EmptyState title="暂无规则" />}
        />
      </SectionCard>

      <SectionCard title="优化建议" description="点击「生成建议」查看当前评测命中的优化动作">
        {suggestions.length === 0 ? (
          <EmptyState title="暂无建议" description="点击「生成建议」查看当前评测命中的优化动作" />
        ) : (
          <div className={styles.suggestionList}>
            {suggestions.map((s, index) => (
              <div className={styles.suggestionItem} key={s.ruleId ?? s.id ?? index}>
                <div className={styles.suggestionHead}>
                  <span className={styles.suggestionName}>{s.name}</span>
                  <StatusTag tone={levelTone(s.level)}>{s.level}</StatusTag>
                  <StatusTag tone="neutral">{metricLabel(s.metric ?? '')}</StatusTag>
                </div>
                <div className={styles.metaText}>
                  观测值 {s.observed ?? '-'} / 阈值 {s.threshold ?? '-'} · {s.reason}
                </div>
                <div className={styles.changeList}>
                  {(s.changes || []).map((c: EvalOptimizeChange, i) => (
                    <div className={styles.changeItem} key={`${c.section}-${c.key}-${i}`}>
                      <StatusTag tone="neutral">
                        {c.section}
                        {c.mode ? ` · ${c.mode}` : ''}
                      </StatusTag>
                      <code className={styles.changeKey}>{c.key}</code>：
                      <span className={styles.oldValue}>{String(c.old)}</span>
                      {' → '}
                      <span className={styles.newValue}>{String(c.new)}</span>
                      {c.desc ? `（${c.desc}）` : ''}
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}
      </SectionCard>

      {gateRules && (
        <Alert
          type="info"
          showIcon
          message="质量门禁规则"
          description={
            <span>
              {Object.entries(gateRules)
                .map(([k, v]) => `${metricLabel(k)} ${v.op} ${v.threshold}`)
                .join('；')}
            </span>
          }
        />
      )}
    </div>
  );
}
