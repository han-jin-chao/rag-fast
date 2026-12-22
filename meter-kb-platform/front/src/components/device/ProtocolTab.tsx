import { useCallback, useEffect, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Col,
  Empty,
  Input,
  Modal,
  Popconfirm,
  Row,
  Select,
  Space,
  Table,
  Tag,
  Upload,
  message,
} from 'antd';
import { DeleteOutlined, EditOutlined, EyeOutlined, PlusOutlined, UploadOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { deviceApi } from '../../api/device';
import type { DeviceField, DeviceProtocol } from '../../api/device';
import { FieldsTable, HEX_FONT_FAMILY, fmtTime, unwrapData } from './common';

/** 协议字段定义（request / response） */
type ProtocolFields = {
  name: string;
  endian: string;
  request: DeviceField[];
  response: DeviceField[];
};

/** 设备说明书 AI 解析结果 */
type ParsedProtocol = {
  docName: string;
  text: string;
  spec: string | null;
  name: string;
  transport: string;
  endian: string;
  errors: string[];
  warnings: string[];
  rawAdvice?: string;
};

const TRANSPORT_OPTIONS = [
  { value: 'SERIAL', label: '串口 SERIAL' },
  { value: 'TCP', label: 'TCP' },
];

const ENDIAN_OPTIONS = [
  { value: 'big', label: '大端 big' },
  { value: 'little', label: '小端 little' },
];

/** 从 spec JSON 中解析字节序 */
function endianOf(spec?: string): string {
  if (!spec) return '—';
  try {
    const obj = JSON.parse(spec) as { endian?: string };
    return obj.endian || '—';
  } catch {
    return '—';
  }
}

/** 协议状态归一化展示 */
function StatusTag({ value }: { value: string }) {
  const on = ['1', 'ACTIVE', 'ENABLED', 'ON', 'TRUE'].includes(String(value).toUpperCase());
  return <Tag color={on ? 'green' : 'default'}>{on ? '启用' : '停用'}</Tag>;
}

/** Tab1：协议管理（说明书导入 + AI 解析 + 字段查看 + 增删改） */
export default function ProtocolTab() {
  const [list, setList] = useState<DeviceProtocol[]>([]);
  const [loading, setLoading] = useState(false);
  const [keyword, setKeyword] = useState('');

  const [importing, setImporting] = useState(false);
  const [parsed, setParsed] = useState<ParsedProtocol | null>(null);
  const [parseForm, setParseForm] = useState({ name: '', transport: 'SERIAL', endian: 'big', spec: '' });
  const [savingParse, setSavingParse] = useState(false);

  const [editOpen, setEditOpen] = useState(false);
  const [editId, setEditId] = useState<number | undefined>(undefined);
  const [editForm, setEditForm] = useState({
    name: '',
    transport: 'SERIAL',
    endian: 'big',
    spec: '',
    docName: '',
  });
  const [editSaving, setEditSaving] = useState(false);

  const [fieldsOpen, setFieldsOpen] = useState(false);
  const [fieldsProto, setFieldsProto] = useState<DeviceProtocol | null>(null);
  const [fieldsData, setFieldsData] = useState<ProtocolFields | null>(null);
  const [fieldsLoading, setFieldsLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setList(await deviceApi.protocols(keyword || undefined));
    } catch {
      /* 请求拦截器已统一提示 */
    } finally {
      setLoading(false);
    }
  }, [keyword]);

  useEffect(() => {
    load();
  }, [load]);

  /** 导入设备说明书：上传后弹出 AI 解析结果 */
  const handleImport = async (file: File) => {
    setImporting(true);
    try {
      const res = await unwrapData<ParsedProtocol>(deviceApi.parseProtocol(file));
      setParseForm({
        name: res.name || '',
        transport: res.transport || 'SERIAL',
        endian: res.endian || 'big',
        spec: res.spec ?? '',
      });
      setParsed(res);
    } catch {
      /* 提示已统一 */
    } finally {
      setImporting(false);
    }
  };

  /** 保存 AI 解析出的协议 */
  const saveParsed = async () => {
    if (!parseForm.name.trim()) {
      message.warning('请填写协议名称');
      return;
    }
    setSavingParse(true);
    try {
      await deviceApi.saveProtocol({
        name: parseForm.name.trim(),
        transport: parseForm.transport,
        spec: parseForm.spec,
        docName: parsed?.docName || undefined,
      });
      message.success('协议已保存');
      setParsed(null);
      load();
    } catch {
      /* 提示已统一 */
    } finally {
      setSavingParse(false);
    }
  };

  /** 打开新增 / 编辑表单 */
  const openEdit = (record?: DeviceProtocol) => {
    if (record) {
      setEditId(record.id);
      setEditForm({
        name: record.name,
        transport: record.transport || 'SERIAL',
        endian: endianOf(record.spec) === '—' ? 'big' : endianOf(record.spec),
        spec: record.spec || '',
        docName: record.docName || '',
      });
    } else {
      setEditId(undefined);
      setEditForm({ name: '', transport: 'SERIAL', endian: 'big', spec: '', docName: '' });
    }
    setEditOpen(true);
  };

  const saveEdit = async () => {
    if (!editForm.name.trim()) {
      message.warning('请填写协议名称');
      return;
    }
    setEditSaving(true);
    try {
      await deviceApi.saveProtocol(
        {
          name: editForm.name.trim(),
          transport: editForm.transport,
          spec: editForm.spec,
          docName: editForm.docName || undefined,
        },
        editId,
      );
      message.success('协议已保存');
      setEditOpen(false);
      load();
    } catch {
      /* 提示已统一 */
    } finally {
      setEditSaving(false);
    }
  };

  const handleDelete = async (id: number) => {
    await deviceApi.deleteProtocol(id);
    message.success('协议已删除');
    load();
  };

  /** 查看协议 request / response 字段 */
  const viewFields = async (record: DeviceProtocol) => {
    setFieldsProto(record);
    setFieldsData(null);
    setFieldsLoading(true);
    setFieldsOpen(true);
    try {
      setFieldsData(await deviceApi.protocolFields(record.id, 'request'));
    } catch {
      setFieldsOpen(false);
    } finally {
      setFieldsLoading(false);
    }
  };

  const columns: ColumnsType<DeviceProtocol> = [
    { title: '名称', dataIndex: 'name', ellipsis: true },
    {
      title: '来源文档',
      dataIndex: 'docName',
      width: 180,
      ellipsis: true,
      render: (value?: string) => value || '—',
    },
    {
      title: '传输方式',
      dataIndex: 'transport',
      width: 110,
      render: (value: string) => (
        <Tag color={value === 'TCP' ? 'geekblue' : 'blue'}>{value || '—'}</Tag>
      ),
    },
    {
      title: '字节序',
      key: 'endian',
      width: 100,
      render: (_, record) => <Tag>{endianOf(record.spec)}</Tag>,
    },
    { title: '状态', dataIndex: 'status', width: 90, render: (value: string) => <StatusTag value={value} /> },
    {
      title: '创建时间',
      dataIndex: 'createTime',
      width: 170,
      render: (value?: string) => fmtTime(value),
    },
    {
      title: '操作',
      key: 'actions',
      width: 210,
      render: (_, record) => (
        <Space size={0}>
          <Button type="link" size="small" icon={<EyeOutlined />} onClick={() => viewFields(record)}>
            查看字段
          </Button>
          <Button type="link" size="small" icon={<EditOutlined />} onClick={() => openEdit(record)}>
            编辑
          </Button>
          <Popconfirm title="确定删除该协议？" onConfirm={() => handleDelete(record.id)}>
            <Button type="link" size="small" danger icon={<DeleteOutlined />}>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  return (
    <Card style={{ borderRadius: 8 }}>
      <Space style={{ width: '100%', marginBottom: 16 }} wrap>
        <Input.Search
          allowClear
          placeholder="搜索协议名称 / 来源文档"
          value={keyword}
          onChange={(e) => setKeyword(e.target.value)}
          onSearch={() => load()}
          style={{ width: 260 }}
        />
        <div style={{ flex: 1 }} />
        <Upload
          accept=".pdf,.docx,.doc,.txt,.md,.xlsx,.xls"
          showUploadList={false}
          beforeUpload={(file) => {
            void handleImport(file);
            return false;
          }}
        >
          <Button type="primary" icon={<UploadOutlined />} loading={importing}>
            导入设备说明书
          </Button>
        </Upload>
        <Button icon={<PlusOutlined />} onClick={() => openEdit()}>
          新增协议
        </Button>
      </Space>

      <Table<DeviceProtocol>
        rowKey="id"
        loading={loading}
        columns={columns}
        dataSource={list}
        pagination={{ pageSize: 8, showTotal: (t) => `共 ${t} 条` }}
        locale={{
          emptyText: (
            <Empty
              image={Empty.PRESENTED_IMAGE_SIMPLE}
              description="暂无协议，可导入设备说明书或手动新增"
            />
          ),
        }}
      />

      {/* AI 解析结果 */}
      <Modal
        open={!!parsed}
        title="AI 解析结果"
        width={720}
        onCancel={() => setParsed(null)}
        onOk={saveParsed}
        okText="保存协议"
        confirmLoading={savingParse}
        destroyOnClose
      >
        <Space direction="vertical" size={12} style={{ width: '100%', marginTop: 12 }}>
          {parsed ? (
            <Alert
              type={parsed.errors.length ? 'error' : parsed.warnings.length ? 'warning' : 'success'}
              showIcon
              message="解析诊断"
              description={
                <ul style={{ margin: 0, paddingLeft: 18 }}>
                  {parsed.errors.map((e, i) => (
                    <li key={`e-${i}`} style={{ color: '#cf1322' }}>
                      错误：{e}
                    </li>
                  ))}
                  {parsed.warnings.map((w, i) => (
                    <li key={`w-${i}`} style={{ color: '#d46b08' }}>
                      警告：{w}
                    </li>
                  ))}
                  {parsed.errors.length === 0 && parsed.warnings.length === 0 ? (
                    <li style={{ color: '#389e0d' }}>未发现问题</li>
                  ) : null}
                </ul>
              }
            />
          ) : null}
          <div>
            <div style={{ color: '#8c8c8c', fontSize: 12, marginBottom: 4 }}>协议名称</div>
            <Input
              value={parseForm.name}
              onChange={(e) => setParseForm((p) => ({ ...p, name: e.target.value }))}
              placeholder="例如：Modbus-RTU 电表协议"
            />
          </div>
          <Row gutter={12}>
            <Col span={12}>
              <div style={{ color: '#8c8c8c', fontSize: 12, marginBottom: 4 }}>传输方式</div>
              <Select
                style={{ width: '100%' }}
                value={parseForm.transport}
                onChange={(v) => setParseForm((p) => ({ ...p, transport: v }))}
                options={TRANSPORT_OPTIONS}
              />
            </Col>
            <Col span={12}>
              <div style={{ color: '#8c8c8c', fontSize: 12, marginBottom: 4 }}>字节序</div>
              <Select
                style={{ width: '100%' }}
                value={parseForm.endian}
                onChange={(v) => setParseForm((p) => ({ ...p, endian: v }))}
                options={ENDIAN_OPTIONS}
              />
            </Col>
          </Row>
          <div>
            <div style={{ color: '#8c8c8c', fontSize: 12, marginBottom: 4 }}>协议 spec JSON</div>
            <Input.TextArea
              rows={8}
              value={parseForm.spec}
              onChange={(e) => setParseForm((p) => ({ ...p, spec: e.target.value }))}
              style={{ fontFamily: HEX_FONT_FAMILY, fontSize: 12 }}
              placeholder='{"endian":"big","request":[{"name":"addr","offset":0,"length":1,"type":"uint8"}]}'
            />
          </div>
        </Space>
      </Modal>

      {/* 新增 / 编辑协议 */}
      <Modal
        open={editOpen}
        title={editId ? '编辑协议' : '新增协议'}
        width={720}
        onCancel={() => setEditOpen(false)}
        onOk={saveEdit}
        okText="保存协议"
        confirmLoading={editSaving}
        destroyOnClose
      >
        <Space direction="vertical" size={12} style={{ width: '100%', marginTop: 12 }}>
          <div>
            <div style={{ color: '#8c8c8c', fontSize: 12, marginBottom: 4 }}>协议名称</div>
            <Input
              value={editForm.name}
              onChange={(e) => setEditForm((p) => ({ ...p, name: e.target.value }))}
            />
          </div>
          <Row gutter={12}>
            <Col span={12}>
              <div style={{ color: '#8c8c8c', fontSize: 12, marginBottom: 4 }}>传输方式</div>
              <Select
                style={{ width: '100%' }}
                value={editForm.transport}
                onChange={(v) => setEditForm((p) => ({ ...p, transport: v }))}
                options={TRANSPORT_OPTIONS}
              />
            </Col>
            <Col span={12}>
              <div style={{ color: '#8c8c8c', fontSize: 12, marginBottom: 4 }}>字节序</div>
              <Select
                style={{ width: '100%' }}
                value={editForm.endian}
                onChange={(v) => setEditForm((p) => ({ ...p, endian: v }))}
                options={ENDIAN_OPTIONS}
              />
            </Col>
          </Row>
          <div>
            <div style={{ color: '#8c8c8c', fontSize: 12, marginBottom: 4 }}>
              协议 spec JSON（可粘贴手动录入）
            </div>
            <Input.TextArea
              rows={10}
              value={editForm.spec}
              onChange={(e) => setEditForm((p) => ({ ...p, spec: e.target.value }))}
              style={{ fontFamily: HEX_FONT_FAMILY, fontSize: 12 }}
              placeholder='{"endian":"big","request":[],"response":[]}'
            />
          </div>
        </Space>
      </Modal>

      {/* 字段定义查看 */}
      <Modal
        open={fieldsOpen}
        title={`字段定义：${fieldsProto?.name ?? ''}`}
        width={880}
        footer={null}
        onCancel={() => setFieldsOpen(false)}
      >
        {fieldsLoading ? (
          <div style={{ padding: '24px 0', textAlign: 'center', color: '#8c8c8c' }}>加载中…</div>
        ) : (
          <Space direction="vertical" size={16} style={{ width: '100%' }}>
            <div>
              <Space style={{ marginBottom: 8 }}>
                <Tag color="blue">request 请求字段</Tag>
                {fieldsData?.endian ? <Tag>字节序 {fieldsData.endian}</Tag> : null}
              </Space>
              <FieldsTable fields={fieldsData?.request ?? []} />
            </div>
            <div>
              <div style={{ marginBottom: 8 }}>
                <Tag color="geekblue">response 响应字段</Tag>
              </div>
              <FieldsTable fields={fieldsData?.response ?? []} />
            </div>
          </Space>
        )}
      </Modal>
    </Card>
  );
}
