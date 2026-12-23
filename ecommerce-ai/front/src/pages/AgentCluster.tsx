import { useEffect, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Col,
  Descriptions,
  Empty,
  Form,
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
  message,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { PlusOutlined } from '@ant-design/icons';
import { clusterApi } from '../api';
import type { ClusterDispatchResult, ClusterNode, ClusterRoute } from '../api/types';

interface NodeForm {
  nodeCode: string;
  nodeName?: string;
  agentRole?: string;
  endpoint?: string;
  version?: string;
  weight?: number;
}

interface RouteForm {
  routeKey: string;
  strategy?: string;
  fallbackRole?: string;
}

interface DispatchForm {
  routeKey: string;
  task?: string;
}

const STRATEGY_OPTIONS = [
  { label: 'ROUND_ROBIN', value: 'ROUND_ROBIN' },
  { label: 'WEIGHTED_RANDOM', value: 'WEIGHTED_RANDOM' },
  { label: 'LEAST_USED', value: 'LEAST_USED' },
];

const STATUS_COLOR: Record<string, string> = {
  UP: 'green',
  DOWN: 'red',
};

/** 从 Record 中按候选 key 读取数字（容错后端字段命名差异） */
const pickNum = (o: Record<string, unknown>, keys: string[]): number | undefined => {
  for (const k of keys) {
    const v = o[k];
    if (typeof v === 'number') return v;
    if (typeof v === 'string' && v.trim() !== '' && !Number.isNaN(Number(v))) return Number(v);
  }
  return undefined;
};

/** Agent 集群：节点管理 / 路由规则 / 派发与统计 */
export default function AgentCluster() {
  const [nodes, setNodes] = useState<ClusterNode[]>([]);
  const [nodeTotal, setNodeTotal] = useState(0);
  const [nodePage, setNodePage] = useState(1);
  const [nodeLoading, setNodeLoading] = useState(false);
  const [nodeModal, setNodeModal] = useState(false);
  const [nodeSubmitting, setNodeSubmitting] = useState(false);
  const [editingNode, setEditingNode] = useState<ClusterNode | null>(null);
  const [nodeForm] = Form.useForm<NodeForm>();

  const [routes, setRoutes] = useState<ClusterRoute[]>([]);
  const [routeLoading, setRouteLoading] = useState(false);
  const [routeModal, setRouteModal] = useState(false);
  const [routeSubmitting, setRouteSubmitting] = useState(false);
  const [editingRoute, setEditingRoute] = useState<ClusterRoute | null>(null);
  const [routeForm] = Form.useForm<RouteForm>();

  const [dispatchForm] = Form.useForm<DispatchForm>();
  const [dispatching, setDispatching] = useState(false);
  const [dispatchResult, setDispatchResult] = useState<ClusterDispatchResult | null>(null);
  const [stats, setStats] = useState<Record<string, unknown> | null>(null);
  const [statsLoading, setStatsLoading] = useState(false);

  const loadNodes = async (p = 1) => {
    setNodeLoading(true);
    try {
      const data = await clusterApi.nodes({ page: p, size: 10 });
      setNodes(data.records);
      setNodeTotal(data.total);
      setNodePage(p);
    } catch {
      // 拦截器已提示
    } finally {
      setNodeLoading(false);
    }
  };

  const loadRoutes = async () => {
    setRouteLoading(true);
    try {
      setRoutes(await clusterApi.routes());
    } catch {
      // 拦截器已提示
    } finally {
      setRouteLoading(false);
    }
  };

  const loadStats = async () => {
    setStatsLoading(true);
    try {
      setStats(await clusterApi.stats());
    } catch {
      // 拦截器已提示
    } finally {
      setStatsLoading(false);
    }
  };

  useEffect(() => {
    loadNodes(1);
    loadRoutes();
    loadStats();
  }, []);

  const openCreateNode = () => {
    setEditingNode(null);
    nodeForm.resetFields();
    nodeForm.setFieldsValue({ weight: 1 });
    setNodeModal(true);
  };

  const openEditNode = (r: ClusterNode) => {
    setEditingNode(r);
    nodeForm.setFieldsValue({
      nodeCode: r.nodeCode,
      nodeName: r.nodeName,
      agentRole: r.agentRole,
      endpoint: r.endpoint,
      version: r.version,
      weight: r.weight,
    });
    setNodeModal(true);
  };

  const submitNode = async () => {
    let values: NodeForm;
    try {
      values = await nodeForm.validateFields();
    } catch {
      return; // 校验失败
    }
    const payload: Record<string, unknown> = {
      nodeCode: values.nodeCode,
      nodeName: values.nodeName,
      agentRole: values.agentRole,
      endpoint: values.endpoint,
      version: values.version,
      weight: values.weight,
    };
    setNodeSubmitting(true);
    try {
      if (editingNode) {
        await clusterApi.updateNode(editingNode.id, payload);
        message.success('已更新');
      } else {
        await clusterApi.createNode(payload);
        message.success('已创建');
      }
      setNodeModal(false);
      loadNodes(nodePage);
      loadStats();
    } catch {
      // 拦截器已提示
    } finally {
      setNodeSubmitting(false);
    }
  };

  const removeNode = async (r: ClusterNode) => {
    try {
      await clusterApi.removeNode(r.id);
      message.success('已删除');
      loadNodes(nodePage);
      loadStats();
    } catch {
      // 拦截器已提示
    }
  };

  const sendHeartbeat = async (r: ClusterNode) => {
    try {
      await clusterApi.heartbeat(r.nodeCode);
      message.success(`已向 ${r.nodeCode} 发送心跳`);
      loadNodes(nodePage);
    } catch {
      // 拦截器已提示
    }
  };

  const openCreateRoute = () => {
    setEditingRoute(null);
    routeForm.resetFields();
    routeForm.setFieldsValue({ strategy: 'ROUND_ROBIN' });
    setRouteModal(true);
  };

  const openEditRoute = (r: ClusterRoute) => {
    setEditingRoute(r);
    routeForm.setFieldsValue({
      routeKey: r.routeKey,
      strategy: r.strategy,
      fallbackRole: r.fallbackRole,
    });
    setRouteModal(true);
  };

  const submitRoute = async () => {
    let values: RouteForm;
    try {
      values = await routeForm.validateFields();
    } catch {
      return; // 校验失败
    }
    const payload: Record<string, unknown> = {
      routeKey: values.routeKey,
      strategy: values.strategy,
      fallbackRole: values.fallbackRole,
    };
    setRouteSubmitting(true);
    try {
      if (editingRoute) {
        await clusterApi.updateRoute(editingRoute.id, payload);
        message.success('已更新');
      } else {
        await clusterApi.createRoute(payload);
        message.success('已创建');
      }
      setRouteModal(false);
      loadRoutes();
    } catch {
      // 拦截器已提示
    } finally {
      setRouteSubmitting(false);
    }
  };

  const removeRoute = async (r: ClusterRoute) => {
    try {
      await clusterApi.removeRoute(r.id);
      message.success('已删除');
      loadRoutes();
    } catch {
      // 拦截器已提示
    }
  };

  const submitDispatch = async () => {
    let values: DispatchForm;
    try {
      values = await dispatchForm.validateFields();
    } catch {
      return; // 校验失败
    }
    setDispatching(true);
    try {
      const result = await clusterApi.dispatch({
        routeKey: values.routeKey,
        task: values.task || undefined,
      });
      setDispatchResult(result);
      loadStats();
    } catch {
      // 拦截器已提示
    } finally {
      setDispatching(false);
    }
  };

  const nodeColumns: ColumnsType<ClusterNode> = [
    { title: '节点编码', dataIndex: 'nodeCode', key: 'nodeCode', width: 140 },
    { title: '名称', dataIndex: 'nodeName', key: 'nodeName', width: 140 },
    { title: '角色', dataIndex: 'agentRole', key: 'agentRole', width: 130 },
    { title: '端点', dataIndex: 'endpoint', key: 'endpoint', ellipsis: true },
    { title: '版本', dataIndex: 'version', key: 'version', width: 100 },
    { title: '权重', dataIndex: 'weight', key: 'weight', width: 90 },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (v: string) => <Tag color={STATUS_COLOR[v] ?? 'default'}>{v || '-'}</Tag>,
    },
    { title: '最后心跳', dataIndex: 'lastHeartbeat', key: 'lastHeartbeat', width: 170 },
    {
      title: '操作',
      key: 'action',
      width: 220,
      render: (_, r) => (
        <Space size={0}>
          <Button type="link" size="small" onClick={() => sendHeartbeat(r)}>
            发送心跳
          </Button>
          <Button type="link" size="small" onClick={() => openEditNode(r)}>
            编辑
          </Button>
          <Popconfirm title="确认删除该节点？" onConfirm={() => removeNode(r)}>
            <Button type="link" size="small" danger>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  const routeColumns: ColumnsType<ClusterRoute> = [
    { title: '路由标识', dataIndex: 'routeKey', key: 'routeKey', width: 160 },
    { title: '策略', dataIndex: 'strategy', key: 'strategy', width: 180 },
    { title: '回退角色', dataIndex: 'fallbackRole', key: 'fallbackRole', width: 140, render: (v: string) => v || '-' },
    {
      title: '启用',
      dataIndex: 'enabled',
      key: 'enabled',
      width: 100,
      render: (v: number) => <Tag color={v === 1 ? 'green' : 'default'}>{v === 1 ? '启用' : '停用'}</Tag>,
    },
    {
      title: '操作',
      key: 'action',
      width: 140,
      render: (_, r) => (
        <Space size={0}>
          <Button type="link" size="small" onClick={() => openEditRoute(r)}>
            编辑
          </Button>
          <Popconfirm title="确认删除该路由？" onConfirm={() => removeRoute(r)}>
            <Button type="link" size="small" danger>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  const totalNodes = stats ? pickNum(stats, ['totalNodes', 'nodeCount', 'total', 'count']) : undefined;
  const upNodes = stats ? pickNum(stats, ['up', 'upCount', 'upNodes']) : undefined;
  const downNodes = stats ? pickNum(stats, ['down', 'downCount', 'downNodes']) : undefined;
  const hourCalls = stats
    ? pickNum(stats, ['lastHourCalls', 'callsLastHour', 'hourCalls', 'last1hCalls'])
    : undefined;
  const successRate = stats ? pickNum(stats, ['successRate', 'successRatio']) : undefined;
  const routeCount = stats ? pickNum(stats, ['routeCount', 'routes', 'totalRoutes']) : undefined;

  const tabItems = [
    {
      key: 'nodes',
      label: '节点管理',
      children: (
        <Card
          className="enterprise-card"
          extra={
            <Button type="primary" icon={<PlusOutlined />} onClick={openCreateNode}>
              新增节点
            </Button>
          }
        >
          <Table<ClusterNode>
            rowKey="id"
            loading={nodeLoading}
            dataSource={nodes}
            columns={nodeColumns}
            pagination={{
              current: nodePage,
              pageSize: 10,
              total: nodeTotal,
              showTotal: (t) => `共 ${t} 个节点`,
              onChange: (p) => loadNodes(p),
            }}
            locale={{ emptyText: <Empty description="暂无节点" /> }}
          />
        </Card>
      ),
    },
    {
      key: 'routes',
      label: '路由规则',
      children: (
        <Card
          className="enterprise-card"
          extra={
            <Button type="primary" icon={<PlusOutlined />} onClick={openCreateRoute}>
              新增路由
            </Button>
          }
        >
          <Table<ClusterRoute>
            rowKey="id"
            loading={routeLoading}
            dataSource={routes}
            columns={routeColumns}
            pagination={false}
            locale={{ emptyText: <Empty description="暂无路由规则" /> }}
          />
        </Card>
      ),
    },
    {
      key: 'dispatch',
      label: '派发与统计',
      children: (
        <>
          <Card title="任务派发" className="enterprise-card">
            <Form form={dispatchForm} layout="vertical">
              <Row gutter={16}>
                <Col xs={24} md={10}>
                  <Form.Item
                    name="routeKey"
                    label="路由标识"
                    rules={[{ required: true, message: '请输入路由标识' }]}
                  >
                    <Input placeholder="如 support" />
                  </Form.Item>
                </Col>
                <Col xs={24} md={10}>
                  <Form.Item name="task" label="任务">
                    <Input.TextArea rows={2} placeholder="待派发的任务描述" />
                  </Form.Item>
                </Col>
                <Col xs={24} md={4} style={{ textAlign: 'right' }}>
                  <Button type="primary" loading={dispatching} onClick={submitDispatch} style={{ marginTop: 30 }}>
                    派发
                  </Button>
                </Col>
              </Row>
            </Form>
            {dispatchResult ? (
              <Alert
                type="success"
                showIcon
                message="派发成功"
                description={
                  <Descriptions column={2} size="small">
                    <Descriptions.Item label="节点编码">{dispatchResult.nodeCode || '-'}</Descriptions.Item>
                    <Descriptions.Item label="节点名称">{dispatchResult.nodeName || '-'}</Descriptions.Item>
                    <Descriptions.Item label="端点">{dispatchResult.endpoint || '-'}</Descriptions.Item>
                    <Descriptions.Item label="策略">{dispatchResult.strategy || '-'}</Descriptions.Item>
                  </Descriptions>
                }
              />
            ) : null}
          </Card>

          <Card title="集群统计" className="enterprise-card" style={{ marginTop: 16 }} loading={statsLoading}>
            {stats ? (
              <Descriptions column={3} size="small" bordered>
                <Descriptions.Item label="节点总数">{totalNodes ?? '-'}</Descriptions.Item>
                <Descriptions.Item label="UP">{upNodes ?? '-'}</Descriptions.Item>
                <Descriptions.Item label="DOWN">{downNodes ?? '-'}</Descriptions.Item>
                <Descriptions.Item label="近1小时调用">{hourCalls ?? '-'}</Descriptions.Item>
                <Descriptions.Item label="成功率">{successRate ?? '-'}</Descriptions.Item>
                <Descriptions.Item label="路由数">{routeCount ?? '-'}</Descriptions.Item>
              </Descriptions>
            ) : (
              <Empty description="暂无统计数据" />
            )}
          </Card>
        </>
      ),
    },
  ];

  return (
    <div>
      <div style={{ marginBottom: 12 }}>
        <span className="page-hero-title">Agent 集群</span>
      </div>
      <Tabs items={tabItems} />

      <Modal
        title={editingNode ? '编辑节点' : '新增节点'}
        open={nodeModal}
        onCancel={() => setNodeModal(false)}
        onOk={submitNode}
        confirmLoading={nodeSubmitting}
        destroyOnClose
      >
        <Form form={nodeForm} layout="vertical">
          <Form.Item
            name="nodeCode"
            label="节点编码"
            rules={[{ required: true, message: '请输入节点编码' }]}
          >
            <Input placeholder="如 node-01" />
          </Form.Item>
          <Form.Item name="nodeName" label="名称">
            <Input placeholder="展示名称" />
          </Form.Item>
          <Form.Item name="agentRole" label="角色">
            <Input placeholder="如 support / sales" />
          </Form.Item>
          <Form.Item name="endpoint" label="端点">
            <Input placeholder="http://host:port" />
          </Form.Item>
          <Form.Item name="version" label="版本">
            <Input placeholder="如 v1.0.0" />
          </Form.Item>
          <Form.Item name="weight" label="权重">
            <InputNumber min={0} style={{ width: '100%' }} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title={editingRoute ? '编辑路由' : '新增路由'}
        open={routeModal}
        onCancel={() => setRouteModal(false)}
        onOk={submitRoute}
        confirmLoading={routeSubmitting}
        destroyOnClose
      >
        <Form form={routeForm} layout="vertical">
          <Form.Item
            name="routeKey"
            label="路由标识"
            rules={[{ required: true, message: '请输入路由标识' }]}
          >
            <Input placeholder="如 support" />
          </Form.Item>
          <Form.Item name="strategy" label="策略" rules={[{ required: true }]}>
            <Select options={STRATEGY_OPTIONS} />
          </Form.Item>
          <Form.Item name="fallbackRole" label="回退角色">
            <Input placeholder="如 default" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}