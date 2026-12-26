import { Button, Popconfirm, Space, Tabs } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { PlusOutlined } from '@ant-design/icons';
import type { ClusterNode, ClusterRoute } from '../../api/types';
import { DataTable, EmptyState, PageContainer, SectionCard } from '../../components/ui';
import ClusterStatsCard from './components/ClusterStatsCard';
import DispatchPanel from './components/DispatchPanel';
import NodeFormModal from './components/NodeFormModal';
import RouteFormModal from './components/RouteFormModal';
import { NODE_PAGE_SIZE, nodeColumns, routeColumns } from './components/clusterMeta';
import { useAgentCluster } from './components/useAgentCluster';
import styles from './AgentClusterPage.module.css';

/**
 * Agent 集群（桌面）：节点管理 / 路由规则 / 派发与统计。
 * 逻辑由 useAgentCluster 统一提供，桌面与移动端共用。
 */
export default function AgentClusterPage() {
  const cluster = useAgentCluster();

  const nodeTableColumns: ColumnsType<ClusterNode> = [
    ...nodeColumns,
    {
      title: '操作',
      key: 'action',
      width: 220,
      render: (_, record) => (
        <Space size={0}>
          <Button type="link" size="small" onClick={() => cluster.sendHeartbeat(record)}>
            发送心跳
          </Button>
          <Button type="link" size="small" onClick={() => cluster.openEditNode(record)}>
            编辑
          </Button>
          <Popconfirm title="确认删除该节点？" onConfirm={() => cluster.removeNode(record)}>
            <Button type="link" size="small" danger>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  const routeTableColumns: ColumnsType<ClusterRoute> = [
    ...routeColumns,
    {
      title: '操作',
      key: 'action',
      width: 140,
      render: (_, record) => (
        <Space size={0}>
          <Button type="link" size="small" onClick={() => cluster.openEditRoute(record)}>
            编辑
          </Button>
          <Popconfirm title="确认删除该路由？" onConfirm={() => cluster.removeRoute(record)}>
            <Button type="link" size="small" danger>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  const tabs = [
    {
      key: 'nodes',
      label: '节点管理',
      children: (
        <SectionCard
          title="节点列表"
          description="查看节点健康状态，支持心跳探测与增删改"
          extra={
            <Button type="primary" icon={<PlusOutlined />} onClick={cluster.openCreateNode}>
              新增节点
            </Button>
          }
          flush
        >
          <DataTable<ClusterNode>
            rowKey="id"
            loading={cluster.nodeLoading}
            dataSource={cluster.nodes}
            columns={nodeTableColumns}
            emptyText={
              <EmptyState title="暂无节点" description="点击右上角「新增节点」接入第一个 Agent 节点" />
            }
            pagination={{
              current: cluster.nodePage,
              pageSize: NODE_PAGE_SIZE,
              total: cluster.nodeTotal,
              showTotal: (total: number) => `共 ${total} 个节点`,
              onChange: (page: number) => cluster.loadNodes(page),
            }}
          />
        </SectionCard>
      ),
    },
    {
      key: 'routes',
      label: '路由规则',
      children: (
        <SectionCard
          title="路由规则"
          description="为路由标识配置负载均衡策略与回退角色"
          extra={
            <Button type="primary" icon={<PlusOutlined />} onClick={cluster.openCreateRoute}>
              新增路由
            </Button>
          }
          flush
        >
          <DataTable<ClusterRoute>
            rowKey="id"
            loading={cluster.routeLoading}
            dataSource={cluster.routes}
            columns={routeTableColumns}
            pagination={false}
            emptyText={<EmptyState title="暂无路由规则" description="点击右上角「新增路由」创建第一条规则" />}
          />
        </SectionCard>
      ),
    },
    {
      key: 'dispatch',
      label: '派发与统计',
      children: (
        <>
          <SectionCard title="任务派发" description="按路由标识把任务派发给匹配的 Agent 节点">
            <DispatchPanel
              form={cluster.dispatchForm}
              dispatching={cluster.dispatching}
              result={cluster.dispatchResult}
              onSubmit={cluster.submitDispatch}
            />
          </SectionCard>
          <SectionCard title="集群统计" className={styles.sectionGap}>
            <ClusterStatsCard stats={cluster.stats} loading={cluster.statsLoading} />
          </SectionCard>
        </>
      ),
    },
  ];

  return (
    <PageContainer title="Agent 集群" description="Agent 节点健康状态、路由策略与任务派发">
      <Tabs items={tabs} />

      <NodeFormModal
        open={cluster.nodeModalOpen}
        editing={cluster.editingNode}
        submitting={cluster.nodeSubmitting}
        form={cluster.nodeForm}
        onSubmit={cluster.submitNode}
        onClose={cluster.closeNodeModal}
      />
      <RouteFormModal
        open={cluster.routeModalOpen}
        editing={cluster.editingRoute}
        submitting={cluster.routeSubmitting}
        form={cluster.routeForm}
        onSubmit={cluster.submitRoute}
        onClose={cluster.closeRouteModal}
      />
    </PageContainer>
  );
}
