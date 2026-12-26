import { useState } from 'react';
import { message } from 'antd';
import { deviceApi } from '../../../api/device';
import type {
  BuildResult,
  DeviceChannel,
  DeviceField,
  DeviceProtocol,
  ParseResult,
} from '../../../api/device';

/** 发送结果 */
export type SendResult = {
  channelId: number;
  channelName: string;
  requestHex: string;
  responseHex: string;
  latencyMs: number;
  simulated: boolean;
  parsed?: DeviceField[];
  parseErrors?: string[];
  parseWarnings?: string[];
  parseValid?: boolean;
};

/**
 * 报文收发工作台控制器：通道选择、组帧、发送与本地报文解析。
 * 与原 ChannelTab 的交互与接口调用完全一致，抽成 hook 供 FrameWorkbench 渲染。
 */
export function useFrameWorkbench(protocols: DeviceProtocol[]) {
  const [activeKey, setActiveKey] = useState('build');

  // 工作台：通道 + 组帧
  const [channelId, setChannelId] = useState<number | undefined>(undefined);
  const [buildProtoId, setBuildProtoId] = useState<number | undefined>(undefined);
  const [buildFields, setBuildFields] = useState<DeviceField[]>([]);
  const [fieldsLoading, setFieldsLoading] = useState(false);
  const [params, setParams] = useState<Record<string, unknown>>({});
  const [buildLoading, setBuildLoading] = useState(false);
  const [buildResult, setBuildResult] = useState<BuildResult | null>(null);

  // 工作台：发送
  const [sendHex, setSendHex] = useState('');
  const [sendTimeout, setSendTimeout] = useState(2000);
  const [sendLoading, setSendLoading] = useState(false);
  const [sendResult, setSendResult] = useState<SendResult | null>(null);

  // 工作台：报文解析（沿用组帧所选协议，不再单独选协议）
  const [parseHex, setParseHex] = useState('');
  const [parseSection, setParseSection] = useState<'request' | 'response'>('response');
  const [parseLoading, setParseLoading] = useState(false);
  const [parseResult, setParseResult] = useState<ParseResult | null>(null);

  const protoName = (id?: number) =>
    id === undefined ? '—' : protocols.find((p) => p.id === id)?.name ?? `#${id}`;

  /** 选择通道（仅已打开可用） */
  const handleSelectChannel = (id: number, channels: DeviceChannel[]) => {
    const ch = channels.find((c) => c.id === id);
    if (ch && ch.status !== 1) {
      message.warning(`通道「${ch.name}」未打开，请先在左侧打开`);
      return;
    }
    setChannelId(id);
  };

  /** 选择协议后加载 request 字段，动态生成组帧表单 */
  const loadFields = async (protoId: number) => {
    setBuildProtoId(protoId);
    setBuildFields([]);
    setParams({});
    setBuildResult(null);
    setFieldsLoading(true);
    try {
      const data = await deviceApi.protocolFields(protoId, 'request');
      setBuildFields(data.request);
      const init: Record<string, unknown> = {};
      data.request.forEach((f) => {
        init[f.name] = f.defaultValue ?? '';
      });
      setParams(init);
    } catch {
      /* 提示已统一 */
    } finally {
      setFieldsLoading(false);
    }
  };

  const handleBuild = async () => {
    if (!buildProtoId) {
      message.warning('请选择协议');
      return;
    }
    setBuildLoading(true);
    try {
      setBuildResult(
        await deviceApi.buildFrame({ specId: buildProtoId, section: 'request', params }),
      );
    } catch {
      /* 提示已统一 */
    } finally {
      setBuildLoading(false);
    }
  };

  const handleSend = async (channels: DeviceChannel[]) => {
    if (!channelId) {
      message.warning('请先选择通道');
      return;
    }
    const ch = channels.find((c) => c.id === channelId);
    if (ch && ch.status !== 1) {
      message.warning('通道未打开，请先在左侧打开');
      return;
    }
    const hex = sendHex.trim();
    if (!hex) {
      message.warning('请输入十六进制报文');
      return;
    }
    setSendLoading(true);
    try {
      setSendResult(
        await deviceApi.sendFrame({ channelId, hex, timeoutMs: sendTimeout, section: 'response' }),
      );
    } catch {
      /* 提示已统一 */
    } finally {
      setSendLoading(false);
    }
  };

  const handleParse = async () => {
    if (!buildProtoId) {
      message.warning('请先在「组帧」中选择协议');
      return;
    }
    if (!parseHex.trim()) {
      message.warning('请输入十六进制报文');
      return;
    }
    setParseLoading(true);
    try {
      setParseResult(
        await deviceApi.parseFrame({
          specId: buildProtoId,
          section: parseSection,
          hex: parseHex.trim(),
        }),
      );
    } catch {
      /* 提示已统一 */
    } finally {
      setParseLoading(false);
    }
  };

  const parseProtoLabel =
    buildProtoId === undefined
      ? '未选择（请先在「组帧」页签选择协议）'
      : `沿用当前协议：${protoName(buildProtoId)}`;

  return {
    activeKey,
    setActiveKey,
    channelId,
    handleSelectChannel,
    buildProtoId,
    buildFields,
    fieldsLoading,
    params,
    setParams,
    buildLoading,
    buildResult,
    loadFields,
    handleBuild,
    sendHex,
    setSendHex,
    sendTimeout,
    setSendTimeout,
    sendLoading,
    sendResult,
    handleSend,
    parseHex,
    setParseHex,
    parseSection,
    setParseSection,
    parseLoading,
    parseResult,
    handleParse,
    protoName,
    parseProtoLabel,
  };
}

/** useFrameWorkbench 的返回类型，供展示型子组件声明 props */
export type FrameWorkbenchController = ReturnType<typeof useFrameWorkbench>;
