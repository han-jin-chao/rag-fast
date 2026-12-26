import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Col,
  Descriptions,
  Divider,
  Input,
  Row,
  Select,
  Space,
  Statistic,
  Switch,
  Table,
  Tag,
  Typography,
  message,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { ReloadOutlined, SafetyCertificateOutlined } from '@ant-design/icons';
import {
  approveApproval,
  checkTool,
  createApproval,
  getAudit,
  getPolicies,
  type ApprovalTicket,
  type GuardAuditItem,
  type GuardCheckRequest,
  type GuardDecision,
  type GuardLevel,
  type GuardPolicy,
} from '../api/guardViz';

const { TextArea } = Input;

/** 风险等级 Tag 颜色 */
const LEVEL_COLOR: Record<string, string> = {
  read: 'green',
  write: 'blue',
  dangerous: 'red',
};

/** 风险等级说明 */
const LEVEL_DESC: Record<string, string> = {
  read: '只读检索，USER 可用',
  write: '计算/组帧类，USER 可用但受作用域约束',
  dangerous: '外发/写入类，需二次确认，仅 ADMIN/REVIEWER',
};

/** 提取接口错误信息 */
function errMsg(e: unknown): string {
  const err = e as {
    response?: { data?: { detail?: string; message?: string } };
    message?: string;
  };
  return err?.response?.data?.detail || err?.response?.data?.message || err?.message || '请求失败';
}

