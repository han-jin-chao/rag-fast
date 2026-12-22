import { useCallback, useEffect, useState } from 'react';
import { Button, Card, Col, Row, Space, Statistic, Tabs, Typography } from 'antd';
import { ReloadOutlined } from '@ant-design/icons';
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

/** 设备通讯：协议管理 / 通道与报文收发 / 报文分析 / 测试方案与执行 */
export default function DeviceLinkPage() {
  const [overview, setOverview] = useState<Record<string, number>>({});
  const [loading, setLoading] = useState(false);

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

  const metrics = [
    { title: '协议数', value: pickNumber(overview, ['protocols', 'protocolCount', 'protocol']) },
    { title: '通道数', value: pickNumber(overview, ['channels', 'channelCount', 'channel']) },
    { title: '方案数', value: pickNumber(overview, ['plans', 'planCount', 'plan']) },
    { title: '运行数', value: pickNumber(overview, ['runs', 'runCount', 'totalRuns', 'run']) },
    {
      title: '运行中',
      value: pickNumber(overview, ['running', 'runningRuns', 'runRunning', 'runningCount']),
    },
    {
      title: '失败批次数',
      value: pickNumber(overview, ['failed', 'failedRuns', 'failedBatches', 'failedCount', 'fail']),
    },
  ];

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
          <Button icon={<ReloadOutlined />} loading={loading} onClick={load}>
            刷新指标
          </Button>
        </Space>
      </Card>

      <Row gutter={16} style={{ marginBottom: 16 }}>
        {metrics.map((m) => (
          <Col xs={12} sm={8} md={4} key={m.title}>
            <Card size="small" style={{ borderRadius: 8 }}>
              <Statistic
                title={m.title}
                value={m.value}
                loading={loading}
                valueStyle={m.title === '失败批次数' && m.value > 0 ? { color: '#cf1322' } : undefined}
              />
            </Card>
          </Col>
        ))}
      </Row>

      <Tabs
        items={[
          { key: 'protocol', label: '协议管理', children: <ProtocolTab /> },
          { key: 'channel', label: '通道与报文收发', children: <ChannelTab /> },
          { key: 'analysis', label: '报文分析', children: <AnalysisTab /> },
          { key: 'test', label: '测试方案与执行', children: <TestPlanTab /> },
        ]}
      />
    </div>
  );
}
