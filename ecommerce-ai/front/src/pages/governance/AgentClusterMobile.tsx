import { Button, Pagination, Popconfirm, Space, Tabs } from 'antd';
import { PlusOutlined } from '@ant-design/icons';
import type { ClusterNode, ClusterRoute } from '../../api/types';
import { DataTable, EmptyState, PageContainer, SectionCard, StatusTag } from '../../components/ui';
import ClusterStatsCard from './components/ClusterStatsCard';
import DispatchPanel from './components/DispatchPanel';
import NodeFormModal from './components/NodeFormModal';
import RouteFormModal from './components/RouteFormModal';
import { NODE_PAGE_SIZE, nodeColumns, nodeStatusTone, routeColumns } from './components/clusterMeta';
import { useAgentCluster } from './components/useAgentCluster';
import { formatDateTime } from '../../lib/format';
import styles from './AgentClusterMobile.module.css';

/**
 * Agent 集群（移动端）：节点卡片化、路由卡片化，触控目标 ≥44px，无横向滚动。
 * 逻辑与桌面端共用 useAgentCluster。
 */
export default function AgentClusterMobile() {
  const cluster = useAgentCluster();

  const tabs = [
    {
      key: 'nodes',
      label: '节点',
      children: (
        <SectionCard
          title="节点列表"
          description="点卡片查看节点详情，底部可心跳 / 编辑 / 删除"
          extra={
            <Button type="primary" icon={<PlusOutlined />} onClick={cluster.openCreateNode}>
              新增
            </Button>
          }
          flush
        >
          <DataTable<ClusterNode>
            rowKey="id"
            loading={cluster.nodeLoading}
            dataSource={cluster.nodes}
            columns={nodeColumns}
            emptyText={
              <EmptyState title="暂无节点" description="点击右上角「新增」接入第一个 Agent 节点" />
            }
            renderMobileCard={(node) => (
              <div>
                <div className={styles.cardHead}>
                  <span className={styles.nodeCode}>{node.nodeCode}</span>
                  <StatusTag tone={nodeStatusTone(node.status)}>{node.status || '未知'}</StatusTag>
                </div>
                {node.nodeName ? <div className={styles.nodeName}>{node.nodeName}</div> : null}
                <div className={styles.metaGrid}>
                  <span className={styles.metaLabel}>角色</span>
                  <span className={styles.metaValue}>{node.agentRole || '-'}</span>
                  <span className={styles.metaLabel}>版本</span>
                  <span className={styles.metaValue}>{node.version || '-'}</span>
                  <span className={styles.metaLabel}>权重</span>
                  <span className={styles.metaValue}>{node.weight ?? '-'}</span>
                  <span className={styles.metaLabel}>端点</span>
                  <span className={styles.metaValue}>{node.endpoint || '-'}</span>
                </div>
                <div className={styles.heartbeat}>
                  最后心跳 {formatDateTime(node.lastHeartbeat)}
                </div>
              </div>
            )}
            mobileActions={(node) => (
              <Space className={styles.cardActions}>
                <Button size="small" onClick={() => cluster.sendHeartbeat(node)}>
                  心跳
                </Button>
                <Button size="small" onClick={() => cluster.openEditNode(node)}>
                  编辑
                </Button>
                <Popconfirm title="确认删除该节点？" onConfirm={() => cluster.removeNode(node)}>
                  <Button size="small" danger>
                    删除
                  </Button>
                </Popconfirm>
              </Space>
            )}
          />
          {cluster.nodeTotal > NODE_PAGE_SIZE ? (
            <div className={styles.pager}>
              <Pagination
                current={cluster.nodePage}
                pageSize={NODE_PAGE_SIZE}
                total={cluster.nodeTotal}
                onChange={(page) => cluster.loadNodes(page)}
                showSizeChanger={false}
                showLessItems
              />
            </div>
          ) : null}
        </SectionCard>
      ),
    },
    {
      key: 'routes',
      label: '路由',
      children: (
        <SectionCard
          title="路由规则"
          description="为路由标识配置负载均衡策略与回退角色"
          extra={
            <Button type="primary" icon={<PlusOutlined />} onClick={cluster.openCreateRoute}>
              新增
            </Button>
          }
          flush
        >
          <DataTable<ClusterRoute>
            rowKey="id"
            loading={cluster.routeLoading}
            dataSource={cluster.routes}
            columns={routeColumns}
            pagination={false}
            emptyText={<EmptyState title="暂无路由规则" description="点击右上角「新增」创建第一条规则" />}
            renderMobileCard={(route) => (
              <div>
                <div className={styles.cardHead}>
                  <span className={styles.nodeCode}>{route.routeKey}</span>
                  <StatusTag tone={route.enabled === 1 ? 'success' : 'neutral'}>
                    {route.enabled === 1 ? '启用' : '停用'}
                  </StatusTag>
                </div>
                <div className={styles.metaGrid}>
                  <span className={styles.metaLabel}>策略</span>
                  <span className={styles.metaValue}>{route.strategy || '-'}</span>
                  <span className={styles.metaLabel}>回退角色</span>
                  <span className={styles.metaValue}>{route.fallbackRole || '-'}</span>
                </div>
              </div>
            )}
            mobileActions={(route) => (
              <Space className={styles.cardActions}>
                <Button size="small" onClick={() => cluster.openEditRoute(route)}>
                  编辑
                </Button>
                <Popconfirm title="确认删除该路由？" onConfirm={() => cluster.removeRoute(route)}>
                  <Button size="small" danger>
                    删除
                  </Button>
                </Popconfirm>
              </Space>
            )}
          />
        </SectionCard>
      ),
    },
    {
      key: 'dispatch',
      label: '派发',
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
    <PageContainer
      title="Agent 集群"
      description="节点健康状态、路由策略与任务派发"
      className={styles.page}
    >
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
