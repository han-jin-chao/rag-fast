import { Button, Input, Space, Typography } from 'antd';
import { ThunderboltOutlined } from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import { ChartCard, EmptyState, StatCard } from '../../../components/ui';
import { brand } from '../../../theme/tokens';
import { formatNumber } from '../../../lib/format';
import type { EvalCenterModel } from './useEvalCenter';
import styles from './DashboardSection.module.css';

interface DashboardSectionProps {
  model: EvalCenterModel;
}

/** 质量仪表盘：KPI 概览 + 批次通过率 + 快速评测 */
export default function DashboardSection({ model }: DashboardSectionProps) {
  const { runs } = model;

  const dashboardOption: EChartsOption = {
    tooltip: { trigger: 'axis' },
    grid: { left: 48, right: 24, top: 32, bottom: 40 },
    xAxis: { type: 'category', data: runs.map((run) => run.name) },
    yAxis: { type: 'value', max: 100, name: '通过率 %' },
    series: [
      {
        type: 'bar',
        data: runs.map((run) => run.passRate ?? 0),
        itemStyle: { color: brand.primary, borderRadius: [6, 6, 0, 0] },
        label: { show: true, position: 'top' },
      },
    ],
  };

  return (
    <div className={styles.stack}>
      <div className={styles.kpiGrid}>
        <StatCard label="评测批次" value={formatNumber(model.runTotal)} />
        <StatCard label="平均通过率" value={formatNumber(model.avgPassRate)} unit="%" />
        <StatCard label="用例总数" value={formatNumber(model.caseTotal)} />
      </div>

      <ChartCard title="批次通过率" minHeight={300}>
        {runs.length ? (
          <ReactECharts option={dashboardOption} notMerge className={styles.chart} />
        ) : (
          <EmptyState title="暂无评测数据" description="发起一次评测后展示各批次通过率" />
        )}
      </ChartCard>

      <div className={styles.quickCard}>
        <div className={styles.quickTitle}>快速评测</div>
        <Space.Compact className={styles.quickInput}>
          <Input
            value={model.quickQuestion}
            onChange={(event) => model.setQuickQuestion(event.target.value)}
            placeholder="输入一个问题，调用快速评测"
            onPressEnter={() => void model.quickEval()}
          />
          <Button
            type="primary"
            icon={<ThunderboltOutlined />}
            loading={model.quicking}
            onClick={() => void model.quickEval()}
          >
            评测
          </Button>
        </Space.Compact>
        {model.quickResult != null ? (
          <pre className={styles.quickResult}>{JSON.stringify(model.quickResult, null, 2)}</pre>
        ) : (
          <Typography.Text type="secondary">调用快速评测后会在此展示返回结果</Typography.Text>
        )}
      </div>
    </div>
  );
}
