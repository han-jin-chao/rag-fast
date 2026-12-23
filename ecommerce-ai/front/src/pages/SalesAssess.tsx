import { useEffect, useState } from 'react';
import {
  Button,
  Card,
  Col,
  Empty,
  Form,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Row,
  Select,
  Space,
  Switch,
  Table,
  Tabs,
  Tag,
  message,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { PlusOutlined, ReloadOutlined } from '@ant-design/icons';
import { assessApi } from '../api';
import type {
  AssessCommission,
  AssessPeriod,
  AssessRule,
  AssessTarget,
} from '../api/types';

interface PeriodForm {
  id?: number;
  name: string;
  startDate: string;
  endDate: string;
  status?: string;
}

interface TargetForm {
  userId: number;
  metricCode: string;
  metricName?: string;
  targetValue: number;
  weight?: number;
  unit?: string;
}

interface ScoreForm {
  userId: number;
  dimension: string;
  score: number;
  weight?: number;
}

interface RuleForm {
  name: string;
  metricCode: string;
  ruleType?: string;
  weightScore?: number;
  configJson?: string;
  redLine?: boolean;
  enabled?: boolean;
}

/** 从宽松对象中按候选键取数值（后端字段命名不确定时容错） */
function pickNumber(source: Record<string, unknown>, keys: string[]): number | null {
  for (const key of keys) {
    const v = source[key];
    if (typeof v === 'number' && Number.isFinite(v)) return v;
    if (typeof v === 'string') {
      const n = Number(v);
      if (v.trim() !== '' && Number.isFinite(n)) return n;
    }
  }
  return null;
}

/** 销售考核：考核周期 / 目标与评分 / 考核规则 / 提成核算 */
export default function SalesAssess() {
  // ---- 考核周期 ----
  const [periods, setPeriods] = useState<AssessPeriod[]>([]);
  const [periodTotal, setPeriodTotal] = useState(0);
  const [periodPage, setPeriodPage] = useState(1);
  const [periodLoading, setPeriodLoading] = useState(false);
  const [periodModal, setPeriodModal] = useState(false);
  const [editingPeriod, setEditingPeriod] = useState<AssessPeriod | null>(null);
  const [periodForm] = Form.useForm<PeriodForm>();

  // ---- 目标与评分 ----
  const [curPeriodId, setCurPeriodId] = useState<number | null>(null);
  const [targets, setTargets] = useState<AssessTarget[]>([]);
  const [targetLoading, setTargetLoading] = useState(false);
  const [targetModal, setTargetModal] = useState(false);
  const [scoreModal, setScoreModal] = useState(false);
  const [summary, setSummary] = useState<Record<string, unknown> | null>(null);
  const [targetForm] = Form.useForm<TargetForm>();
  const [scoreForm] = Form.useForm<ScoreForm>();

  // ---- 考核规则 ----
  const [rules, setRules] = useState<AssessRule[]>([]);
  const [ruleLoading, setRuleLoading] = useState(false);
  const [ruleModal, setRuleModal] = useState(false);
  const [editingRule, setEditingRule] = useState<AssessRule | null>(null);
  const [ruleForm] = Form.useForm<RuleForm>();

  // ---- 提成核算 ----
  const [commissionPeriodId, setCommissionPeriodId] = useState<number | null>(null);
  const [commissionUserId, setCommissionUserId] = useState<number | null>(null);
  const [commissionBase, setCommissionBase] = useState<number>(0);
  const [commissionRows, setCommissionRows] = useState<AssessCommission[]>([]);
  const [commissionLoading, setCommissionLoading] = useState(false);

  // ---------- 周期 ----------
  const loadPeriods = async (p = 1) => {
    setPeriodLoading(true);
    try {
      const data = await assessApi.periods({ page: p, size: 10 });
      setPeriods(data.records);
      setPeriodTotal(data.total);
      setPeriodPage(p);
      if (curPeriodId === null && data.records.length > 0) {
        setCurPeriodId(data.records[0].id);
      }
    } catch {
      // 拦截器已提示
    } finally {
      setPeriodLoading(false);
    }
  };

  const openPeriodCreate = () => {
    setEditingPeriod(null);
    periodForm.resetFields();
    periodForm.setFieldsValue({ status: 'ACTIVE' });
    setPeriodModal(true);
  };

  const openPeriodEdit = (r: AssessPeriod) => {
    setEditingPeriod(r);
    periodForm.setFieldsValue({
      id: r.id,
      name: r.name,
      startDate: r.startDate,
      endDate: r.endDate,
      status: r.status,
    });
    setPeriodModal(true);
  };

  const submitPeriod = async () => {
    const values = await periodForm.validateFields();
    const payload: Record<string, unknown> = { ...values };
    try {
      if (editingPeriod) {
        await assessApi.updatePeriod(editingPeriod.id, payload);
        message.success('已更新考核周期');
      } else {
        await assessApi.createPeriod(payload);
        message.success('已创建考核周期');
      }
      setPeriodModal(false);
      loadPeriods(periodPage);
    } catch {
      // 校验或请求失败
    }
  };

  const removePeriod = async (r: AssessPeriod) => {
    try {
      await assessApi.removePeriod(r.id);
      message.success('已删除考核周期');
      loadPeriods(periodPage);
    } catch {
      // 拦截器已提示
    }
  };

  const periodColumns: ColumnsType<AssessPeriod> = [
    { title: '名称', dataIndex: 'name', key: 'name' },
    {
      title: '起止日期',
      key: 'range',
      render: (_, r) => `${r.startDate} ~ ${r.endDate}`,
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 120,
      render: (v?: string) => <Tag color={v === 'ACTIVE' ? 'green' : 'default'}>{v ?? '-'}</Tag>,
    },
    {
      title: '操作',
      key: 'action',
      width: 140,
      render: (_, r) => (
        <Space size={0}>
          <Button type="link" size="small" onClick={() => openPeriodEdit(r)}>
            编辑
          </Button>
          <Popconfirm title="确认删除该考核周期？" onConfirm={() => removePeriod(r)}>
            <Button type="link" size="small" danger>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  // ---------- 目标与评分 ----------
  const loadTargets = async (periodId: number | null) => {
    if (periodId === null) {
      setTargets([]);
      return;
    }
    setTargetLoading(true);
    try {
      const data = await assessApi.targets({ periodId, page: 1, size: 20 });
      setTargets(data.records);
    } catch {
      // 拦截器已提示
    } finally {
      setTargetLoading(false);
    }
  };

  const loadSummary = async (periodId: number | null) => {
    if (periodId === null) {
      setSummary(null);
      return;
    }
    try {
      setSummary(await assessApi.scoreSummary(periodId));
    } catch {
      // 拦截器已提示
    }
  };

  const openTargetCreate = () => {
    targetForm.resetFields();
    setTargetModal(true);
  };

  const submitTarget = async () => {
    if (curPeriodId === null) {
      message.warning('请先选择考核周期');
      return;
    }
    const values = await targetForm.validateFields();
    try {
      const item: Record<string, unknown> = { ...values, periodId: curPeriodId };
      await assessApi.saveTargets({ periodId: curPeriodId, items: [item] });
      message.success('已新增目标');
      setTargetModal(false);
      loadTargets(curPeriodId);
    } catch {
      // 校验或请求失败
    }
  };

  const submitScore = async () => {
    if (curPeriodId === null) {
      message.warning('请先选择考核周期');
      return;
    }
    const values = await scoreForm.validateFields();
    try {
      const payload: Record<string, unknown> = { ...values, periodId: curPeriodId };
      await assessApi.saveScores([payload]);
      message.success('评分已录入');
      setScoreModal(false);
      loadSummary(curPeriodId);
    } catch {
      // 校验或请求失败
    }
  };

  const targetColumns: ColumnsType<AssessTarget> = [
    { title: '用户ID', dataIndex: 'userId', key: 'userId', width: 100 },
    { title: '指标', dataIndex: 'metricCode', key: 'metricCode' },
    { title: '指标名称', dataIndex: 'metricName', key: 'metricName', ellipsis: true },
    { title: '目标值', dataIndex: 'targetValue', key: 'targetValue', width: 100 },
    {
      title: '实际值',
      dataIndex: 'actualValue',
      key: 'actualValue',
      width: 100,
      render: (v?: number | null) => (v === null || v === undefined ? '-' : v),
    },
    { title: '权重', dataIndex: 'weight', key: 'weight', width: 90 },
    { title: '单位', dataIndex: 'unit', key: 'unit', width: 90 },
  ];

  const summaryStats = summary
    ? [
        { label: '人数', value: pickNumber(summary, ['userCount', 'count', 'total', '人数']) },
        { label: '平均分', value: pickNumber(summary, ['avgScore', 'averageScore', 'avg', '平均分']) },
        { label: '最高分', value: pickNumber(summary, ['maxScore', 'max', '最高分']) },
        { label: '红线人数', value: pickNumber(summary, ['redLineCount', 'redLineNum', 'redLine', '红线人数']) },
      ]
    : [];

  // ---------- 考核规则 ----------
  const loadRules = async () => {
    setRuleLoading(true);
    try {
      setRules(await assessApi.rules());
    } catch {
      // 拦截器已提示
    } finally {
      setRuleLoading(false);
    }
  };

  const openRuleCreate = () => {
    setEditingRule(null);
    ruleForm.resetFields();
    ruleForm.setFieldsValue({ redLine: false, enabled: true });
    setRuleModal(true);
  };

  const openRuleEdit = (r: AssessRule) => {
    setEditingRule(r);
    ruleForm.setFieldsValue({
      name: r.name,
      metricCode: r.metricCode,
      ruleType: r.ruleType,
      weightScore: pickNumber(r as Record<string, unknown>, ['weightScore', 'weight', 'score']) ?? undefined,
      configJson: r.configJson,
      redLine: Number(r.redLine) === 1,
      enabled: Number(r.enabled) === 1,
    });
    setRuleModal(true);
  };

  const submitRule = async () => {
    const values = await ruleForm.validateFields();
    const payload: Record<string, unknown> = {
      ...values,
      redLine: values.redLine ? 1 : 0,
      enabled: values.enabled ? 1 : 0,
    };
    try {
      if (editingRule) {
        await assessApi.updateRule(editingRule.id, payload);
        message.success('已更新规则');
      } else {
        await assessApi.createRule(payload);
        message.success('已创建规则');
      }
      setRuleModal(false);
      loadRules();
    } catch {
      // 校验或请求失败
    }
  };

  const removeRule = async (r: AssessRule) => {
    try {
      await assessApi.removeRule(r.id);
      message.success('已删除规则');
      loadRules();
    } catch {
      // 拦截器已提示
    }
  };

  const ruleColumns: ColumnsType<AssessRule> = [
    { title: '名称', dataIndex: 'name', key: 'name' },
    { title: '指标', dataIndex: 'metricCode', key: 'metricCode', width: 140 },
    { title: '类型', dataIndex: 'ruleType', key: 'ruleType', width: 110 },
    {
      title: '权重分',
      key: 'weightScore',
      width: 90,
      render: (_, r) => {
        const v = pickNumber(r as Record<string, unknown>, ['weightScore', 'weight', 'score']);
        return v === null ? '-' : v;
      },
    },
    {
      title: '是否红线',
      dataIndex: 'redLine',
      key: 'redLine',
      width: 100,
      render: (v?: number) => (
        <Tag color={Number(v) === 1 ? 'red' : 'default'}>{Number(v) === 1 ? '是' : '否'}</Tag>
      ),
    },
    {
      title: '启用',
      dataIndex: 'enabled',
      key: 'enabled',
      width: 90,
      render: (v?: number) => <Tag color={Number(v) === 1 ? 'green' : 'default'}>{Number(v) === 1 ? '启用' : '停用'}</Tag>,
    },
    {
      title: '操作',
      key: 'action',
      width: 140,
      render: (_, r) => (
        <Space size={0}>
          <Button type="link" size="small" onClick={() => openRuleEdit(r)}>
            编辑
          </Button>
          <Popconfirm title="确认删除该规则？" onConfirm={() => removeRule(r)}>
            <Button type="link" size="small" danger>
              删除
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  // ---------- 提成核算 ----------
  const runCommission = async () => {
    if (commissionPeriodId === null) {
      message.warning('请选择考核周期');
      return;
    }
    if (commissionUserId === null) {
      message.warning('请输入用户ID');
      return;
    }
    setCommissionLoading(true);
    try {
      const res = await assessApi.calcCommission({
        periodId: commissionPeriodId,
        userId: commissionUserId,
        baseAmount: commissionBase,
      });
      setCommissionRows([res]);
      message.success('核算完成');
    } catch {
      // 拦截器已提示
    } finally {
      setCommissionLoading(false);
    }
  };

  const commissionColumns: ColumnsType<AssessCommission> = [
    { title: '用户ID', dataIndex: 'userId', key: 'userId', width: 100 },
    { title: '基本工资', dataIndex: 'baseAmount', key: 'baseAmount', width: 120 },
    { title: '绩效系数', dataIndex: 'perfFactor', key: 'perfFactor', width: 120 },
    { title: '提成', dataIndex: 'commission', key: 'commission', width: 120 },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 120,
      render: (v?: string) => <Tag color={v === 'DONE' ? 'green' : 'default'}>{v ?? '-'}</Tag>,
    },
  ];

  useEffect(() => {
    loadPeriods(1);
    loadRules();
  }, []);

  useEffect(() => {
    loadTargets(curPeriodId);
    loadSummary(curPeriodId);
  }, [curPeriodId]);

  const periodOptions = periods.map((p) => ({ label: p.name, value: p.id }));

  const tabItems = [
    {
      key: 'periods',
      label: '考核周期',
      children: (
        <Card
          className="enterprise-card"
          extra={
            <Button type="primary" icon={<PlusOutlined />} onClick={openPeriodCreate}>
              新建周期
            </Button>
          }
        >
          <Table<AssessPeriod>
            rowKey="id"
            loading={periodLoading}
            dataSource={periods}
            columns={periodColumns}
            pagination={{
              current: periodPage,
              pageSize: 10,
              total: periodTotal,
              showTotal: (t) => `共 ${t} 条`,
              onChange: (p) => loadPeriods(p),
            }}
            locale={{ emptyText: <Empty description="暂无考核周期" /> }}
          />
        </Card>
      ),
    },
    {
      key: 'targets',
      label: '目标与评分',
      children: (
        <Row gutter={[16, 16]}>
          <Col span={16}>
            <Card
              className="enterprise-card"
              title="目标列表"
              extra={
                <Space wrap>
                  <Select
                    placeholder="选择考核周期"
                    value={curPeriodId}
                    onChange={(v) => setCurPeriodId(v)}
                    options={periodOptions}
                    style={{ width: 180 }}
                  />
                  <Button type="primary" icon={<PlusOutlined />} onClick={openTargetCreate}>
                    新增目标
                  </Button>
                  <Button onClick={() => setScoreModal(true)}>评分录入</Button>
                </Space>
              }
            >
              <Table<AssessTarget>
                rowKey="id"
                loading={targetLoading}
                dataSource={targets}
                columns={targetColumns}
                pagination={false}
                locale={{ emptyText: <Empty description="请选择周期后查看目标" /> }}
              />
            </Card>
          </Col>
          <Col span={8}>
            <Card className="enterprise-card" title="评分汇总">
              {summaryStats.length ? (
                <Row gutter={[12, 12]}>
                  {summaryStats.map((s) => (
                    <Col span={12} key={s.label}>
                      <div className="stat-label">{s.label}</div>
                      <div className="stat-value">{s.value === null ? '-' : s.value}</div>
                    </Col>
                  ))}
                </Row>
              ) : (
                <Empty description="暂无评分汇总" />
              )}
            </Card>
          </Col>
        </Row>
      ),
    },
    {
      key: 'rules',
      label: '考核规则',
      children: (
        <Card
          className="enterprise-card"
          extra={
            <Space>
              <Button icon={<ReloadOutlined />} onClick={loadRules}>
                刷新
              </Button>
              <Button type="primary" icon={<PlusOutlined />} onClick={openRuleCreate}>
                新建规则
              </Button>
            </Space>
          }
        >
          <Table<AssessRule>
            rowKey="id"
            loading={ruleLoading}
            dataSource={rules}
            columns={ruleColumns}
            pagination={false}
            locale={{ emptyText: <Empty description="暂无考核规则" /> }}
          />
        </Card>
      ),
    },
    {
      key: 'commission',
      label: '提成核算',
      children: (
        <Card
          className="enterprise-card"
          extra={
            <Space wrap>
              <Select
                placeholder="选择考核周期"
                value={commissionPeriodId}
                onChange={(v) => setCommissionPeriodId(v)}
                options={periodOptions}
                style={{ width: 180 }}
              />
              <InputNumber
                placeholder="用户ID"
                value={commissionUserId}
                onChange={(v) => setCommissionUserId(v === null ? null : Number(v))}
                style={{ width: 140 }}
              />
              <InputNumber
                placeholder="基本工资"
                value={commissionBase}
                onChange={(v) => setCommissionBase(Number(v ?? 0))}
                style={{ width: 140 }}
              />
              <Button type="primary" loading={commissionLoading} onClick={runCommission}>
                核算
              </Button>
            </Space>
          }
        >
          <Table<AssessCommission>
            rowKey="id"
            loading={commissionLoading}
            dataSource={commissionRows}
            columns={commissionColumns}
            pagination={false}
            locale={{ emptyText: <Empty description="选择周期与用户后点击核算" /> }}
          />
        </Card>
      ),
    },
  ];

  return (
    <div>
      <div style={{ marginBottom: 12 }}>
        <span className="page-hero-title">销售考核</span>
      </div>
      <Tabs items={tabItems} />

      {/* 周期表单 */}
      <Modal
        title={editingPeriod ? '编辑考核周期' : '新建考核周期'}
        open={periodModal}
        onCancel={() => setPeriodModal(false)}
        onOk={submitPeriod}
        destroyOnClose
      >
        <Form form={periodForm} layout="vertical">
          <Form.Item name="name" label="名称" rules={[{ required: true, message: '请输入名称' }]}>
            <Input placeholder="如：2026年第一季度" />
          </Form.Item>
          <Form.Item name="startDate" label="开始日期" rules={[{ required: true, message: '请输入开始日期' }]}>
            <Input placeholder="yyyy-MM-dd" />
          </Form.Item>
          <Form.Item name="endDate" label="结束日期" rules={[{ required: true, message: '请输入结束日期' }]}>
            <Input placeholder="yyyy-MM-dd" />
          </Form.Item>
          <Form.Item name="status" label="状态">
            <Input placeholder="如：ACTIVE" />
          </Form.Item>
        </Form>
      </Modal>

      {/* 新增目标 */}
      <Modal title="新增目标" open={targetModal} onCancel={() => setTargetModal(false)} onOk={submitTarget} destroyOnClose>
        <Form form={targetForm} layout="vertical">
          <Form.Item name="userId" label="用户ID" rules={[{ required: true, message: '请输入用户ID' }]}>
            <InputNumber style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item name="metricCode" label="指标编码" rules={[{ required: true, message: '请输入指标编码' }]}>
            <Input placeholder="如：salesAmount" />
          </Form.Item>
          <Form.Item name="metricName" label="指标名称">
            <Input placeholder="如：销售额" />
          </Form.Item>
          <Form.Item name="targetValue" label="目标值" rules={[{ required: true, message: '请输入目标值' }]}>
            <InputNumber style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item name="weight" label="权重">
            <InputNumber style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item name="unit" label="单位">
            <Input placeholder="如：元" />
          </Form.Item>
        </Form>
      </Modal>

      {/* 评分录入 */}
      <Modal title="评分录入" open={scoreModal} onCancel={() => setScoreModal(false)} onOk={submitScore} destroyOnClose>
        <Form form={scoreForm} layout="vertical">
          <Form.Item name="userId" label="用户ID" rules={[{ required: true, message: '请输入用户ID' }]}>
            <InputNumber style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item name="dimension" label="评分维度" rules={[{ required: true, message: '请输入评分维度' }]}>
            <Input placeholder="如：业绩达成" />
          </Form.Item>
          <Form.Item name="score" label="得分" rules={[{ required: true, message: '请输入得分' }]}>
            <InputNumber style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item name="weight" label="权重">
            <InputNumber style={{ width: '100%' }} />
          </Form.Item>
        </Form>
      </Modal>

      {/* 规则表单 */}
      <Modal
        title={editingRule ? '编辑考核规则' : '新建考核规则'}
        open={ruleModal}
        onCancel={() => setRuleModal(false)}
        onOk={submitRule}
        destroyOnClose
      >
        <Form form={ruleForm} layout="vertical">
          <Form.Item name="name" label="名称" rules={[{ required: true, message: '请输入名称' }]}>
            <Input />
          </Form.Item>
          <Form.Item name="metricCode" label="指标" rules={[{ required: true, message: '请输入指标编码' }]}>
            <Input />
          </Form.Item>
          <Form.Item name="ruleType" label="类型">
            <Input placeholder="如：threshold" />
          </Form.Item>
          <Form.Item name="weightScore" label="权重分">
            <InputNumber style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item name="configJson" label="配置(JSON)">
            <Input.TextArea rows={4} placeholder='{"min":0,"max":100}' />
          </Form.Item>
          <Form.Item name="redLine" label="是否红线" valuePropName="checked">
            <Switch />
          </Form.Item>
          <Form.Item name="enabled" label="启用" valuePropName="checked">
            <Switch />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}