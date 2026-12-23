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
  Progress,
  Popconfirm,
  Row,
  Space,
  Table,
  Tabs,
  message,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import { tokenApi } from '../api';
import { useAuth } from '../context/AuthContext';
import type { MyQuota, TokenDailyPoint, TokenQuota, TokenSummary, TokenUsageRecord } from '../api/types';

interface QuotaForm {
  userId?: string;
  quota: number;
}

/** Token 中台：配额 / 用量流水 / 管理员配额分配 */
export default function TokenCenter() {
  const { user } = useAuth();
  const isAdmin = user?.role === 'ADMIN';

  const [summary, setSummary] = useState<TokenSummary | null>(null);
  const [quota, setQuota] = useState<MyQuota | null>(null);
  const [daily, setDaily] = useState<TokenDailyPoint[]>([]);
  const [records, setRecords] = useState<TokenUsageRecord[]>([]);
  const [recordTotal, setRecordTotal] = useState(0);
  const [recordPage, setRecordPage] = useState(1);
  const [recordLoading, setRecordLoading] = useState(false);
  const [myQuotaModal, setMyQuotaModal] = useState(false);
  const [myQuotaValue, setMyQuotaValue] = useState<number>(0);

  const [adminRows, setAdminRows] = useState<TokenQuota[]>([]);
  const [adminTotal, setAdminTotal] = useState(0);
  const [adminPage, setAdminPage] = useState(1);
  const [adminLoading, setAdminLoading] = useState(false);
  const [adminModal, setAdminModal] = useState(false);
  const [adminSubmitting, setAdminSubmitting] = useState(false);
  const [adminForm] = Form.useForm<QuotaForm>();

  const loadOverview = async () => {
    const [s, q, d] = await Promise.allSettled([
      tokenApi.summary(),
      tokenApi.quota(),
      tokenApi.daily({}),
    ]);
    if (s.status === 'fulfilled') setSummary(s.value);
    if (q.status === 'fulfilled') setQuota(q.value);
    if (d.status === 'fulfilled') setDaily(d.value);
  };

  const loadRecords = async (p = 1) => {
    setRecordLoading(true);
    try {
      const data = await tokenApi.records({ page: p, size: 10 });
      setRecords(data.records);
      setRecordTotal(data.total);
      setRecordPage(p);
    } catch {
      // 拦截器已提示
    } finally {
      setRecordLoading(false);
    }
  };

  const loadAdminQuota = async (p = 1) => {
    setAdminLoading(true);
    try {
      const data = await tokenApi.adminQuotaList({ page: p, size: 10 });
      setAdminRows(data.records);
      setAdminTotal(data.total);
      setAdminPage(p);
    } catch {
      // 拦截器已提示
    } finally {
      setAdminLoading(false);
    }
  };

  useEffect(() => {
    loadOverview();
    loadRecords(1);
    if (isAdmin) loadAdminQuota(1);
  }, []);

  const saveMyQuota = async () => {
    await tokenApi.saveQuota({ quota: myQuotaValue });
    message.success('配额已保存');
    setMyQuotaModal(false);
    loadOverview();
  };

  const submitAdminQuota = async () => {
    const values = await adminForm.validateFields();
    setAdminSubmitting(true);
    try {
      await tokenApi.adminQuotaSave({ userId: values.userId, quota: values.quota });
      message.success('已分配配额');
      setAdminModal(false);
      loadAdminQuota(1);
    } catch {
      // 校验或请求失败
    } finally {
      setAdminSubmitting(false);
    }
  };

  const resetQuota = async (r: TokenQuota) => {
    await tokenApi.resetQuota(r.userId);
    message.success('已重置');
    loadAdminQuota(adminPage);
  };

  const recordColumns: ColumnsType<TokenUsageRecord> = [
    { title: '时间', dataIndex: 'ts', key: 'ts', width: 170, render: (v: number) => (v ? new Date(v).toLocaleString() : '-') },
    { title: '用户', dataIndex: 'username', key: 'username', width: 120 },
    { title: '场景', dataIndex: 'scene', key: 'scene', width: 120 },
    { title: '模式', dataIndex: 'mode', key: 'mode', width: 90 },
    { title: '模型', dataIndex: 'model', key: 'model', ellipsis: true },
    { title: 'Prompt', dataIndex: 'promptTokens', key: 'promptTokens', width: 100 },
    { title: 'Completion', dataIndex: 'completionTokens', key: 'completionTokens', width: 110 },
    { title: '合计', dataIndex: 'totalTokens', key: 'totalTokens', width: 100 },
    { title: '延迟(ms)', dataIndex: 'latencyMs', key: 'latencyMs', width: 100 },
  ];

  const adminColumns: ColumnsType<TokenQuota> = [
    { title: '用户', dataIndex: 'username', key: 'username' },
    { title: '用户 ID', dataIndex: 'userId', key: 'userId', width: 120 },
    { title: '周期', dataIndex: 'period', key: 'period', width: 120 },
    { title: '配额', dataIndex: 'quota', key: 'quota', width: 110 },
    { title: '已用', dataIndex: 'used', key: 'used', width: 110 },
    { title: '剩余', dataIndex: 'remaining', key: 'remaining', width: 110 },
    {
      title: '操作',
      key: 'action',
      width: 150,
      render: (_, r) => (
        <Space size={0}>
          <Button
            type="link"
            size="small"
            onClick={() => {
              adminForm.setFieldsValue({ userId: r.userId, quota: r.quota });
              setAdminModal(true);
            }}
          >
            调整
          </Button>
          <Popconfirm title="重置该用户配额？" onConfirm={() => resetQuota(r)}>
            <Button type="link" size="small" danger>
              重置
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  const trendOption = {
    tooltip: { trigger: 'axis' as const },
    legend: { data: ['Token', '调用次数'] },
    grid: { left: 56, right: 24, top: 32, bottom: 28 },
    xAxis: { type: 'category' as const, data: daily.map((d) => d.day) },
    yAxis: [{ type: 'value' as const, name: 'Token' }, { type: 'value' as const, name: '次数' }],
    series: [
      {
        name: 'Token',
        type: 'line' as const,
        smooth: true,
        areaStyle: { opacity: 0.15 },
        data: daily.map((d) => d.tokens),
      },
      { name: '调用次数', type: 'bar' as const, yAxisIndex: 1, data: daily.map((d) => d.calls) },
    ],
  } as EChartsOption;

  const usedPercent = quota && quota.quota > 0 ? Math.round((quota.used / quota.quota) * 100) : 0;

  const tabItems = [
    {
      key: 'overview',
      label: '总览',
      children: (
        <>
          <Row gutter={[16, 16]}>
            {[
              { title: '调用次数', value: summary?.calls },
              { title: 'Prompt Token', value: summary?.promptTokens },
              { title: 'Completion Token', value: summary?.completionTokens },
              { title: '总 Token', value: summary?.totalTokens },
              { title: '缓存命中', value: summary?.cacheHits },
            ].map((k) => (
              <Col xs={12} sm={8} lg={4} key={k.title}>
                <Card className="enterprise-card">
                  <div className="stat-label">{k.title}</div>
                  <div className="stat-value">{k.value?.toLocaleString() ?? '-'}</div>
                </Card>
              </Col>
            ))}
            <Col xs={12} sm={8} lg={4}>
              <Card className="enterprise-card">
                <div className="stat-label">我的配额</div>
                {quota ? (
                  <>
                    <div className="stat-value">
                      {quota.used.toLocaleString()}
                      <span style={{ fontSize: 13, color: '#8c8c8c' }}> / {quota.quota.toLocaleString()}</span>
                    </div>
                    <Progress
                      percent={usedPercent}
                      size="small"
                      status={usedPercent > 90 ? 'exception' : 'active'}
                    />
                    <div className="stat-sub">
                      {quota.allowed ? '可用' : '停用'} · 周期 {quota.period || '-'}
                    </div>
                  </>
                ) : (
                  <Empty description="暂无配额" />
                )}
                <Button
                  size="small"
                  style={{ marginTop: 8 }}
                  onClick={() => {
                    setMyQuotaValue(quota?.quota ?? 0);
                    setMyQuotaModal(true);
                  }}
                >
                  调整配额
                </Button>
              </Card>
            </Col>
          </Row>
          <Card title="Token 趋势" className="enterprise-card" style={{ marginTop: 16 }}>
            {daily.length ? (
              <ReactECharts option={trendOption} style={{ height: 300 }} />
            ) : (
              <Empty description="暂无用量数据" />
            )}
          </Card>
        </>
      ),
    },
    {
      key: 'records',
      label: '用量流水',
      children: (
        <Card className="enterprise-card">
          <Table<TokenUsageRecord>
            rowKey="id"
            loading={recordLoading}
            dataSource={records}
            columns={recordColumns}
            pagination={{
              current: recordPage,
              pageSize: 10,
              total: recordTotal,
              showTotal: (t) => `共 ${t} 条`,
              onChange: (p) => loadRecords(p),
            }}
            locale={{ emptyText: <Empty description="暂无调用流水" /> }}
          />
        </Card>
      ),
    },
    ...(isAdmin
      ? [
          {
            key: 'admin',
            label: '配额管理',
            children: (
              <Card
                className="enterprise-card"
                title="用户配额分配"
                extra={
                  <Button
                    type="primary"
                    onClick={() => {
                      adminForm.resetFields();
                      setAdminModal(true);
                    }}
                  >
                    分配配额
                  </Button>
                }
              >
                <Table<TokenQuota>
                  rowKey="userId"
                  loading={adminLoading}
                  dataSource={adminRows}
                  columns={adminColumns}
                  pagination={{
                    current: adminPage,
                    pageSize: 10,
                    total: adminTotal,
                    showTotal: (t) => `共 ${t} 个用户`,
                    onChange: (p) => loadAdminQuota(p),
                  }}
                  locale={{ emptyText: <Empty description="暂无用户配额" /> }}
                />
              </Card>
            ),
          },
        ]
      : []),
  ];

  return (
    <div>
      <div style={{ marginBottom: 12 }}>
        <span className="page-hero-title">Token 中台</span>
      </div>
      <Tabs items={tabItems} />

      <Modal
        title="调整我的配额"
        open={myQuotaModal}
        onCancel={() => setMyQuotaModal(false)}
        onOk={saveMyQuota}
      >
        <InputNumber
          min={0}
          value={myQuotaValue}
          onChange={(v) => setMyQuotaValue(v ?? 0)}
          style={{ width: '100%' }}
          addonAfter="Token"
        />
      </Modal>

      <Modal
        title="分配用户配额"
        open={adminModal}
        onCancel={() => setAdminModal(false)}
        onOk={submitAdminQuota}
        confirmLoading={adminSubmitting}
        destroyOnClose
      >
        <Form form={adminForm} layout="vertical">
          <Form.Item name="userId" label="用户 ID" rules={[{ required: true, message: '请输入用户 ID' }]}>
            <Input placeholder="用户 ID" />
          </Form.Item>
          <Form.Item name="quota" label="配额" rules={[{ required: true, message: '请输入配额' }]}>
            <InputNumber min={0} style={{ width: '100%' }} />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
