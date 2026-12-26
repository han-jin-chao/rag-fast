/** 设备通讯工作台 Tab 定义：桌面与移动共用同一份 key / 文案 */
export type DeviceTabKey = 'protocol' | 'channel' | 'test' | 'analysis';

export const DEVICE_TABS: { key: DeviceTabKey; label: string }[] = [
  { key: 'protocol', label: '① 协议管理' },
  { key: 'channel', label: '② 通道与收发' },
  { key: 'test', label: '③ 测试与执行' },
  { key: 'analysis', label: '④ 报文分析' },
];

/** 移动端分段控件的短文案（竖屏宽度下更紧凑） */
export const DEVICE_TABS_SHORT: { key: DeviceTabKey; label: string }[] = [
  { key: 'protocol', label: '① 协议' },
  { key: 'channel', label: '② 通道' },
  { key: 'test', label: '③ 测试' },
  { key: 'analysis', label: '④ 分析' },
];
