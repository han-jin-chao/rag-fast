import { useState } from 'react';
import { PageContainer } from '../../components/ui';
import { ResponsiveTabs } from './device/common';
import DeviceOverview from './device/DeviceOverview';
import ProtocolTab from './device/ProtocolTab';
import ChannelTab from './device/ChannelTab';
import TestPlanTab from './device/TestPlanTab';
import AnalysisTab from './device/AnalysisTab';
import { DEVICE_TABS_SHORT, type DeviceTabKey } from './device/tabs';

/**
 * 设备通讯工作台（移动）：Tab 换成横向滚动的分段控件，表单单列、触控 ≥44px，
 * 四个 Tab 与桌面共用同一套实现。
 */
export default function DeviceMobile() {
  const [activeKey, setActiveKey] = useState<DeviceTabKey>('protocol');

  return (
    <PageContainer title="设备通讯" description="协议、通道、测试方案与报文 AI 分析的一体化工作台">
      <DeviceOverview onJump={setActiveKey} />

      <ResponsiveTabs
        activeKey={activeKey}
        onChange={setActiveKey}
        items={DEVICE_TABS_SHORT.map((tab) => ({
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
