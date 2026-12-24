import { useCallback, useEffect, useState } from 'react';
import {
  Alert,
  Badge,
  Button,
  Card,
  Col,
  Empty,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Row,
  Select,
  Space,
  Table,
  Tabs,
  Tag,
  Tooltip,
  message,
} from 'antd';
import { DeleteOutlined, EditOutlined, PoweroffOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { deviceApi } from '../../api/device';
import type {
  BuildResult,
  DeviceChannel,
  DeviceField,
  DeviceProtocol,
  ParseResult,
  SerialPortItem,
} from '../../api/device';
import { FieldsTable, HEX_FONT_FAMILY, HexBlock, fieldLabelStyle, isNumericFieldType } from './common';

/** 发送结果 */
type SendResult = {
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

const PARITY_OPTIONS = [
  { value: 'NONE', label: '无校验 NONE' },
  { value: 'ODD', label: '奇校验 ODD' },
  { value: 'EVEN', label: '偶校验 EVEN' },
];

const DATA_BIT_OPTIONS = [8, 7, 6, 5].map((v) => ({ value: v, label: `${v} 位` }));
const STOP_BIT_OPTIONS = [1, 2].map((v) => ({ value: v, label: `${v} 位` }));

/** Tab2：通道与报文收发 */
export default function ChannelTab({ onNext }: { onNext?: () => void } = {}) {
  const [channels, setChannels] = useState<DeviceChannel[]>([]);
  const [protocols, setProtocols] = useState<DeviceProtocol[]>([]);
  const [ports, setPorts] = useState<SerialPortItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [actionId, setActionId] = useState<number | null>(null);
  const [showNextGuide, setShowNextGuide] = useState(false);

  const [modalOpen, setModalOpen] = useState(false);
  const [editId, setEditId] = useState<number | undefined>(undefined);
  const [form, setForm] = useState<{
    name: string;
    protocolId?: number;
    port: string;
    baudRate: number;
    dataBits: number;
    stopBits: number;
    parity: string;
    timeoutMs: number;
  }>({
    name: '',
    protocolId: undefined,
    port: '',
    baudRate: 9600,
    dataBits: 8,
    stopBits: 1,
    parity: 'NONE',
    timeoutMs: 2000,
  });
  const [saving, setSaving] = useState(false);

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

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [chs, protos, pts] = await Promise.all([
        deviceApi.channels(),
        deviceApi.protocols(),
        deviceApi.ports(),
      ]);
      setChannels(chs);
      setProtocols(protos);
      setPorts(pts);
    } catch {
      /* 提示已统一 */
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const protoName = (id?: number) =>
    id === undefined ? '—' : protocols.find((p) => p.id === id)?.name ?? `#${id}`;

  /** 打开 / 关闭通道 */
  const toggle = async (record: DeviceChannel) => {
    setActionId(record.id);
    try {
      if (record.status === 1) {
        await deviceApi.closeChannel(record.id);
        message.success('通道已关闭');
        setShowNextGuide(false);
      } else {
        await deviceApi.openChannel(record.id);
        message.success('通道已打开');
        if (onNext) {
          setShowNextGuide(true);
        }
      }
      load();
    } catch {
      /* 提示已统一 */
    } finally {
      setActionId(null);
    }
  };

  const openModal = (record?: DeviceChannel) => {
    if (record) {
      setEditId(record.id);
      setForm({
        name: record.name,
        protocolId: record.protocolId,
        port: record.port,
        baudRate: record.baudRate,
        dataBits: record.dataBits,
        stopBits: record.stopBits,
        parity: record.parity || 'NONE',
        timeoutMs: record.timeoutMs,
      });
    } else {
      setEditId(undefined);
      setForm({
        name: '',
        protocolId: undefined,
        port: ports.find((p) => p.simulated)?.port ?? ports[0]?.port ?? '',
        baudRate: 9600,
        dataBits: 8,
        stopBits: 1,
        parity: 'NONE',
        timeoutMs: 2000,
      });
    }
    setModalOpen(true);
  };

  const save = async () => {
    if (!form.name.trim()) {
      message.warning('请填写通道名称');
      return;
    }
    if (!form.port) {
      message.warning('请选择端口');
      return;
    }
    setSaving(true);
    try {
      await deviceApi.saveChannel(
        {
          name: form.name.trim(),
          protocolId: form.protocolId,
          port: form.port,
          baudRate: form.baudRate,
          dataBits: form.dataBits,
          stopBits: form.stopBits,
          parity: form.parity,
          timeoutMs: form.timeoutMs,
        },
        editId,
      );
      message.success('通道已保存');
      setModalOpen(false);
      load();
    } catch {
      /* 提示已统一 */
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (id: number) => {
    await deviceApi.deleteChannel(id);
    message.success('通道已删除');
    load();
  };

  /** 选择通道（仅已打开可用） */
  const handleSelectChannel = (id: number) => {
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
      setBuildResult(await deviceApi.buildFrame({ specId: buildProtoId, section: 'request', params }));
    } catch {
      /* 提示已统一 */
    } finally {
      setBuildLoading(false);
    }
  };

  const handleSend = async () => {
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
        await deviceApi.parseFrame({ specId: buildProtoId, section: parseSection, hex: parseHex.trim() }),
      );
    } catch {
      /* 提示已统一 */
    } finally {
      setParseLoading(false);
    }
  };

  const columns: ColumnsType<DeviceChannel> = [
    { title: '名称', dataIndex: 'name', ellipsis: true },
    {
      title: '关联协议',
      key: 'protocol',
      width: 130,
      ellipsis: true,
      render: (_, r) => protoName(r.protocolId),
    },
    {
      title: '端口',
      dataIndex: 'port',
      width: 150,
      ellipsis: true,
      render: (value: string, r) => {
        const simulated = r.simulated === 1 || value.toUpperCase() === 'SIMULATOR';
        return (
          <Tooltip title={simulated ? `${value}（内置模拟器）` : value}>
            <Space size={4}>
              <span>{value}</span>
              {simulated ? <Badge status="processing" text="内置模拟器" /> : null}
            </Space>
          </Tooltip>
        );
      },
    },
    {
      title: '串口参数',
      key: 'serial',
      width: 130,
      ellipsis: true,
      render: (_, r) => {
        const text = `${r.baudRate}/${r.dataBits}${r.parity || 'N'}/${r.stopBits}`;
        return (
          <Tooltip title={text}>
            <span>{text}</span>
          </Tooltip>
        );
      },
    },
    {
      title: '超时',
      key: 'timeout',
      width: 90,
      render: (_, r) => `${r.timeoutMs} ms`,
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 90,
      render: (value: number) =>
        value === 1 ? <Tag color="success">已连接</Tag> : <Tag>已断开</Tag>,
    },
    {
      title: '操作',
      key: 'actions',
      width: 110,
      render: (_, r) => (
        <Space size={0}>
          <Tooltip title={r.status === 1 ? '关闭通道' : '打开通道'}>
            <Button
              type="text"
              size="small"
              loading={actionId === r.id}
              icon={<PoweroffOutlined />}
              onClick={() => toggle(r)}
            />
          </Tooltip>
          <Tooltip title="编辑通道">
            <Button type="text" size="small" icon={<EditOutlined />} onClick={() => openModal(r)} />
          </Tooltip>
          <Tooltip title="删除通道">
            <Popconfirm title="确定删除该通道？" onConfirm={() => handleDelete(r.id)}>
              <Button type="text" size="small" danger icon={<DeleteOutlined />} />
            </Popconfirm>
          </Tooltip>
        </Space>
      ),
    },
  ];

  const selectedChannel = channels.find((c) => c.id === channelId);
  const parseProtoLabel =
    buildProtoId === undefined ? '未选择（请先在「组帧」页签选择协议）' : `沿用当前协议：${protoName(buildProtoId)}`;

  return (
    <Row gutter={16}>
      {/* 左：通道管理 */}
      <Col xs={24} lg={10}>
        <Card
          title="通道管理"
          style={{ borderRadius: 8 }}
          extra={
            <Button type="primary" size="small" onClick={() => openModal()}>
              新增通道
            </Button>
          }
        >
          <Table<DeviceChannel>
            rowKey="id"
            size="small"
            loading={loading}
            columns={columns}
            dataSource={channels}
            pagination={{ pageSize: 6, showTotal: (t) => `共 ${t} 条` }}
            locale={{
              emptyText: (
                <Empty
                  image={Empty.PRESENTED_IMAGE_SIMPLE}
                  description={
                    <span>
                      暂无通道
                      <div style={{ fontSize: 12, color: '#8c8c8c', marginTop: 6 }}>
                        通道 = 串口/TCP 连接配置。先选一个协议，再绑定串口或 IP，就能收发报文。
                      </div>
                    </span>
                  }
                >
                  <Button type="primary" size="large" onClick={() => openModal()}>
                    新增通道
                  </Button>
                </Empty>
              ),
            }}
          />
        </Card>
      </Col>

      {/* 右：报文收发工作台 */}
      <Col xs={24} lg={14}>
        <Card title="报文收发工作台" style={{ borderRadius: 8 }}>
          <Space direction="vertical" size={16} style={{ width: '100%' }}>
            {showNextGuide && onNext ? (
              <Alert
                type="success"
                showIcon
                message="通道已打开，下一步：创建测试方案"
                action={
                  <Button type="link" size="small" onClick={onNext}>
                    去创建 →
                  </Button>
                }
              />
            ) : null}

            <div>
              <div style={fieldLabelStyle}>通道（仅已打开的通道可收发）</div>
              <Select
                style={{ width: '100%' }}
                value={channelId}
                onChange={handleSelectChannel}
                placeholder="选择通道"
                options={channels.map((c) => ({
                  value: c.id,
                  label: `${c.name}（${c.port}）${c.status === 1 ? '' : ' · 未打开'}`,
                  disabled: c.status !== 1,
                }))}
              />
              {selectedChannel ? (
                <div style={{ marginTop: 6, fontSize: 12, color: '#8c8c8c' }}>
                  当前通道：{selectedChannel.name} · {protoName(selectedChannel.protocolId)}
                </div>
              ) : null}
            </div>

            <Tabs
              defaultActiveKey="build"
              items={[
                {
                  key: 'build',
                  label: '组帧',
                  children: (
                    <Space direction="vertical" size={12} style={{ width: '100%' }}>
                      <div style={{ fontSize: 12, color: '#8c8c8c' }}>
                        按协议 request 字段拼装十六进制报文，结果可填入「发送」页签。
                      </div>
                      <div>
                        <div style={fieldLabelStyle}>协议（取 request 字段）</div>
                        <Select
                          style={{ width: '100%' }}
                          value={buildProtoId}
                          onChange={(v) => loadFields(v)}
                          placeholder="选择协议"
                          showSearch
                          optionFilterProp="label"
                          options={protocols.map((p) => ({ value: p.id, label: p.name }))}
                        />
                      </div>
                      {fieldsLoading ? (
                        <div style={{ color: '#8c8c8c', fontSize: 12 }}>字段加载中…</div>
                      ) : buildFields.length ? (
                        <Row gutter={[12, 12]}>
                          {buildFields.map((f) => (
                            <Col span={12} key={f.name}>
                              <div style={fieldLabelStyle}>
                                {f.label || f.name}
                                {f.checksum ? (
                                  <Tag color="geekblue" style={{ marginLeft: 6 }}>
                                    校验
                                  </Tag>
                                ) : null}
                              </div>
                              {isNumericFieldType(f.type) ? (
                                <InputNumber
                                  style={{ width: '100%' }}
                                  value={params[f.name] as number | undefined}
                                  onChange={(v) => setParams((p) => ({ ...p, [f.name]: v ?? '' }))}
                                  placeholder={f.defaultValue ?? f.type}
                                />
                              ) : (
                                <Input
                                  style={{ width: '100%' }}
                                  value={String(params[f.name] ?? '')}
                                  onChange={(e) => setParams((p) => ({ ...p, [f.name]: e.target.value }))}
                                  placeholder={f.defaultValue ?? f.type}
                                />
                              )}
                            </Col>
                          ))}
                        </Row>
                      ) : (
                        <Empty
                          image={Empty.PRESENTED_IMAGE_SIMPLE}
                          description="选择协议后加载 request 字段"
                        />
                      )}
                      <div>
                        <Button
                          type="primary"
                          loading={buildLoading}
                          onClick={handleBuild}
                          disabled={!buildProtoId}
                        >
                          组帧
                        </Button>
                      </div>
                      {buildResult ? (
                        <Space direction="vertical" size={12} style={{ width: '100%' }}>
                          <HexBlock title="组帧结果" text={buildResult.hex} />
                          {buildResult.warnings.length ? (
                            <Alert
                              type="warning"
                              showIcon
                              message="组帧警告"
                              description={
                                <ul style={{ margin: 0, paddingLeft: 18 }}>
                                  {buildResult.warnings.map((w, i) => (
                                    <li key={i}>{w}</li>
                                  ))}
                                </ul>
                              }
                            />
                          ) : null}
                          <FieldsTable fields={buildResult.fields} showValue />
                        </Space>
                      ) : null}
                    </Space>
                  ),
                },
                {
                  key: 'send',
                  label: '发送',
                  children: (
                    <Space direction="vertical" size={12} style={{ width: '100%' }}>
                      <div style={{ fontSize: 12, color: '#8c8c8c' }}>
                        把报文发到当前通道，等待设备响应并解析。
                      </div>
                      <div>
                        <div style={fieldLabelStyle}>十六进制报文</div>
                        <Input.TextArea
                          rows={3}
                          value={sendHex}
                          onChange={(e) => setSendHex(e.target.value)}
                          style={{ fontFamily: HEX_FONT_FAMILY, letterSpacing: '0.08em' }}
                          placeholder="68 01 02 03 16 或 6801020316"
                        />
                        <div style={{ marginTop: 6 }}>
                          <Button
                            size="small"
                            disabled={!buildResult?.hex}
                            onClick={() => buildResult?.hex && setSendHex(buildResult.hex)}
                          >
                            填入组帧结果
                          </Button>
                        </div>
                      </div>
                      <Space wrap>
                        <InputNumber
                          addonBefore="超时"
                          addonAfter="ms"
                          style={{ width: 180 }}
                          min={100}
                          max={60000}
                          value={sendTimeout}
                          onChange={(v) => setSendTimeout(v ?? 2000)}
                        />
                        <Button type="primary" loading={sendLoading} onClick={handleSend}>
                          发送
                        </Button>
                      </Space>
                      {sendResult ? (
                        <Space direction="vertical" size={12} style={{ width: '100%' }}>
                          <Space wrap>
                            {sendResult.parseValid === false ? (
                              <Tag color="red">解析未通过</Tag>
                            ) : sendResult.parseValid === true ? (
                              <Tag color="green">解析通过</Tag>
                            ) : (
                              <Tag>未解析</Tag>
                            )}
                            <Badge
                              status={sendResult.simulated ? 'processing' : 'success'}
                              text={sendResult.simulated ? '内置模拟器' : '真实设备'}
                            />
                            <span style={{ fontSize: 12, color: '#8c8c8c' }}>
                              耗时 {sendResult.latencyMs} ms · 通道 {sendResult.channelName}
                            </span>
                          </Space>
                          <HexBlock title="请求" text={sendResult.requestHex} />
                          <HexBlock title="响应" text={sendResult.responseHex} />
                          {sendResult.parseErrors?.length || sendResult.parseWarnings?.length ? (
                            <Alert
                              type={sendResult.parseErrors?.length ? 'error' : 'warning'}
                              showIcon
                              message="解析诊断"
                              description={
                                <ul style={{ margin: 0, paddingLeft: 18 }}>
                                  {(sendResult.parseErrors ?? []).map((e, i) => (
                                    <li key={`e-${i}`} style={{ color: '#cf1322' }}>
                                      {e}
                                    </li>
                                  ))}
                                  {(sendResult.parseWarnings ?? []).map((w, i) => (
                                    <li key={`w-${i}`} style={{ color: '#d46b08' }}>
                                      {w}
                                    </li>
                                  ))}
                                </ul>
                              }
                            />
                          ) : null}
                          <FieldsTable fields={sendResult.parsed ?? []} showValue />
                        </Space>
                      ) : null}
                    </Space>
                  ),
                },
                {
                  key: 'parse',
                  label: '报文解析',
                  children: (
                    <Space direction="vertical" size={12} style={{ width: '100%' }}>
                      <div style={{ fontSize: 12, color: '#8c8c8c' }}>
                        仅本地解析一段报文，不发送到设备；协议沿用「组帧」所选。
                      </div>
                      <div>
                        <div style={fieldLabelStyle}>协议</div>
                        <div
                          style={{
                            padding: '4px 11px',
                            borderRadius: 6,
                            border: '1px solid #d9d9d9',
                            background: '#f5f5f5',
                            fontSize: 13,
                            color: '#595959',
                          }}
                        >
                          {parseProtoLabel}
                        </div>
                      </div>
                      <div>
                        <div style={fieldLabelStyle}>section</div>
                        <Select
                          style={{ width: '100%' }}
                          value={parseSection}
                          onChange={(v) => setParseSection(v)}
                          options={[
                            { value: 'request', label: 'request 请求' },
                            { value: 'response', label: 'response 响应' },
                          ]}
                        />
                      </div>
                      <div>
                        <div style={fieldLabelStyle}>十六进制报文</div>
                        <Input.TextArea
                          rows={4}
                          value={parseHex}
                          onChange={(e) => setParseHex(e.target.value)}
                          style={{ fontFamily: HEX_FONT_FAMILY, letterSpacing: '0.08em' }}
                          placeholder="粘贴十六进制报文"
                        />
                      </div>
                      <div>
                        <Button type="primary" loading={parseLoading} onClick={handleParse}>
                          解析
                        </Button>
                      </div>
                      {parseResult ? (
                        <Space direction="vertical" size={12} style={{ width: '100%' }}>
                          <Tag color={parseResult.valid ? 'green' : 'red'}>
                            {parseResult.valid ? '校验通过' : '校验未通过'}
                          </Tag>
                          {parseResult.errors.length || parseResult.warnings.length ? (
                            <Alert
                              type={parseResult.errors.length ? 'error' : 'warning'}
                              showIcon
                              message="解析诊断"
                              description={
                                <ul style={{ margin: 0, paddingLeft: 18 }}>
                                  {parseResult.errors.map((e, i) => (
                                    <li key={`e-${i}`} style={{ color: '#cf1322' }}>
                                      {e}
                                    </li>
                                  ))}
                                  {parseResult.warnings.map((w, i) => (
                                    <li key={`w-${i}`} style={{ color: '#d46b08' }}>
                                      {w}
                                    </li>
                                  ))}
                                </ul>
                              }
                            />
                          ) : null}
                          <FieldsTable fields={parseResult.fields} showValue />
                        </Space>
                      ) : null}
                    </Space>
                  ),
                },
              ]}
            />
          </Space>
        </Card>
      </Col>

      {/* 通道新增 / 编辑 */}
      <Modal
        open={modalOpen}
        title={editId ? '编辑通道' : '新增通道'}
        width={560}
        onCancel={() => setModalOpen(false)}
        onOk={save}
        okText="保存通道"
        confirmLoading={saving}
        destroyOnClose
      >
        <Space direction="vertical" size={12} style={{ width: '100%', marginTop: 12 }}>
          <div>
            <div style={fieldLabelStyle}>名称</div>
            <Input
              value={form.name}
              onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
            />
          </div>
          <div>
            <div style={fieldLabelStyle}>关联协议</div>
            <Select
              style={{ width: '100%' }}
              allowClear
              value={form.protocolId}
              onChange={(v) => setForm((f) => ({ ...f, protocolId: v }))}
              placeholder="选择协议"
              options={protocols.map((p) => ({ value: p.id, label: p.name }))}
            />
          </div>
          <div>
            <div style={fieldLabelStyle}>端口</div>
            <Select
              style={{ width: '100%' }}
              showSearch
              value={form.port}
              onChange={(v) => setForm((f) => ({ ...f, port: v }))}
              placeholder="选择端口"
              options={ports.map((p) => ({
                value: p.port,
                label: `${p.port} · ${p.description}${p.simulated ? '（内置模拟器）' : ''}`,
              }))}
            />
          </div>
          <Row gutter={12}>
            <Col span={8}>
              <div style={fieldLabelStyle}>波特率</div>
              <InputNumber
                style={{ width: '100%' }}
                min={300}
                max={921600}
                value={form.baudRate}
                onChange={(v) => setForm((f) => ({ ...f, baudRate: v ?? 9600 }))}
              />
            </Col>
            <Col span={8}>
              <div style={fieldLabelStyle}>数据位</div>
              <Select
                style={{ width: '100%' }}
                value={form.dataBits}
                onChange={(v) => setForm((f) => ({ ...f, dataBits: v }))}
                options={DATA_BIT_OPTIONS}
              />
            </Col>
            <Col span={8}>
              <div style={fieldLabelStyle}>停止位</div>
              <Select
                style={{ width: '100%' }}
                value={form.stopBits}
                onChange={(v) => setForm((f) => ({ ...f, stopBits: v }))}
                options={STOP_BIT_OPTIONS}
              />
            </Col>
          </Row>
          <Row gutter={12}>
            <Col span={12}>
              <div style={fieldLabelStyle}>校验位</div>
              <Select
                style={{ width: '100%' }}
                value={form.parity}
                onChange={(v) => setForm((f) => ({ ...f, parity: v }))}
                options={PARITY_OPTIONS}
              />
            </Col>
            <Col span={12}>
              <div style={fieldLabelStyle}>超时（ms）</div>
              <InputNumber
                style={{ width: '100%' }}
                min={100}
                max={60000}
                value={form.timeoutMs}
                onChange={(v) => setForm((f) => ({ ...f, timeoutMs: v ?? 2000 }))}
              />
            </Col>
          </Row>
        </Space>
      </Modal>
    </Row>
  );
}