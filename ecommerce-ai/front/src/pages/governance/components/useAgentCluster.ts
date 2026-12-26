import { useCallback, useEffect, useState } from 'react';
import { Form, message } from 'antd';
import { clusterApi } from '../../../api';
import type { ClusterDispatchResult, ClusterNode, ClusterRoute } from '../../../api/types';
import { NODE_PAGE_SIZE } from './clusterMeta';
import type { NodeForm, RouteForm } from './clusterMeta';

/** 派发表单 */
export interface DispatchForm {
  routeKey: string;
  task?: string;
}

/**
 * Agent 集群控制器：节点 / 路由 / 派发 / 统计的全部状态与接口调用。
 * 桌面端与移动端共用同一份逻辑，仅呈现层不同（原页面业务逻辑 100% 保留）。
 */
export function useAgentCluster() {
  /* ---------------- 节点 ---------------- */
  const [nodes, setNodes] = useState<ClusterNode[]>([]);
  const [nodeTotal, setNodeTotal] = useState(0);
  const [nodePage, setNodePage] = useState(1);
  const [nodeLoading, setNodeLoading] = useState(false);
  const [nodeModalOpen, setNodeModalOpen] = useState(false);
  const [nodeSubmitting, setNodeSubmitting] = useState(false);
  const [editingNode, setEditingNode] = useState<ClusterNode | null>(null);
  const [nodeForm] = Form.useForm<NodeForm>();

  /* ---------------- 路由 ---------------- */
  const [routes, setRoutes] = useState<ClusterRoute[]>([]);
  const [routeLoading, setRouteLoading] = useState(false);
  const [routeModalOpen, setRouteModalOpen] = useState(false);
  const [routeSubmitting, setRouteSubmitting] = useState(false);
  const [editingRoute, setEditingRoute] = useState<ClusterRoute | null>(null);
  const [routeForm] = Form.useForm<RouteForm>();

  /* ---------------- 派发与统计 ---------------- */
  const [dispatchForm] = Form.useForm<DispatchForm>();
  const [dispatching, setDispatching] = useState(false);
  const [dispatchResult, setDispatchResult] = useState<ClusterDispatchResult | null>(null);
  const [stats, setStats] = useState<Record<string, unknown> | null>(null);
  const [statsLoading, setStatsLoading] = useState(false);

  const loadNodes = useCallback(async (page = 1) => {
    setNodeLoading(true);
    try {
      const data = await clusterApi.nodes({ page, size: NODE_PAGE_SIZE });
      setNodes(data.records);
      setNodeTotal(data.total);
      setNodePage(page);
    } catch {
      // 拦截器已提示
    } finally {
      setNodeLoading(false);
    }
  }, []);

  const loadRoutes = useCallback(async () => {
    setRouteLoading(true);
    try {
      setRoutes(await clusterApi.routes());
    } catch {
      // 拦截器已提示
    } finally {
      setRouteLoading(false);
    }
  }, []);

  const loadStats = useCallback(async () => {
    setStatsLoading(true);
    try {
      setStats(await clusterApi.stats());
    } catch {
      // 拦截器已提示
    } finally {
      setStatsLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadNodes(1);
    void loadRoutes();
    void loadStats();
  }, [loadNodes, loadRoutes, loadStats]);

  /* ---------------- 节点交互 ---------------- */
  const openCreateNode = useCallback(() => {
    setEditingNode(null);
    nodeForm.resetFields();
    nodeForm.setFieldsValue({ weight: 1 });
    setNodeModalOpen(true);
  }, [nodeForm]);

  const openEditNode = useCallback(
    (node: ClusterNode) => {
      setEditingNode(node);
      nodeForm.setFieldsValue({
        nodeCode: node.nodeCode,
        nodeName: node.nodeName,
        agentRole: node.agentRole,
        endpoint: node.endpoint,
        version: node.version,
        weight: node.weight,
      });
      setNodeModalOpen(true);
    },
    [nodeForm],
  );

  const closeNodeModal = useCallback(() => setNodeModalOpen(false), []);

  const submitNode = useCallback(async () => {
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
      setNodeModalOpen(false);
      void loadNodes(nodePage);
      void loadStats();
    } catch {
      // 拦截器已提示
    } finally {
      setNodeSubmitting(false);
    }
  }, [nodeForm, editingNode, nodePage, loadNodes, loadStats]);

  const removeNode = useCallback(
    async (node: ClusterNode) => {
      try {
        await clusterApi.removeNode(node.id);
        message.success('已删除');
        void loadNodes(nodePage);
        void loadStats();
      } catch {
        // 拦截器已提示
      }
    },
    [nodePage, loadNodes, loadStats],
  );

  const sendHeartbeat = useCallback(
    async (node: ClusterNode) => {
      try {
        await clusterApi.heartbeat(node.nodeCode);
        message.success(`已向 ${node.nodeCode} 发送心跳`);
        void loadNodes(nodePage);
      } catch {
        // 拦截器已提示
      }
    },
    [nodePage, loadNodes],
  );

  /* ---------------- 路由交互 ---------------- */
  const openCreateRoute = useCallback(() => {
    setEditingRoute(null);
    routeForm.resetFields();
    routeForm.setFieldsValue({ strategy: 'ROUND_ROBIN' });
    setRouteModalOpen(true);
  }, [routeForm]);

  const openEditRoute = useCallback(
    (route: ClusterRoute) => {
      setEditingRoute(route);
      routeForm.setFieldsValue({
        routeKey: route.routeKey,
        strategy: route.strategy,
        fallbackRole: route.fallbackRole,
      });
      setRouteModalOpen(true);
    },
    [routeForm],
  );

  const closeRouteModal = useCallback(() => setRouteModalOpen(false), []);

  const submitRoute = useCallback(async () => {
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
      setRouteModalOpen(false);
      void loadRoutes();
    } catch {
      // 拦截器已提示
    } finally {
      setRouteSubmitting(false);
    }
  }, [routeForm, editingRoute, loadRoutes]);

  const removeRoute = useCallback(
    async (route: ClusterRoute) => {
      try {
        await clusterApi.removeRoute(route.id);
        message.success('已删除');
        void loadRoutes();
      } catch {
        // 拦截器已提示
      }
    },
    [loadRoutes],
  );

  /* ---------------- 派发 ---------------- */
  const submitDispatch = useCallback(async () => {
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
      void loadStats();
    } catch {
      // 拦截器已提示
    } finally {
      setDispatching(false);
    }
  }, [dispatchForm, loadStats]);

  return {
    // 节点
    nodes,
    nodeTotal,
    nodePage,
    nodeLoading,
    nodeModalOpen,
    nodeSubmitting,
    editingNode,
    nodeForm,
    loadNodes,
    openCreateNode,
    openEditNode,
    closeNodeModal,
    submitNode,
    removeNode,
    sendHeartbeat,
    // 路由
    routes,
    routeLoading,
    routeModalOpen,
    routeSubmitting,
    editingRoute,
    routeForm,
    loadRoutes,
    openCreateRoute,
    openEditRoute,
    closeRouteModal,
    submitRoute,
    removeRoute,
    // 派发与统计
    dispatchForm,
    dispatching,
    dispatchResult,
    stats,
    statsLoading,
    submitDispatch,
  };
}