/** 解析参数 JSON 文本：空返回 {}，非法返回 null 并提示 */
function parseArgs(text: string): Record<string, unknown> | null {
  const raw = (text || '').trim();
  if (!raw) return {};
  try {
    const parsed = JSON.parse(raw);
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

/** 越权防护中心：策略矩阵、在线校验、审批、审计日志 */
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

  /** 策略矩阵表格列 */
  const policyColumns: ColumnsType<{ tool: string } & GuardPolicy> = [
    { title: '工具', dataIndex: 'tool', width: 220 },
    {
      title: '风险等级',
      dataIndex: 'level',
      width: 110,
      render: (v: GuardLevel) => (
        <Tag color={LEVEL_COLOR[v] || 'default'}>{v || '—'}</Tag>
      ),
    },
    { title: '最小角色', dataIndex: 'min_role', width: 120, render: (v: string) => v || 'USER' },
    {
      title: '说明',
      dataIndex: 'desc',
      render: (_: unknown, r) => {
        const base = LEVEL_DESC[r.level || ''] || '—';
        return (
          <Space size={[4, 0]} wrap>
            <span>{base}</span>
            {r.requires_confirmation ? <Tag color="orange">需二次确认</Tag> : null}
          </Space>
        );
      },
    },
  ];

  const policyRows = useMemo(
    () => Object.entries(policies).map(([tool, p]) => ({ tool, ...p })),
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

  /** 审计表格列 */
  const auditColumns: ColumnsType<GuardAuditItem> = [
    { title: '时间', dataIndex: 'time', width: 170, render: (v: string) => v || '—' },
    { title: 'actor', dataIndex: 'actor', width: 120, render: (v: string) => v || '—' },
    { title: 'role', dataIndex: 'role', width: 100, render: (v: string) => v || '—' },
    { title: '工具', dataIndex: 'tool', width: 200, ellipsis: true },
    {
      title: 'allowed',
      dataIndex: 'allowed',
      width: 100,
      render: (v: boolean) => (v ? <Tag color="green">允许</Tag> : <Tag color="red">拒绝</Tag>),
    },
    { title: 'reason', dataIndex: 'reason', ellipsis: true, render: (v: string) => v || '—' },
  ];

  /** 审批单表格列 */
  const ticketColumns: ColumnsType<ApprovalTicket> = [
    { title: '审批单', dataIndex: 'ticket_id', width: 200, ellipsis: true },
    { title: '工具', dataIndex: 'tool_name', width: 180, ellipsis: true },
    { title: '申请人', dataIndex: 'actor', width: 110, render: (v: string) => v || '—' },
    {
      title: '状态',
      dataIndex: 'status',
      width: 110,
      render: (v: string) =>
        v === 'approved' ? (
          <Tag color="green">已通过</Tag>
        ) : v === 'expired' ? (
          <Tag color="default">已过期</Tag>
        ) : (
          <Tag color="orange">待审批</Tag>
        ),
    },
    { title: '理由', dataIndex: 'reason', ellipsis: true, render: (v: string) => v || '—' },
    {
      title: '操作',
      key: 'action',
      width: 110,
      render: (_, r) =>
        (r.status || 'pending') === 'pending' ? (
          <Button
            type="link"
            size="small"
            loading={approvingId === r.ticket_id}
            onClick={() => r.ticket_id && handleApprove(r.ticket_id)}
          >
            审批
          </Button>
        ) : (
          '—'
        ),
    },
  ];

  const toolOptions = useMemo(
    () => Object.keys(policies).map((k) => ({ value: k, label: k })),
    [policies],
  );

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      {/* 顶部说明 */}
      <Card className="enterprise-card">
        <Space direction="vertical" size={4} style={{ width: '100%' }}>
          <div className="page-hero-title">越权防护中心</div>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            工具白名单 + 角色/部门 + 作用域 + 二次确认 + 参数范围的五层越权防护。
          </Typography.Text>
        </Space>
      </Card>

      <Alert
        type="info"
        showIcon
        message="越权防护"
        description="白名单 → 角色/部门 → 作用域 → 二次确认 → 参数范围：每次工具调用依次经过五层校验，任一不通过即拒绝。"
      />

      {/* KPI */}
      <Row gutter={[16, 16]}>
        <Col xs={24} sm={12} lg={6}>
          <Card className="enterprise-card" size="small">
            <Statistic title="策略数" value={Object.keys(policies).length} suffix="个工具" />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card className="enterprise-card" size="small">
            <Statistic
              title="read 只读"
              value={levelCounts.read}
              valueStyle={{ color: '#52c41a' }}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card className="enterprise-card" size="small">
            <Statistic
              title="write 计算"
              value={levelCounts.write}
              valueStyle={{ color: '#1677ff' }}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card className="enterprise-card" size="small">
            <Statistic
              title="dangerous 危险"
              value={levelCounts.dangerous}
              valueStyle={{ color: '#ff4d4f' }}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card className="enterprise-card" size="small">
            <Statistic title="最近审计" value={audit.length} suffix="条" />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card className="enterprise-card" size="small">
            <Statistic
              title="待审批"
              value={pendingCount}
              valueStyle={{ color: pendingCount > 0 ? '#faad14' : undefined }}
            />
          </Card>
        </Col>
      </Row>

      {/* 策略矩阵 */}
      <Card
        title="策略矩阵"
        className="enterprise-card"
        extra={
          <Button icon={<ReloadOutlined />} loading={policiesLoading} onClick={loadPolicies}>
            刷新
          </Button>
        }
      >
        <Table
          rowKey="tool"
          size="small"
          loading={policiesLoading}
          columns={policyColumns}
          dataSource={policyRows}
          pagination={false}
          locale={{ emptyText: '暂无策略数据' }}
        />
      </Card>

      {/* 在线校验 */}
      <Card
        title={
          <Space>
            <SafetyCertificateOutlined />
            <span>在线校验</span>
          </Space>
        }
        className="enterprise-card"
      >
        <Row gutter={16}>
          <Col xs={24} md={6}>
            <div style={{ marginBottom: 8, fontSize: 12 }}>工具</div>
            <Select
              style={{ width: '100%' }}
              value={checkToolName}
              onChange={setCheckToolName}
              options={toolOptions}
              showSearch
              optionFilterProp="label"
              placeholder="选择工具"
            />
          </Col>
          <Col xs={24} md={6}>
            <div style={{ marginBottom: 8, fontSize: 12 }}>角色</div>
            <Select
              style={{ width: '100%' }}
              value={checkRole}
              onChange={setCheckRole}
              options={['USER', 'REVIEWER', 'ADMIN'].map((r) => ({ value: r, label: r }))}
            />
          </Col>
          <Col xs={24} md={6}>
            <div style={{ marginBottom: 8, fontSize: 12 }}>已二次确认</div>
            <Switch
              checked={checkConfirmed}
              onChange={setCheckConfirmed}
              checkedChildren="已确认"
              unCheckedChildren="未确认"
            />
          </Col>
          <Col xs={24} md={6}>
            <div style={{ marginBottom: 8, fontSize: 12 }}>&nbsp;</div>
            <Button type="primary" loading={checking} onClick={handleCheck}>
              校验
            </Button>
          </Col>
        </Row>
        <div style={{ marginTop: 8, marginBottom: 8, fontSize: 12 }}>参数（JSON）</div>
        <TextArea
          rows={3}
          value={checkArgsText}
          onChange={(e) => setCheckArgsText(e.target.value)}
          placeholder='{"meter_id": "M001"}'
        />
        {decision ? (
          <Descriptions
            style={{ marginTop: 16 }}
            size="small"
            bordered
            column={2}
            items={[
              {
                key: 'allowed',
                label: 'allowed',
                children: decision.allowed ? (
                  <Tag color="green">允许</Tag>
                ) : (
                  <Tag color="red">拒绝</Tag>
                ),
              },
              { key: 'level', label: 'level', children: decision.level || '—' },
              {
                key: 'requires_confirmation',
                label: 'requires_confirmation',
                children: decision.requires_confirmation ? (
                  <Tag color="orange">需要确认</Tag>
                ) : (
                  '否'
                ),
              },
              {
                key: 'ticket_id',
                label: 'ticket_id',
                children: decision.ticket_id || '—',
              },
              {
                key: 'reason',
                label: 'reason',
                span: 2,
                children: decision.reason || '—',
              },
              {
                key: 'scope_applied',
                label: 'scope_applied',
                span: 2,
                children: (
                  <Typography.Text code style={{ whiteSpace: 'pre-wrap' }}>
                    {JSON.stringify(decision.scope_applied ?? {}, null, 2)}
                  </Typography.Text>
                ),
              },
            ]}
          />
        ) : (
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            点击「校验」后展示 allowed / reason / requires_confirmation / ticket_id / scope_applied。
          </Typography.Text>
        )}
      </Card>

      {/* 审批 */}
      <Card title="审批" className="enterprise-card">
        <Row gutter={16}>
          <Col xs={24} md={6}>
            <div style={{ marginBottom: 8, fontSize: 12 }}>工具</div>
            <Select
              style={{ width: '100%' }}
              value={appTool}
              onChange={setAppTool}
              options={toolOptions}
              showSearch
              optionFilterProp="label"
            />
          </Col>
          <Col xs={24} md={10}>
            <div style={{ marginBottom: 8, fontSize: 12 }}>参数（JSON）</div>
            <TextArea
              rows={2}
              value={appArgsText}
              onChange={(e) => setAppArgsText(e.target.value)}
              placeholder='{"meter_id": "M001"}'
            />
          </Col>
          <Col xs={24} md={8}>
            <div style={{ marginBottom: 8, fontSize: 12 }}>理由</div>
            <TextArea
              rows={2}
              value={appReason}
              onChange={(e) => setAppReason(e.target.value)}
              placeholder="填写申请理由"
            />
          </Col>
        </Row>
        <div style={{ marginTop: 8 }}>
          <Button type="primary" loading={creating} onClick={handleCreateApproval}>
            创建审批单
          </Button>
        </div>
        <Divider style={{ margin: '16px 0' }} />
        <Table
          rowKey={(r) => r.ticket_id || String(Math.random())}
          size="small"
          columns={ticketColumns}
          dataSource={tickets}
          pagination={false}
          locale={{ emptyText: '暂无审批单，先在上方创建' }}
        />
      </Card>

      {/* 审计日志 */}
      <Card
        title="审计日志"
        className="enterprise-card"
        extra={
          <Button icon={<ReloadOutlined />} loading={auditLoading} onClick={loadAudit}>
            刷新
          </Button>
        }
      >
        <Table
          rowKey={(r, i) => `${r.time || ''}-${r.tool || ''}-${i}`}
          size="small"
          loading={auditLoading}
          columns={auditColumns}
          dataSource={audit}
          pagination={audit.length > 20 ? { pageSize: 20 } : false}
          scroll={{ x: 'max-content' }}
          locale={{ emptyText: '暂无审计记录' }}
        />
      </Card>
    </Space>
  );
}
