import { useState } from 'react';
import { Form, message } from 'antd';
import { mcpRegistryApi } from '../../../api';
import type { McpCallLog, McpRegistryItem, PageData } from '../../../api/types';
import { useAsync } from '../../../lib/useAsync';
import { LOG_PAGE_SIZE } from './mcpMeta';

/** 服务注册表单值 */
export type RegistryForm = {
  serverName: string;
  displayName?: string;
  transport: string;
  endpoint?: string;
  protocolVersion?: string;
  authType: string;
  tools?: string;
};

/** 调用日志查询条件：对象换新即触发重新请求 */
interface LogQuery {
  page: number;
  serverName: string;
}

/**
 * MCP 注册中心控制器：服务注册 / 调用日志 / 调用统计 的状态与动作集中于此，
 * 桌面端（McpRegistryPage）与移动端（McpRegistryMobile）共用同一份实现。
 */
export function useMcpController() {
  // ---------- 服务注册 ----------
  const [modalOpen, setModalOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [editing, setEditing] = useState<McpRegistryItem | null>(null);
  const [form] = Form.useForm<RegistryForm>();

  const registryList = useAsync<McpRegistryItem[]>(async () => {
    const data = await mcpRegistryApi.list();
    // 后端返回数组（注册清单），兼容旧契约的 {servers: []} 结构
    const raw = Array.isArray(data) ? data : (data as Record<string, unknown>)?.servers;
    return Array.isArray(raw) ? (raw as McpRegistryItem[]) : [];
  }, []);

  // ---------- 调用日志 ----------
  const [logQuery, setLogQuery] = useState<LogQuery>({ page: 1, serverName: '' });
  /** 关键词草稿：只有点「查询」才提交，避免输入即请求 */
  const [logFilterDraft, setLogFilterDraft] = useState('');

  const logList = useAsync<PageData<McpCallLog>>(
    () =>
      mcpRegistryApi.calls({
        serverName: logQuery.serverName || undefined,
        page: logQuery.page,
        size: LOG_PAGE_SIZE,
      }),
    [logQuery],
  );

  // ---------- 调用统计 ----------
  const statsQuery = useAsync<Record<string, unknown> | null>(() => mcpRegistryApi.stats(), []);

  // ---------- 服务注册 ----------
  const openCreate = () => {
    setEditing(null);
    form.resetFields();
    form.setFieldsValue({ transport: 'stdio', authType: 'none' });
    setModalOpen(true);
  };

  const openEdit = (row: McpRegistryItem) => {
    setEditing(row);
    const rawTools = row.tools;
    form.setFieldsValue({
      serverName: row.serverName,
      displayName: row.displayName,
      transport: row.transport || 'stdio',
      endpoint: row.endpoint,
      protocolVersion: row.protocolVersion,
      authType: row.authType || 'none',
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
      toolCount: tools ? tools.split(',').filter((item) => item.trim() !== '').length : 0,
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
      registryList.reload();
    } catch {
      // 拦截器已提示
    } finally {
      setSubmitting(false);
    }
  };

  const remove = async (row: McpRegistryItem) => {
    try {
      await mcpRegistryApi.remove(row.id);
      message.success('已删除');
      registryList.reload();
    } catch {
      // 拦截器已提示
    }
  };

  // ---------- 调用日志 ----------
  const searchLogs = () => setLogQuery({ page: 1, serverName: logFilterDraft.trim() });
  const changeLogPage = (page: number) => setLogQuery((prev) => ({ ...prev, page }));

  return {
    // 服务注册
    rows: registryList.data ?? [],
    registryLoading: registryList.loading,
    modalOpen,
    setModalOpen,
    submitting,
    editing,
    form,
    openCreate,
    openEdit,
    submit,
    remove,
    // 调用日志
    logs: logList.data?.records ?? [],
    logTotal: logList.data?.total ?? 0,
    logPage: logQuery.page,
    logLoading: logList.loading,
    logFilterDraft,
    setLogFilterDraft,
    searchLogs,
    changeLogPage,
    reloadLogs: logList.reload,
    // 调用统计
    stats: statsQuery.data,
    statsLoading: statsQuery.loading,
  };
}

export type McpController = ReturnType<typeof useMcpController>;
