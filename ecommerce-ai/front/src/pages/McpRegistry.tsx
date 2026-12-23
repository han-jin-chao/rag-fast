import { useEffect, useState } from 'react';
import {
  Button,
  Card,
  Col,
  Descriptions,
  Empty,
  Form,
  Input,
  Modal,
  Popconfirm,
  Row,
  Select,
  Space,
  Statistic,
  Table,
  Tabs,
  Tag,
  message,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { PlusOutlined } from '@ant-design/icons';
import { mcpRegistryApi } from '../api';
import type { McpCallLog, McpRegistryItem } from '../api/types';

interface RegistryForm {
  serverName: string;
  displayName?: string;
  transport: string;
  endpoint?: string;
  protocolVersion?: string;
  authType: string;
  tools?: string;
}

const TRANSPORT_OPTIONS = [
  { label: 'stdio', value: 'stdio' },
  { label: 'streamable_http', value: 'streamable_http' },
];

const AUTH_OPTIONS = [
  { label: 'none', value: 'none' },
  { label: 'bearer', value: 'bearer' },
];

/** 从 Record 中按候选 key 读取数字（容错后端字段命名差异） */
const pickNum = (o: Record<string, unknown>, keys: string[]): number | undefined => {
  for (const k of keys) {
    const v = o[k];
    if (typeof v === 'number') return v;
    if (typeof v === 'string' && v.trim() !== '' && !Number.isNaN(Number(v))) return Number(v);
  }
  return undefined;
};

/** 从 Record 中按候选 key 读取字符串 */
const pickStr = (o: Record<string, unknown>, keys: string[]): string => {
  for (const k of keys) {
    const v = o[k];
    if (typeof v === 'string' && v !== '') return v;
    if (typeof v === 'number') return String(v);
  }
  return '-';
};

/** 从 Record 中按候选 key 读取对象数组 */
const pickArr = (o: Record<string, unknown>, keys: string[]): Record<string, unknown>[] => {
  for (const k of keys) {
    const v = o[k];
    if (Array.isArray(v)) return v as Record<string, unknown>[];
  }
  return [];
};

/** MCP 注册中心：服务注册 / 调用日志 / 调用统计 */
export default function McpRegistry() {
  const [rows, setRows] = useState<McpRegistryItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [editing, setEditing] = useState<McpRegistryItem | null>(null);
  const [form] = Form.useForm<RegistryForm>();

  const [logs, setLogs] = useState<McpCallLog[]>([]);
  const [logTotal, setLogTotal] = useState(0);
  const [logPage, setLogPage] = useState(1);
  const [logLoading, setLogLoading] = useState(false);
  const [logFilter, setLogFilter] = useState('');

  const [stats, setStats] = useState<Record<string, unknown> | null>(null);
  const [statsLoading, setStatsLoading] = useState(false);

  const loadRegistry = async () => {
    setLoading(true);
    try {
      const data = await mcpRegistryApi.list();
      // 后端返回数组（注册清单），兼容旧契约的 {servers: []} 结构
      const raw = Array.isArray(data) ? data : (data as Record<string, unknown>)?.servers;
      setRows(Array.isArray(raw) ? (raw as McpRegistryItem[]) : []);
    } catch {
      // 拦截器已提示
    } finally {
      setLoading(false);
    }
  };

  const loadLogs = async (p = 1, name = logFilter) => {
    setLogLoading(true);
    try {
      const data = await mcpRegistryApi.calls({
        serverName: name || undefined,
        page: p,
        size: 10,
      });
      setLogs(data.records);
      setLogTotal(data.total);
      setLogPage(p);
    } catch {
      // 拦截器已提示
    } finally {
      setLogLoading(false);
    }
  };

  const loadStats = async () => {
    setStatsLoading(true);
    try {
      setStats(await mcpRegistryApi.stats());
    } catch {
      // 拦截器已提示
    } finally {
      setStatsLoading(false);
    }
  };

  useEffect(() => {
    loadRegistry();
    loadLogs(1);
    loadStats();
  }, []);

  const openCreate = () => {
    setEditing(null);
    form.resetFields();
    form.setFieldsValue({ transport: 'stdio', authType: 'none' });
    setModalOpen(true);
  };

  const openEdit = (r: McpRegistryItem) => {
    setEditing(r);
    const rawTools = r.tools;
    form.setFieldsValue({
      serverName: r.serverName,
      displayName: r.displayName,
      transport: r.transport || 'stdio',
      endpoint: r.endpoint,
      protocolVersion: r.protocolVersion,
      authType: r.authType || 'none',
      tools: typeof rawTools === 'string' ? rawTools : '',
    });
    setModalOpen(true);
  };

  const submit = async () => {
    let values: RegistryForm;
    try {
      values = await form.validateFields();
    } catch {
      return; // 校验失败
    }
    const tools = (values.tools ?? '').trim();
    const payload: Record<string, unknown> = {
      serverName: values.serverName,
      displayName: values.displayName,
      transport: values.transport,
      endpoint: values.endpoint,
      protocolVersion: values.protocolVersion,
      authType: values.authType,
      tools: tools || undefined,
      toolCount: tools ? tools.split(',').filter((t) => t.trim() !== '').length : 0,
    };
    setSubmitting(true);
    try {
      if (editing) {
        await mcpRegistryApi.update(editing.id, payload);
        message.success('已更新');
      } else {
        await mcpRegistryApi.create(payload);
        message.success('已创建');
      }
      setModalOpen(false);
      loadRegistry();
    } catch {
      // 拦截器已提示
    } finally {
      setSubmitting(false);
    }
  };

  const remove = async (r: McpRegistryItem) => {
    try {
      await mcpRegistryApi.remove(r.id);
      message.success('已删除');
      loadRegistry();
    } catch {
      // 拦截器已提示
    }
  };

  const registryColumns: ColumnsType<McpRegistryItem> = [
    { title: '服务名', dataIndex: 'serverName', key: 'serverName', width: 150 },
    { title: '显示名', dataIndex: 'displayName', key: 'displayName', width: 150 },
    {
      title: '传输',
      dataIndex: 'transport',
      key: 'transport',
      width: 140,
      render: (v: string) => <Tag color="blue">{v || '-'}</Tag>,
    },
    { title: '端点', dataIndex: 'endpoint', key: 'endpoint', ellipsis: true },
    { title: '协议版本', dataIndex: 'protocolVersion', key: 'protocolVersion', width: 110 },
    {
      title: '鉴权',
      dataIndex: 'authType',
      key: 'authType',
      width: 100,
      render: (v: string) => <Tag color={v === 'bearer' ? 'orange' : 'default'}>{v || 'none'}</Tag>,
    },
    { title: '工具数', dataIndex: 'toolCount', key: 'toolCount', width: 90 },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (v: string, r) => {
        const enabled = v ?? (r.enabled === 1 ? 'UP' : 'DOWN');
        const up = enabled === 'UP' || enabled === 'ENABLED' || enabled === 'enabled';
        return <Tag color={up ? 'green' : 'red'}>{enabled || '-'}</Tag>;
      },
    },
    {
      title: '操作',
      key: 'action',
      width: 140,
      render: (_, r) => (
        <Space size={0}>
          <Button type="link" size="small" onClick={() => openEdit(r)}>
            编辑
          </Button>
          <Popconfirm title="确认删除该服务？" onConfirm={() => remove(r)}>
            <Button type="link" size="small" danger>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  const logColumns: ColumnsType<McpCallLog> = [
    { title: '服务', dataIndex: 'serverName', key: 'serverName', width: 150 },
    { title: '工具', dataIndex: 'toolName', key: 'toolName', width: 150 },
    {
      title: '成功',
      dataIndex: 'success',
      key: 'success',
      width: 90,
      render: (v: number) => <Tag color={v === 1 ? 'green' : 'red'}>{v === 1 ? '成功' : '失败'}</Tag>,
    },
    { title: '耗时(ms)', dataIndex: 'latencyMs', key: 'latencyMs', width: 100 },
    {
      title: '错误',
      dataIndex: 'errorMsg',
      key: 'errorMsg',
      ellipsis: true,
      render: (v: string) => <span style={{ color: '#cf1322' }}>{v || '-'}</span>,
    },
    { title: '调用方', dataIndex: 'caller', key: 'caller', width: 120 },
    { title: '时间', dataIndex: 'createTime', key: 'createTime', width: 170 },
  ];

  const byServer = stats ? pickArr(stats, ['byServer', 'servers']) : [];
  const topTools = stats ? pickArr(stats, ['topTools', 'tools']) : [];

  const byServerColumns: ColumnsType<Record<string, unknown>> = [
    { title: '服务', key: 'server', render: (_, r) => pickStr(r, ['serverName', 'server', 'name']) },
    {
      title: '调用',
      key: 'calls',
      width: 110,
      render: (_, r) => pickNum(r, ['calls', 'count', 'total', 'totalCalls']) ?? '-',
    },
    {
      title: '成功',
      key: 'success',
      width: 100,
      render: (_, r) => pickNum(r, ['success', 'successCount', 'succeeded']) ?? '-',
    },
    {
      title: '失败',
      key: 'failed',
      width: 100,
      render: (_, r) => pickNum(r, ['failed', 'failCount', 'failure']) ?? '-',
    },
    {
      title: '平均耗时(ms)',
      key: 'avg',
      width: 140,
      render: (_, r) => pickNum(r, ['avgLatencyMs', 'avgMs', 'avgLatency', 'avg']) ?? '-',
    },
  ];

  const topToolsColumns: ColumnsType<Record<string, unknown>> = [
    { title: '工具', key: 'tool', render: (_, r) => pickStr(r, ['toolName', 'tool', 'name']) },
    {
      title: '调用',
      key: 'calls',
      width: 140,
      render: (_, r) => pickNum(r, ['calls', 'count', 'total', 'totalCalls']) ?? '-',
    },
  ];

  const registeredCount = stats
    ? pickNum(stats, ['registeredCount', 'registryCount', 'serverCount', 'total', 'count'])
    : undefined;
  const totalCalls = stats ? pickNum(stats, ['totalCalls', 'calls', 'callCount', 'total']) : undefined;
  const successCount = stats ? pickNum(stats, ['success', 'successCount', 'succeeded']) : undefined;
  const failedCount = stats ? pickNum(stats, ['failed', 'failCount', 'failure']) : undefined;
  const avgLatency = stats
    ? pickNum(stats, ['avgLatencyMs', 'avgMs', 'avgLatency', 'averageLatencyMs'])
    : undefined;

  const tabItems = [
    {
      key: 'registry',
      label: '服务注册',
      children: (
        <Card
          className="enterprise-card"
          extra={
            <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
              新增服务
            </Button>
          }
        >
          <Table<McpRegistryItem>
            rowKey="id"
            loading={loading}
            dataSource={rows}
            columns={registryColumns}
            pagination={false}
            locale={{ emptyText: <Empty description="暂无注册服务" /> }}
          />
        </Card>
      ),
    },
    {
      key: 'logs',
      label: '调用日志',
      children: (
        <Card className="enterprise-card">
          <Space style={{ marginBottom: 12 }} wrap>
            <Input.Search
              allowClear
              placeholder="按服务名过滤"
              value={logFilter}
              onChange={(e) => setLogFilter(e.target.value)}
              onSearch={() => loadLogs(1)}
              style={{ width: 240 }}
            />
            <Button onClick={() => loadLogs(logPage)}>刷新</Button>
          </Space>
          <Table<McpCallLog>
            rowKey="id"
            loading={logLoading}
            dataSource={logs}
            columns={logColumns}
            pagination={{
              current: logPage,
              pageSize: 10,
              total: logTotal,
              showTotal: (t) => `共 ${t} 条`,
              onChange: (p) => loadLogs(p),
            }}
            locale={{ emptyText: <Empty description="暂无调用日志" /> }}
          />
        </Card>
      ),
    },
    {
      key: 'stats',
      label: '调用统计',
      children: (
        <>
          <Row gutter={[16, 16]}>
            {[
              { title: '注册数', value: registeredCount },
              { title: '调用总量', value: totalCalls },
              { title: '成功', value: successCount },
              { title: '失败', value: failedCount },
              { title: '平均耗时(ms)', value: avgLatency },
            ].map((k) => (
              <Col xs={12} sm={8} lg={4} key={k.title}>
                <Card className="enterprise-card">
                  <Statistic title={k.title} value={k.value ?? 0} loading={statsLoading} />
                </Card>
              </Col>
            ))}
          </Row>
          <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
            <Col xs={24} lg={12}>
              <Card title="按服务统计" className="enterprise-card">
                <Table<Record<string, unknown>>
                  rowKey={(_r, i) => `srv-${i}`}
                  size="small"
                  dataSource={byServer}
                  columns={byServerColumns}
                  pagination={false}
                  locale={{ emptyText: <Empty description="暂无数据" /> }}
                />
              </Card>
            </Col>
            <Col xs={24} lg={12}>
              <Card title="热门工具" className="enterprise-card">
                <Table<Record<string, unknown>>
                  rowKey={(_r, i) => `tool-${i}`}
                  size="small"
                  dataSource={topTools}
                  columns={topToolsColumns}
                  pagination={false}
                  locale={{ emptyText: <Empty description="暂无数据" /> }}
                />
              </Card>
            </Col>
          </Row>
          {stats ? (
            <Card title="原始统计" className="enterprise-card" style={{ marginTop: 16 }}>
              <Descriptions column={1} size="small" bordered>
                {Object.entries(stats)
                  .filter(([k]) => k !== 'byServer' && k !== 'topTools')
                  .map(([k, v]) => (
                    <Descriptions.Item label={k} key={k}>
                      {typeof v === 'object' && v !== null ? JSON.stringify(v) : String(v ?? '-')}
                    </Descriptions.Item>
                  ))}
              </Descriptions>
            </Card>
          ) : null}
        </>
      ),
    },
  ];

  return (
    <div>
      <div style={{ marginBottom: 12 }}>
        <span className="page-hero-title">MCP 注册中心</span>
      </div>
      <Tabs items={tabItems} />

      <Modal
        title={editing ? '编辑服务' : '新增服务'}
        open={modalOpen}
        onCancel={() => setModalOpen(false)}
        onOk={submit}
        confirmLoading={submitting}
        destroyOnClose
      >
        <Form form={form} layout="vertical">
          <Form.Item
            name="serverName"
            label="服务名"
            rules={[{ required: true, message: '请输入服务名' }]}
          >
            <Input placeholder="如 weather-mcp" />
          </Form.Item>
          <Form.Item name="displayName" label="显示名">
            <Input placeholder="展示名称" />
          </Form.Item>
          <Form.Item name="transport" label="传输" rules={[{ required: true }]}>
            <Select options={TRANSPORT_OPTIONS} />
          </Form.Item>
          <Form.Item name="endpoint" label="端点">
            <Input placeholder="命令或 URL" />
          </Form.Item>
          <Form.Item name="protocolVersion" label="协议版本">
            <Input placeholder="如 2024-11-05" />
          </Form.Item>
          <Form.Item name="authType" label="鉴权" rules={[{ required: true }]}>
            <Select options={AUTH_OPTIONS} />
          </Form.Item>
          <Form.Item name="tools" label="工具">
            <Input.TextArea rows={4} placeholder="逗号分隔，如 search,query" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}