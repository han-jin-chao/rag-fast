import { useState } from 'react';
import { PageContainer } from '../../components/ui';
import { ResponsiveTabs } from './device/common';
import DeviceOverview from './device/DeviceOverview';
import ProtocolTab from './device/ProtocolTab';
import ChannelTab from './device/ChannelTab';
import TestPlanTab from './device/TestPlanTab';
import AnalysisTab from './device/AnalysisTab';
import { DEVICE_TABS, type DeviceTabKey } from './device/tabs';

/**
 * 设备通讯工作台（桌面）：只负责总览与 Tab 编排，
 * 四个 Tab（协议 / 通道 / 测试 / 分析）各自独立文件实现。
 */
export default function DevicePage() {
  const [activeKey, setActiveKey] = useState<DeviceTabKey>('protocol');

  return (
    <PageContainer
      title="设备通讯"
      description="设备协议解析与字段定义、串口 / TCP 通道收发、报文 AI 分析、测试方案自动执行的一体化工作台"
    >
      <DeviceOverview onJump={setActiveKey} />

      <ResponsiveTabs
        activeKey={activeKey}
        onChange={setActiveKey}
        items={DEVICE_TABS.map((tab) => ({
          key: tab.key,
          label: tab.label,
          children:
            tab.key === 'protocol' ? (
              <ProtocolTab onNext={() => setActiveKey('channel')} />
            ) : tab.key === 'channel' ? (
              <ChannelTab onNext={() => setActiveKey('test')} />
            ) : tab.key === 'test' ? (
              <TestPlanTab onNext={() => setActiveKey('analysis')} />
            ) : (
              <AnalysisTab />
            ),
        }))}
      />
    </PageContainer>
  );
}
