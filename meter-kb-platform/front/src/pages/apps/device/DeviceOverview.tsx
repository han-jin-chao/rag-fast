import { useState } from 'react';
import { Alert, Button, Modal, Space, Steps, Tag, Typography } from 'antd';
import { QuestionCircleOutlined, ReloadOutlined } from '@ant-design/icons';
import { SectionCard, StatCard } from '../../../components/ui';
import { deviceApi } from '../../../api/device';
import { useAsync } from '../../../lib/useAsync';
import type { DeviceTabKey } from './tabs';
import styles from '../Device.module.css';

/** 从总览 Map 中按候选 key 取数值（后端字段名存在多种历史口径） */
function pickNumber(ov: Record<string, number>, keys: string[]): number {
  for (const k of keys) {
    if (typeof ov[k] === 'number') return ov[k];
  }
  return 0;
}

/** 工作流各步“当前该做什么”的提示 */
const STEP_HINTS = [
  '还没有协议。先到「① 协议管理」导入设备说明书或新建协议。',
  '协议已就绪。到「② 通道与收发」配置串口 / TCP 通道并验证收发。',
  '通道可用。到「③ 测试与执行」创建测试方案，编排报文执行顺序。',
  '方案已创建。到「③ 测试与执行」一键执行测试并查看批次结果。',
  '已有运行记录。到「④ 报文分析」对报文做 AI 解读。',
];

/** 使用指引的 4 步说明 */
const GUIDE_STEPS = [
  { step: '①', title: '协议管理', desc: '导入设备说明书或手动配置字段，保存为可复用的协议模板。' },
  { step: '②', title: '通道与收发', desc: '新建串口 / TCP 通道，收发报文验证链路连通与字段解析。' },
  { step: '③', title: '测试与执行', desc: '创建测试方案编排报文顺序，一键执行并查看批次结果。' },
  { step: '④', title: '报文分析', desc: '对收发的报文做 AI 解读，提取字段与结论辅助定位问题。' },
];

interface DeviceOverviewProps {
  /** 点击指标卡跳转到对应 Tab */
  onJump: (target: DeviceTabKey) => void;
}

/** 设备通讯总览：KPI 指标 + 使用流程 + 使用指引（桌面 / 移动共用） */
export default function DeviceOverview({ onJump }: DeviceOverviewProps) {
  const { data: overview, loading, reload } = useAsync<Record<string, number>>(() =>
    deviceApi.overview(),
  );
  const [guideOpen, setGuideOpen] = useState(false);

  const ov = overview ?? {};
  const protocols = pickNumber(ov, ['protocols', 'protocolCount', 'protocol']);
  const channels = pickNumber(ov, ['channels', 'channelCount', 'channel']);
  const plans = pickNumber(ov, ['plans', 'planCount', 'plan']);
  const runs = pickNumber(ov, ['runs', 'runCount', 'totalRuns', 'run']);
  const running = pickNumber(ov, ['running', 'runningRuns', 'runRunning', 'runningCount']);
  const failed = pickNumber(ov, ['failed', 'failedRuns', 'failedBatches', 'failedCount', 'fail']);

  /** 工作流当前步：无协议→1；有协议无通道→2；有通道无方案→3；有方案无运行→4；有运行→5 */
  const currentStep = protocols === 0 ? 0 : channels === 0 ? 1 : plans === 0 ? 2 : runs === 0 ? 3 : 4;

  const metrics: { title: string; value: number; target: DeviceTabKey; danger: boolean }[] = [
    { title: '协议', value: protocols, target: 'protocol', danger: false },
    { title: '通道', value: channels, target: 'channel', danger: false },
    { title: '方案', value: plans, target: 'test', danger: false },
    { title: '运行', value: runs, target: 'test', danger: false },
    { title: '运行中', value: running, target: 'test', danger: false },
    { title: '失败', value: failed, target: 'test', danger: failed > 0 },
  ];

  return (
    <>
      <div className={styles.overviewToolbar}>
        <Space wrap>
          <Button icon={<QuestionCircleOutlined />} onClick={() => setGuideOpen(true)}>
            使用指引
          </Button>
          <Button icon={<ReloadOutlined />} loading={loading} onClick={reload}>
            刷新指标
          </Button>
        </Space>
      </div>

      <div className={styles.statGrid}>
        {metrics.map((m) => (
          <StatCard
            key={m.title}
            label={m.title}
            value={
              <span className={m.danger ? styles.metricDanger : undefined}>{m.value}</span>
            }
            loading={loading}
            onClick={() => onJump(m.target)}
          />
        ))}
      </div>

      <SectionCard title="使用流程" className={styles.sectionGap}>
        <Steps
          size="small"
          current={currentStep}
          items={[
            { title: '定义协议' },
            { title: '配置通道' },
            { title: '创建测试方案' },
            { title: '执行测试' },
            { title: '分析报文' },
          ]}
        />
        <Typography.Paragraph type="secondary" className={styles.stepHint}>
          当前该做什么：{STEP_HINTS[currentStep]}
        </Typography.Paragraph>
      </SectionCard>

      <Modal
        title="使用指引"
        open={guideOpen}
        onCancel={() => setGuideOpen(false)}
        footer={null}
        width={560}
      >
        <Space direction="vertical" size={12} className={styles.fullWidth}>
          {GUIDE_STEPS.map((g) => (
            <Space key={g.step} align="start">
              <Tag color="blue">{g.step}</Tag>
              <div>
                <Typography.Text strong>{g.title}</Typography.Text>
                <div>
                  <Typography.Text type="secondary">{g.desc}</Typography.Text>
                </div>
              </div>
            </Space>
          ))}
          <Alert
            type="info"
            showIcon
            message="建议按 ①→②→③→④ 顺序操作，逐步完成协议、通道、方案与报文分析。"
          />
        </Space>
      </Modal>
    </>
  );
}
