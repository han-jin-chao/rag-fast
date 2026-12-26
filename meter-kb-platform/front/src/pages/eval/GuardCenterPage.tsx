import { useCallback, useEffect, useMemo, useState } from 'react';
import { Alert, Button, Input, Select, Space, Switch, message } from 'antd';
import {
  ApartmentOutlined,
  AuditOutlined,
  ReloadOutlined,
  SafetyCertificateOutlined,
} from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import {
  approveApproval,
  checkTool,
  createApproval,
  getAudit,
  getPolicies,
} from '../../api/guardViz';
import type {
  ApprovalTicket,
  GuardAuditItem,
  GuardCheckRequest,
  GuardDecision,
  GuardLevel,
  GuardPolicy,
} from '../../api/guardViz';
import {
  DataTable,
  PageContainer,
  SectionCard,
  StatCard,
  StatusTag,
} from '../../components/ui';
import type { StatusTone } from '../../components/ui';
import styles from './GuardCenterPage.module.css';

const { TextArea } = Input;

/* ============================ 共享常量与纯函数（移动页复用） ============================ */

/** 风险等级说明 */
export const LEVEL_DESC: Record<string, string> = {
  read: '只读检索，USER 可用',
  write: '计算/组帧类，USER 可用但受作用域约束',
  dangerous: '外发/写入类，需二次确认，仅 ADMIN/REVIEWER',
};

/** 角色选项 */
export const ROLE_OPTIONS = ['USER', 'REVIEWER', 'ADMIN'].map((role) => ({
  value: role,
  label: role,
}));

/** 风险等级 → 语义色 */
export function levelTone(level?: string): StatusTone {
  if (level === 'read') return 'success';
  if (level === 'write') return 'info';
  if (level === 'dangerous') return 'error';
  return 'neutral';
}

/** 审批单状态 → 语义色 */
export function ticketTone(status?: string): StatusTone {
  if (status === 'approved') return 'success';
  if (status === 'expired') return 'neutral';
  return 'warning';
}

/** 审批单状态文案 */
export function ticketLabel(status?: string): string {
  if (status === 'approved') return '已通过';
  if (status === 'expired') return '已过期';
  return '待审批';
}

/** 提取接口错误信息 */
export function errMsg(e: unknown): string {
  const err = e as {
    response?: { data?: { detail?: string; message?: string } };
    message?: string;
  };
  return err?.response?.data?.detail || err?.response?.data?.message || err?.message || '请求失败';
}

/** 解析参数 JSON 文本：空返回 {}，非法返回 null 并提示 */
export function parseArgs(text: string): Record<string, unknown> | null {
  const raw = (text || '').trim();
  if (!raw) return {};
  try {
    const parsed: unknown = JSON.parse(raw);
    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
      return parsed as Record<string, unknown>;
    }
    message.error('参数 JSON 需为对象，例如 {"key": "value"}');
    return null;
  } catch {
    message.error('参数 JSON 解析失败，请检查格式');
    return null;
  }
}

/** 策略矩阵行 */
export type PolicyRow = { tool: string } & GuardPolicy;

/* ============================ 页面 ============================ */

