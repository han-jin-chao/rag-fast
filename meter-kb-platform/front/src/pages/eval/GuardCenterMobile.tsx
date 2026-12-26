import { useCallback, useEffect, useMemo, useState } from 'react';
import { Alert, Button, Input, Select, Switch, message } from 'antd';
import { AuditOutlined, ReloadOutlined, SafetyCertificateOutlined } from '@ant-design/icons';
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
  GuardPolicy,
} from '../../api/guardViz';
import { EmptyState, PageContainer, SectionCard, StatCard, StatusTag } from '../../components/ui';
import { LEVEL_DESC, ROLE_OPTIONS, errMsg, levelTone, parseArgs, ticketLabel, ticketTone } from './GuardCenterPage';
import styles from './GuardCenterMobile.module.css';

const { TextArea } = Input;

/**
 * 越权防护中心（移动端）：指标卡网格、表单纵向堆叠、策略/审批/审计改卡片流。
 * 触控目标 ≥44px，无横向滚动；业务口径与桌面页共用 levelTone / parseArgs 等纯函数。
 */
export default function GuardCenterMobile() {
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

  const policyRows = useMemo(
    () => Object.entries(policies).map(([tool, p]) => ({ tool, ...p })),
    [policies],
  );

  const toolOptions = useMemo(
    () => Object.keys(policies).map((k) => ({ value: k, label: k })),
    [policies],
  );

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
          <StatCard label="策略数" value={Object.keys(policies).length} unit="个工具" loading={policiesLoading} />
          <StatCard label="read 只读" value={levelCounts.read} loading={policiesLoading} />
          <StatCard label="write 计算" value={levelCounts.write} loading={policiesLoading} />
          <StatCard label="dangerous 危险" value={levelCounts.dangerous} loading={policiesLoading} />
          <StatCard label="最近审计" value={audit.length} unit="条" loading={auditLoading} />
          <StatCard label="待审批" value={pendingCount} unit="单" />
        </div>

        <SectionCard
          title={
            <span className={styles.titleWithIcon}>
              <SafetyCertificateOutlined />
              在线校验
            </span>
          }
        >
          <div className={styles.formStack}>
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
            <div className={`${styles.field} ${styles.touchField}`}>
              <span className={styles.fieldLabel}>已二次确认</span>
              <Switch
                checked={checkConfirmed}
                onChange={setCheckConfirmed}
                checkedChildren="已确认"
                unCheckedChildren="未确认"
              />
            </div>
            <div className={styles.field}>
              <span className={styles.fieldLabel}>参数（JSON）</span>
              <TextArea
                rows={3}
                value={checkArgsText}
                onChange={(e) => setCheckArgsText(e.target.value)}
                placeholder='{"meter_id": "M001"}'
              />
            </div>
            <Button
              type="primary"
              className={styles.actionBtn}
              loading={checking}
              onClick={() => void handleCheck()}
            >
              校验
            </Button>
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
                <div>
                  <dt>level</dt>
                  <dd>{decision.level || '—'}</dd>
                </div>
                <div>
                  <dt>requires_confirmation</dt>
                  <dd>{decision.requires_confirmation ? '需要确认' : '否'}</dd>
                </div>
                <div>
                  <dt>ticket_id</dt>
                  <dd>{decision.ticket_id || '—'}</dd>
                </div>
                <div>
                  <dt>reason</dt>
                  <dd>{decision.reason || '—'}</dd>
                </div>
                <div>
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

        <SectionCard
          title={
            <span className={styles.titleWithIcon}>
              <AuditOutlined />
              策略矩阵
            </span>
          }
          extra={
            <Button
              className={styles.refreshBtn}
              icon={<ReloadOutlined />}
              loading={policiesLoading}
              onClick={loadPolicies}
            >
              刷新
            </Button>
          }
        >
          {policyRows.length === 0 ? (
            <EmptyState title="暂无策略数据" />
          ) : (
            <div className={styles.cardList}>
              {policyRows.map((row) => (
                <div key={row.tool} className={styles.card}>
                  <div className={styles.cardHead}>
                    <span className={styles.cardTitle}>{row.tool}</span>
                    <StatusTag tone={levelTone(row.level)}>{row.level || '—'}</StatusTag>
                  </div>
                  <div className={styles.cardMeta}>最小角色：{row.min_role || 'USER'}</div>
                  <div className={styles.cardDesc}>{LEVEL_DESC[row.level || ''] || '—'}</div>
                  {row.requires_confirmation ? (
                    <StatusTag tone="warning" dot={false}>
                      需二次确认
                    </StatusTag>
                  ) : null}
                </div>
              ))}
            </div>
          )}
        </SectionCard>

        <SectionCard title="审批">
          <div className={styles.formStack}>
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
            <Button
              type="primary"
              className={styles.actionBtn}
              loading={creating}
              onClick={() => void handleCreateApproval()}
            >
              创建审批单
            </Button>
          </div>

          {tickets.length === 0 ? (
            <EmptyState title="暂无审批单，先在上方创建" />
          ) : (
            <div className={styles.cardList}>
              {tickets.map((t, i) => (
                <div key={t.ticket_id || `ticket-${i}`} className={styles.card}>
                  <div className={styles.cardHead}>
                    <span className={styles.mono}>{t.ticket_id || '—'}</span>
                    <StatusTag tone={ticketTone(t.status)}>{ticketLabel(t.status)}</StatusTag>
                  </div>
                  <div className={styles.cardMeta}>
                    工具：{t.tool_name || '—'} · 申请人：{t.actor || '—'}
                  </div>
                  <div className={styles.cardDesc}>理由：{t.reason || '—'}</div>
                  {(t.status || 'pending') === 'pending' ? (
                    <Button
                      type="primary"
                      className={styles.ticketBtn}
                      loading={approvingId === t.ticket_id}
                      onClick={() => {
                        if (t.ticket_id) void handleApprove(t.ticket_id);
                      }}
                    >
                      审批通过
                    </Button>
                  ) : null}
                </div>
              ))}
            </div>
          )}
        </SectionCard>

        <SectionCard
          title="审计日志"
          extra={
            <Button
              className={styles.refreshBtn}
              icon={<ReloadOutlined />}
              loading={auditLoading}
              onClick={loadAudit}
            >
              刷新
            </Button>
          }
        >
          {audit.length === 0 ? (
            <EmptyState title="暂无审计记录" />
          ) : (
            <div className={styles.cardList}>
              {audit.map((item, i) => (
                <div
                  key={`${item.time ?? ''}-${item.tool ?? ''}-${item.actor ?? ''}-${i}`}
                  className={styles.card}
                >
                  <div className={styles.cardHead}>
                    <span className={styles.auditTime}>{item.time || '—'}</span>
                    {item.allowed ? (
                      <StatusTag tone="success">允许</StatusTag>
                    ) : (
                      <StatusTag tone="error">拒绝</StatusTag>
                    )}
                  </div>
                  <div className={styles.cardMeta}>
                    {item.actor || '—'}（{item.role || '—'}）
                  </div>
                  <div className={styles.cardTool}>工具：{item.tool || '—'}</div>
                  <div className={styles.cardDesc}>原因：{item.reason || '—'}</div>
                </div>
              ))}
            </div>
          )}
        </SectionCard>
      </div>
    </PageContainer>
  );
}
