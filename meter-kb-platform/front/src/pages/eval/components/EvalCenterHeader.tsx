import { Button, Select, Space, Steps } from 'antd';
import { ReloadOutlined, ThunderboltOutlined } from '@ant-design/icons';
import { SectionCard, StatCard } from '../../../components/ui';
import styles from './EvalCenterHeader.module.css';

interface Props {
  caseTotal: number;
  plansCount: number;
  runCount: number;
  passRate: number | null;
  avgScore: number | null;
  autoEnabled: boolean;
  autoMode: 'suggest' | 'apply';
  groups: string[];
  quickGroup: string | undefined;
  onQuickGroupChange: (value: string | undefined) => void;
  quickLoading: boolean;
  onQuickRun: () => void;
  onRefresh: () => void;
  loading: boolean;
}

/** 评测中心头部：五步闭环引导 + 一键评测 + KPI 指标卡（桌面/移动共用） */
export default function EvalCenterHeader({
  caseTotal,
  plansCount,
  runCount,
  passRate,
  avgScore,
  autoEnabled,
  autoMode,
  groups,
  quickGroup,
  onQuickGroupChange,
  quickLoading,
  onQuickRun,
  onRefresh,
  loading,
}: Props) {
  return (
    <div className={styles.header}>
      <SectionCard>
        <Steps
          size="small"
          className={styles.steps}
          items={[
            {
              title: '① 沉淀用例',
              description: caseTotal > 0 ? `${caseTotal} 条用例` : '从对话或文件沉淀',
              status: caseTotal > 0 ? 'finish' : 'process',
            },
            {
              title: '② 选择方案',
              description: plansCount > 0 ? `${plansCount} 个已保存` : '参数可保存复用',
              status: plansCount > 0 ? 'finish' : 'wait',
            },
            {
              title: '③ 执行评测',
              description: runCount > 0 ? `${runCount} 个批次` : '一键发起',
              status: runCount > 0 ? 'finish' : 'wait',
            },
            {
              title: '④ Bad Case 复盘',
              description: passRate == null ? '待评测' : `通过率 ${passRate}%`,
              status: passRate != null ? 'finish' : 'wait',
            },
            {
              title: '⑤ 优化闭环',
              description: autoEnabled ? '已开启自动优化' : '生成建议并应用',
              status: autoEnabled ? 'finish' : 'wait',
            },
          ]}
        />
        <Space className={styles.quickBar} wrap size={[12, 8]}>
          <Select
            allowClear
            value={quickGroup}
            onChange={(v) => onQuickGroupChange(v)}
            className={styles.groupSelect}
            placeholder="全部启用用例"
            options={groups.map((g) => ({ value: g, label: g }))}
          />
          <Button
            type="primary"
            icon={<ThunderboltOutlined />}
            loading={quickLoading}
            disabled={caseTotal === 0}
            onClick={onQuickRun}
          >
            一键评测
          </Button>
          <Button icon={<ReloadOutlined />} onClick={onRefresh} loading={loading}>
            刷新
          </Button>
          {caseTotal === 0 && (
            <span className={styles.metaText}>暂无启用用例，先到「用例集」创建或从对话沉淀</span>
          )}
        </Space>
      </SectionCard>

      <div className={styles.statGrid}>
        <StatCard label="累计评测批次" value={runCount} footer="近 50 次历史批次" />
        <StatCard
          label="最新通过率"
          value={passRate == null ? '-' : `${passRate}%`}
          footer="最近一次评测"
        />
        <StatCard
          label="最新平均分"
          value={avgScore == null ? '-' : avgScore}
          footer="雷达指标均值（百分制）"
        />
        <StatCard
          label="自动优化"
          value={autoEnabled ? (autoMode === 'apply' ? '自动应用' : '仅建议') : '已关闭'}
          footer="评测后按规则处理"
        />
      </div>
    </div>
  );
}