/** 越权防护中心（桌面端）：策略矩阵、在线校验、审批、审计日志 */
export default function GuardCenterPage() {
  // 策略矩阵
  const [policies, setPolicies] = useState<Record<string, GuardPolicy>>({});
  const [policiesLoading, setPoliciesLoading] = useState(false);

  // 在线校验
  const [checkToolName, setCheckToolName] = useState<string>('');
  const [checkRole, setCheckRole] = useState<string>('USER');
  const [checkArgsText, setCheckArgsText] = useState('');
  const [checkConfirmed, setCheckConfirmed] = useState(false);
  const [checking, setChecking] = useState(false);
  const [decision, setDecision] = useState<GuardDecision | null>(null);

  // 审批
  const [appTool, setAppTool] = useState<string>('');
  const [appArgsText, setAppArgsText] = useState('');
  const [appReason, setAppReason] = useState('');
  const [creating, setCreating] = useState(false);
  const [tickets, setTickets] = useState<ApprovalTicket[]>([]);
  const [approvingId, setApprovingId] = useState<string>('');

  // 审计日志
  const [audit, setAudit] = useState<GuardAuditItem[]>([]);
  const [auditLoading, setAuditLoading] = useState(false);

  /** 加载策略矩阵 */
  const loadPolicies = useCallback(async () => {
    setPoliciesLoading(true);
    try {
      const data = await getPolicies();
      const map = data.policies ?? {};
      setPolicies(map);
      const keys = Object.keys(map);
      if (keys.length) {
        setCheckToolName((prev) => prev || keys[0]);
        setAppTool((prev) => prev || keys[0]);
      }
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setPoliciesLoading(false);
    }
  }, []);

  /** 加载审计日志 */
  const loadAudit = useCallback(async () => {
    setAuditLoading(true);
    try {
      const data = await getAudit(100);
      setAudit(data.items ?? []);
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setAuditLoading(false);
    }
  }, []);

  useEffect(() => {
    loadPolicies();
    loadAudit();
  }, [loadPolicies, loadAudit]);

  /** 策略计数 */
  const levelCounts = useMemo(() => {
    const counts: Record<string, number> = { read: 0, write: 0, dangerous: 0 };
    Object.values(policies).forEach((p) => {
      const lv = String(p.level || '');
      if (lv in counts) counts[lv] += 1;
    });
    return counts;
  }, [policies]);

  const pendingCount = useMemo(
    () => tickets.filter((t) => (t.status || 'pending') === 'pending').length,
    [tickets],
  );

  const policyRows = useMemo<PolicyRow[]>(
    () => Object.entries(policies).map(([tool, p]) => ({ tool, ...p })),
    [policies],
  );

  const toolOptions = useMemo(
    () => Object.keys(policies).map((k) => ({ value: k, label: k })),
    [policies],
  );

  /** 执行在线校验 */
  const handleCheck = async () => {
    if (!checkToolName) {
      message.warning('请选择工具');
      return;
    }
    const args = parseArgs(checkArgsText);
    if (args === null) return;
    setChecking(true);
    try {
      const req: GuardCheckRequest = {
        tool: checkToolName,
        args,
        role: checkRole,
        isAdmin: checkRole === 'ADMIN',
        confirmed: checkConfirmed,
      };
      setDecision(await checkTool(req));
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setChecking(false);
    }
  };

  /** 创建审批单 */
  const handleCreateApproval = async () => {
    if (!appTool) {
      message.warning('请选择工具');
      return;
    }
    const args = parseArgs(appArgsText);
    if (args === null) return;
    setCreating(true);
    try {
      const ticket = await createApproval({
        tool: appTool,
        args,
        role: 'USER',
        reason: appReason.trim(),
      });
      setTickets((prev) => [ticket, ...prev]);
      setAppReason('');
      message.success('审批单已创建');
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setCreating(false);
    }
  };

  /** 审批通过 */
  const handleApprove = async (ticketId: string) => {
    setApprovingId(ticketId);
    try {
      const updated = await approveApproval(ticketId, { role: 'ADMIN', isAdmin: true });
      setTickets((prev) =>
        prev.map((t) => (t.ticket_id === ticketId ? { ...t, ...updated } : t)),
      );
      message.success('已审批通过');
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setApprovingId('');
    }
  };

  /** 策略矩阵列 */
  const policyColumns: ColumnsType<PolicyRow> = [
    { title: '工具', dataIndex: 'tool', width: 220 },
    {
      title: '风险等级',
      dataIndex: 'level',
      width: 110,
      render: (v: GuardLevel) => (
        <StatusTag tone={levelTone(v)}>{v || '—'}</StatusTag>
      ),
    },
    { title: '最小角色', dataIndex: 'min_role', width: 120, render: (v: string) => v || 'USER' },
    {
      title: '说明',
      key: 'desc',
      render: (_: unknown, r) => (
        <Space size={[4, 0]} wrap>
          <span>{LEVEL_DESC[r.level || ''] || '—'}</span>
          {r.requires_confirmation ? (
            <StatusTag tone="warning" dot={false}>
              需二次确认
            </StatusTag>
          ) : null}
        </Space>
      ),
    },
  ];

  /** 审批单列 */
  const ticketColumns: ColumnsType<ApprovalTicket> = [
    { title: '审批单', dataIndex: 'ticket_id', width: 200, ellipsis: true },
    { title: '工具', dataIndex: 'tool_name', width: 180, ellipsis: true },
    { title: '申请人', dataIndex: 'actor', width: 110, render: (v: string) => v || '—' },
    {
      title: '状态',
      dataIndex: 'status',
      width: 110,
      render: (v: string) => (
        <StatusTag tone={ticketTone(v)}>{ticketLabel(v)}</StatusTag>
      ),
    },
    { title: '理由', dataIndex: 'reason', ellipsis: true, render: (v: string) => v || '—' },
    {
      title: '操作',
      key: 'action',
      width: 110,
      render: (_: unknown, r) =>
        (r.status || 'pending') === 'pending' ? (
          <Button
            type="link"
            size="small"
            loading={approvingId === r.ticket_id}
            onClick={() => {
              if (r.ticket_id) void handleApprove(r.ticket_id);
            }}
          >
            审批
          </Button>
        ) : (
          '—'
        ),
    },
  ];

  /** 审计日志列 */
  const auditColumns: ColumnsType<GuardAuditItem> = [
    { title: '时间', dataIndex: 'time', width: 170, render: (v: string) => v || '—' },
    { title: 'actor', dataIndex: 'actor', width: 120, render: (v: string) => v || '—' },
    { title: 'role', dataIndex: 'role', width: 100, render: (v: string) => v || '—' },
    { title: '工具', dataIndex: 'tool', width: 200, ellipsis: true },
    {
      title: 'allowed',
      dataIndex: 'allowed',
      width: 100,
      render: (v: boolean) =>
        v ? <StatusTag tone="success">允许</StatusTag> : <StatusTag tone="error">拒绝</StatusTag>,
    },
    { title: 'reason', dataIndex: 'reason', ellipsis: true, render: (v: string) => v || '—' },
  ];

  return (
    <PageContainer
      title="越权防护中心"
      description="工具白名单 + 角色/部门 + 作用域 + 二次确认 + 参数范围的五层越权防护。"
    >
      <div className={styles.page}>
        <Alert
          type="info"
          showIcon
          message="越权防护"
          description="白名单 → 角色/部门 → 作用域 → 二次确认 → 参数范围：每次工具调用依次经过五层校验，任一不通过即拒绝。"
        />

        <div className={styles.kpiGrid}>
          <StatCard
            label="策略数"
            value={Object.keys(policies).length}
            unit="个工具"
            footer="已配置策略的工具总数"
            loading={policiesLoading}
          />
          <StatCard
            label="read 只读"
            value={levelCounts.read}
            footer="只读检索类工具"
            loading={policiesLoading}
          />
          <StatCard
            label="write 计算"
            value={levelCounts.write}
            footer="计算 / 组帧类工具"
            loading={policiesLoading}
          />
          <StatCard
            label="dangerous 危险"
            value={levelCounts.dangerous}
            footer="外发 / 写入类工具"
            loading={policiesLoading}
          />
          <StatCard
            label="最近审计"
            value={audit.length}
            unit="条"
            footer="最近拉取的审计记录"
            loading={auditLoading}
          />
          <StatCard label="待审批" value={pendingCount} unit="单" footer="等待审批的工单数" />
        </div>

        <SectionCard
          title={
            <span className={styles.titleWithIcon}>
              <ApartmentOutlined />
              策略矩阵
            </span>
          }
          extra={
            <Button icon={<ReloadOutlined />} loading={policiesLoading} onClick={loadPolicies}>
              刷新
            </Button>
          }
          flush
        >
          <DataTable<PolicyRow>
            rowKey="tool"
            size="small"
            loading={policiesLoading}
            columns={policyColumns}
            dataSource={policyRows}
            pagination={false}
            emptyText="暂无策略数据"
          />
        </SectionCard>

        <SectionCard
          title={
            <span className={styles.titleWithIcon}>
              <SafetyCertificateOutlined />
              在线校验
            </span>
          }
        >
          <div className={styles.formGrid}>
            <label className={styles.field}>
              <span className={styles.fieldLabel}>工具</span>
              <Select
                className={styles.control}
                value={checkToolName}
                onChange={setCheckToolName}
                options={toolOptions}
                showSearch
                optionFilterProp="label"
                placeholder="选择工具"
              />
            </label>
            <label className={styles.field}>
              <span className={styles.fieldLabel}>角色</span>
              <Select
                className={styles.control}
                value={checkRole}
                onChange={setCheckRole}
                options={ROLE_OPTIONS}
              />
            </label>
            <div className={styles.field}>
              <span className={styles.fieldLabel}>已二次确认</span>
              <Switch
                checked={checkConfirmed}
                onChange={setCheckConfirmed}
                checkedChildren="已确认"
                unCheckedChildren="未确认"
              />
            </div>
            <div className={styles.field}>
              <span className={styles.fieldLabel} aria-hidden="true">
                &nbsp;
              </span>
              <Button
                type="primary"
                className={styles.actionBtn}
                loading={checking}
                onClick={() => void handleCheck()}
              >
                校验
              </Button>
            </div>
          </div>

          <div className={styles.textAreaBlock}>
            <span className={styles.fieldLabel}>参数（JSON）</span>
            <TextArea
              rows={3}
              value={checkArgsText}
              onChange={(e) => setCheckArgsText(e.target.value)}
              placeholder='{"meter_id": "M001"}'
            />
          </div>

          {decision ? (
            <div className={styles.decisionPanel}>
              <div className={styles.decisionHead}>
                <span className={styles.decisionLabel}>校验结果</span>
                <StatusTag tone={decision.allowed ? 'success' : 'error'}>
                  {decision.allowed ? '允许' : '拒绝'}
                </StatusTag>
              </div>
              <dl className={styles.decisionGrid}>
                <div className={styles.decisionField}>
                  <dt>level</dt>
                  <dd>{decision.level || '—'}</dd>
                </div>
                <div className={styles.decisionField}>
                  <dt>requires_confirmation</dt>
                  <dd>{decision.requires_confirmation ? '需要确认' : '否'}</dd>
                </div>
                <div className={styles.decisionField}>
                  <dt>ticket_id</dt>
                  <dd>{decision.ticket_id || '—'}</dd>
                </div>
                <div className={styles.decisionFull}>
                  <dt>reason</dt>
                  <dd>{decision.reason || '—'}</dd>
                </div>
                <div className={styles.decisionFull}>
                  <dt>scope_applied</dt>
                  <dd className={styles.codeBlock}>
                    {JSON.stringify(decision.scope_applied ?? {}, null, 2)}
                  </dd>
                </div>
              </dl>
            </div>
          ) : (
            <p className={styles.hint}>
              点击「校验」后展示 allowed / reason / requires_confirmation / ticket_id /
              scope_applied。
            </p>
          )}
        </SectionCard>

        <SectionCard title="审批">
          <div className={styles.formGridWide}>
            <label className={styles.field}>
              <span className={styles.fieldLabel}>工具</span>
              <Select
                className={styles.control}
                value={appTool}
                onChange={setAppTool}
                options={toolOptions}
                showSearch
                optionFilterProp="label"
              />
            </label>
            <div className={styles.field}>
              <span className={styles.fieldLabel}>参数（JSON）</span>
              <TextArea
                rows={2}
                value={appArgsText}
                onChange={(e) => setAppArgsText(e.target.value)}
                placeholder='{"meter_id": "M001"}'
              />
            </div>
            <div className={styles.field}>
              <span className={styles.fieldLabel}>理由</span>
              <TextArea
                rows={2}
                value={appReason}
                onChange={(e) => setAppReason(e.target.value)}
                placeholder="填写申请理由"
              />
            </div>
          </div>
          <div className={styles.formActions}>
            <Button
              type="primary"
              loading={creating}
              onClick={() => void handleCreateApproval()}
            >
              创建审批单
            </Button>
          </div>
          <div className={styles.sectionDivider} />
          <DataTable<ApprovalTicket>
            rowKey={(r) => r.ticket_id || `${r.tool_name ?? 'ticket'}-${r.created_at ?? ''}`}
            size="small"
            columns={ticketColumns}
            dataSource={tickets}
            pagination={false}
            emptyText="暂无审批单，先在上方创建"
          />
        </SectionCard>

        <SectionCard
          title={
            <span className={styles.titleWithIcon}>
              <AuditOutlined />
              审计日志
            </span>
          }
          extra={
            <Button icon={<ReloadOutlined />} loading={auditLoading} onClick={loadAudit}>
              刷新
            </Button>
          }
          flush
        >
          <DataTable<GuardAuditItem>
            rowKey={(r) => `${r.time ?? ''}-${r.tool ?? ''}-${r.actor ?? ''}`}
            size="small"
            loading={auditLoading}
            columns={auditColumns}
            dataSource={audit}
            pagination={audit.length > 20 ? { pageSize: 20 } : false}
            emptyText="暂无审计记录"
          />
        </SectionCard>
      </div>
    </PageContainer>
  );
}
