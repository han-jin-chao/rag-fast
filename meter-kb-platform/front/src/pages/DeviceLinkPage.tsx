import { useCallback, useEffect, useState } from 'react';
import { Alert, Button, Card, Modal, Space, Steps, Tabs, Tag, Typography } from 'antd';
import { QuestionCircleOutlined, ReloadOutlined } from '@ant-design/icons';
import { deviceApi } from '../api/device';
import ProtocolTab from '../components/device/ProtocolTab';
import ChannelTab from '../components/device/ChannelTab';
import AnalysisTab from '../components/device/AnalysisTab';
import TestPlanTab from '../components/device/TestPlanTab';

/** 从总览 Map 中按候选 key 取数值 */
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

/** 设备通讯：协议管理 / 通道与报文收发 / 测试方案与执行 / 报文分析 */
export default function DeviceLinkPage() {
  const [overview, setOverview] = useState<Record<string, number>>({});
  const [loading, setLoading] = useState(false);
  const [activeKey, setActiveKey] = useState('protocol');
  const [guideOpen, setGuideOpen] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setOverview(await deviceApi.overview());
    } catch {
      /* 提示已统一 */
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const protocols = pickNumber(overview, ['protocols', 'protocolCount', 'protocol']);
  const channels = pickNumber(overview, ['channels', 'channelCount', 'channel']);
  const plans = pickNumber(overview, ['plans', 'planCount', 'plan']);
  const runs = pickNumber(overview, ['runs', 'runCount', 'totalRuns', 'run']);
  const running = pickNumber(overview, ['running', 'runningRuns', 'runRunning', 'runningCount']);
  const failed = pickNumber(overview, ['failed', 'failedRuns', 'failedBatches', 'failedCount', 'fail']);

  /** 紧凑状态栏指标：可点击跳转到对应 Tab */
  const metrics = [
    { title: '协议', value: protocols, target: 'protocol', danger: false },
    { title: '通道', value: channels, target: 'channel', danger: false },
    { title: '方案', value: plans, target: 'test', danger: false },
    { title: '运行', value: runs, target: 'test', danger: false },
    { title: '运行中', value: running, target: 'test', danger: false },
    { title: '失败', value: failed, target: 'test', danger: failed > 0 },
  ];

  /** 工作流当前步：无协议→1；有协议无通道→2；有通道无方案→3；有方案无运行→4；有运行→5 */
  const currentStep = protocols === 0 ? 0 : channels === 0 ? 1 : plans === 0 ? 2 : runs === 0 ? 3 : 4;

  return (
    <div>
      <Card style={{ marginBottom: 16, borderRadius: 8 }}>
        <Space style={{ width: '100%' }} align="center">
          <Space direction="vertical" size={4}>
            <Typography.Text strong style={{ fontSize: 20 }}>
              设备通讯
            </Typography.Text>
            <Typography.Text type="secondary" style={{ fontSize: 13 }}>
              设备协议解析与字段定义、串口 / TCP 通道收发、报文 AI 分析、测试方案自动执行的一体化工作台
            </Typography.Text>
          </Space>
          <div style={{ flex: 1 }} />
          <Button icon={<QuestionCircleOutlined />} onClick={() => setGuideOpen(true)}>
            使用指引
          </Button>
          <Button icon={<ReloadOutlined />} loading={loading} onClick={load}>
            刷新指标
          </Button>
        </Space>
      </Card>

      <Card size="small" style={{ marginBottom: 16, borderRadius: 8 }}>
        <Space size={0} wrap align="center">
          {metrics.map((m, i) => (
            <Space size={0} align="center" key={m.title}>
              {i > 0 && (
                <Typography.Text type="secondary" style={{ margin: '0 8px' }}>
                  ·
                </Typography.Text>
              )}
              <Tag
                color={m.danger ? 'error' : undefined}
                style={{ cursor: 'pointer', margin: 0 }}
                onClick={() => setActiveKey(m.target)}
              >
                {m.title} {m.value}
              </Tag>
            </Space>
          ))}
        </Space>
      </Card>

      <Card size="small" style={{ marginBottom: 16, borderRadius: 8 }}>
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
        <Typography.Paragraph type="secondary" style={{ margin: '12px 0 0', fontSize: 13 }}>
          当前该做什么：{STEP_HINTS[currentStep]}
        </Typography.Paragraph>
      </Card>

      <Tabs
        activeKey={activeKey}
        onChange={setActiveKey}
        items={[
          {
            key: 'protocol',
            label: '① 协议管理',
            children: <ProtocolTab onNext={() => setActiveKey('channel')} />,
          },
          {
            key: 'channel',
            label: '② 通道与收发',
            children: <ChannelTab onNext={() => setActiveKey('test')} />,
          },
          {
            key: 'test',
            label: '③ 测试与执行',
            children: <TestPlanTab onNext={() => setActiveKey('analysis')} />,
          },
          { key: 'analysis', label: '④ 报文分析', children: <AnalysisTab /> },
        ]}
      />

      <Modal
        title="使用指引"
        open={guideOpen}
        onCancel={() => setGuideOpen(false)}
        footer={null}
        width={560}
      >
        <Space direction="vertical" size={12} style={{ width: '100%' }}>
          {GUIDE_STEPS.map((g) => (
            <Space key={g.step} align="start">
              <Tag color="blue" style={{ marginInlineEnd: 8 }}>
                {g.step}
              </Tag>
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
    </div>
  );
}