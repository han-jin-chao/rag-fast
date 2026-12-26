import { useEffect, useState } from 'react';
import {
  Button,
  Form,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Progress,
  Space,
  Tabs,
  message,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { PlusOutlined, ReloadOutlined } from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import { tokenApi } from '../../api';
import type {
  MyQuota,
  TokenDailyPoint,
  TokenQuota,
  TokenSummary,
  TokenUsageRecord,
} from '../../api/types';
import { pickSummary } from '../../api/types';
import { useAuth } from '../../context/AuthContext';
import {
  ChartCard,
  DataTable,
  EmptyState,
  PageContainer,
  SectionCard,
  StatCard,
  StatusTag,
} from '../../components/ui';
import { formatDateTime, formatDuration, formatNumber } from '../../lib/format';
import styles from './TokenCenterPage.module.css';

/** 每页条数：与后端默认分页一致 */
export const TOKEN_PAGE_SIZE = 10;

/** Token 中台分栏 */
export type TokenTab = 'overview' | 'records' | 'admin';

/** 配额分配表单值 */
export interface QuotaForm {
  userId?: string;
  quota: number;
}

/** 用量流水列（桌面端；移动端卡片由 TokenCenterMobile 自行渲染） */
export const recordColumns: ColumnsType<TokenUsageRecord> = [
  {
    title: '时间',
    dataIndex: 'ts',
    key: 'ts',
    width: 170,
    render: (v: number) => formatDateTime(v),
  },
  { title: '用户', dataIndex: 'username', key: 'username', width: 120 },
  { title: '场景', dataIndex: 'scene', key: 'scene', width: 120 },
  { title: '模式', dataIndex: 'mode', key: 'mode', width: 90 },
  { title: '模型', dataIndex: 'model', key: 'model', ellipsis: true },
  {
    title: 'Prompt',
    dataIndex: 'promptTokens',
    key: 'promptTokens',
    width: 100,
    render: (v: number) => formatNumber(v),
  },
  {
    title: 'Completion',
    dataIndex: 'completionTokens',
    key: 'completionTokens',
    width: 110,
    render: (v: number) => formatNumber(v),
  },
  {
    title: '合计',
    dataIndex: 'totalTokens',
    key: 'totalTokens',
    width: 100,
    render: (v: number) => formatNumber(v),
  },
  {
    title: '延迟',
    dataIndex: 'latencyMs',
    key: 'latencyMs',
    width: 100,
    render: (v: number) => formatDuration(v),
  },
];

/** Token 趋势图配置：Token 面积线 + 调用次数柱（双 Y 轴），桌面与移动端共用 */
export function buildTrendOption(daily: TokenDailyPoint[]): EChartsOption {
  return {
    tooltip: { trigger: 'axis' },
    legend: { data: ['总 Token', '输出 Token'] },
    grid: { left: 56, right: 24, top: 32, bottom: 28 },
    xAxis: { type: 'category', data: daily.map((d) => d.date) },
    yAxis: [
      { type: 'value', name: 'Token' },
      { type: 'value', name: 'Token' },
    ],
    series: [
      {
        name: '总 Token',
        type: 'line',
        smooth: true,
        areaStyle: { opacity: 0.15 },
        data: daily.map((d) => d.totalTokens),
      },
      { name: '输出 Token', type: 'bar', yAxisIndex: 1, data: daily.map((d) => d.outputTokens) },
    ],
  };
}

/**
 * Token 中台共享状态与操作：配额 / 用量流水 / 管理员配额分配。
 * 桌面端与移动端共用同一份逻辑，避免两套页面各自维护状态导致行为漂移。
 */
export function useTokenCenter() {
  const { isAdmin } = useAuth();

  const [tab, setTab] = useState<TokenTab>('overview');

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

  /** 总览三件套：单项失败不影响其余展示（与原页面 allSettled 口径一致） */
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
      const data = await tokenApi.records({ page: p, size: TOKEN_PAGE_SIZE });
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
      const data = await tokenApi.adminQuotaList({ page: p, size: TOKEN_PAGE_SIZE });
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
    void loadOverview();
    void loadRecords(1);
    if (isAdmin) void loadAdminQuota(1);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const openMyQuotaModal = () => {
    setMyQuotaValue(quota?.quota ?? 0);
    setMyQuotaModal(true);
  };

  const saveMyQuota = async () => {
    await tokenApi.saveQuota({ quota: myQuotaValue });
    message.success('配额已保存');
    setMyQuotaModal(false);
    void loadOverview();
  };

  const openAdminModal = (record?: TokenQuota) => {
    if (record) {
      adminForm.setFieldsValue({ userId: record.userId, quota: record.quota });
    } else {
      adminForm.resetFields();
    }
    setAdminModal(true);
  };

  const submitAdminQuota = async () => {
    setAdminSubmitting(true);
    try {
      const values = await adminForm.validateFields();
      await tokenApi.adminQuotaSave({ userId: values.userId, quota: values.quota });
      message.success('已分配配额');
      setAdminModal(false);
      void loadAdminQuota(1);
    } catch {
      // 校验或请求失败
    } finally {
      setAdminSubmitting(false);
    }
  };

  const resetQuota = async (r: TokenQuota) => {
    await tokenApi.resetQuota(r.userId);
    message.success('已重置');
    void loadAdminQuota(adminPage);
  };

  const adminColumns: ColumnsType<TokenQuota> = [
    { title: '用户', dataIndex: 'username', key: 'username' },
    { title: '用户 ID', dataIndex: 'userId', key: 'userId', width: 120 },
    { title: '周期', dataIndex: 'period', key: 'period', width: 120 },
    {
      title: '配额',
      dataIndex: 'quota',
      key: 'quota',
      width: 110,
      render: (v: number) => formatNumber(v),
    },
    {
      title: '已用',
      dataIndex: 'used',
      key: 'used',
      width: 110,
      render: (v: number) => formatNumber(v),
    },
    {
      title: '剩余',
      dataIndex: 'remaining',
      key: 'remaining',
      width: 110,
      render: (v: number) => formatNumber(v),
    },
    {
      title: '操作',
      key: 'action',
      width: 150,
      render: (_, r) => (
        <Space size={0}>
          <Button type="link" size="small" onClick={() => openAdminModal(r)}>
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

  const usedPercent = quota && quota.quota > 0 ? Math.round((quota.used / quota.quota) * 100) : 0;

  return {
    isAdmin,
    tab,
    setTab,
    summary,
    quota,
    daily,
    usedPercent,
    records,
    recordTotal,
    recordPage,
    recordLoading,
    loadRecords,
    myQuotaModal,
    setMyQuotaModal,
    myQuotaValue,
    setMyQuotaValue,
    openMyQuotaModal,
    saveMyQuota,
    adminRows,
    adminTotal,
    adminPage,
    adminLoading,
    adminModal,
    setAdminModal,
    adminSubmitting,
    adminForm,
    adminColumns,
    loadAdminQuota,
    openAdminModal,
    submitAdminQuota,
    resetQuota,
    reload: loadOverview,
  };
}

/** useTokenCenter 的返回类型，供区块与弹窗共享 */
export type TokenCenterModel = ReturnType<typeof useTokenCenter>;

/** 总览区块：指标卡 + 趋势图 + 我的配额 */
function OverviewSection({ model }: { model: TokenCenterModel }) {
  const { summary, quota, daily, usedPercent, openMyQuotaModal } = model;
  const quotaTone = !quota ? 'neutral' : quota.allowed ? 'success' : 'error';

  return (
    <>
      <div className={styles.kpiGrid}>
        <StatCard label="调用次数" value={formatNumber(pickSummary(summary, 'calls'))} />
        <StatCard label="Prompt Token" value={formatNumber(pickSummary(summary, 'promptTokens'))} />
        <StatCard
          label="Completion Token"
          value={formatNumber(pickSummary(summary, 'completionTokens'))}
        />
        <StatCard label="总 Token" value={formatNumber(summary?.totalTokens)} />
        <StatCard label="缓存命中" value={formatNumber(pickSummary(summary, 'cacheHits'))} />
      </div>

      <div className={styles.overviewRow}>
        <ChartCard title="Token 趋势" minHeight={300}>
          {daily.length ? (
            <ReactECharts option={buildTrendOption(daily)} notMerge style={{ height: 300 }} />
          ) : (
            <div className={styles.chartEmpty}>
              <EmptyState title="暂无用量数据" />
            </div>
          )}
        </ChartCard>

        <SectionCard
          title="我的配额"
          extra={
            <StatusTag tone={quotaTone}>{quota ? (quota.allowed ? '可用' : '停用') : '未加载'}</StatusTag>
          }
        >
          {quota ? (
            <>
              <div className={styles.quotaValue}>
                {formatNumber(quota.used)}
                <span className={styles.quotaTotal}> / {formatNumber(quota.quota)}</span>
              </div>
              <Progress
                percent={usedPercent}
                size="small"
                status={usedPercent > 90 ? 'exception' : 'active'}
              />
              <div className={styles.quotaMeta}>周期 {quota.period || '-'}</div>
              <Button className={styles.quotaAction} onClick={openMyQuotaModal}>
                调整配额
              </Button>
            </>
          ) : (
            <EmptyState title="暂无配额" />
          )}
        </SectionCard>
      </div>
    </>
  );
}

/** 用量流水区块 */
function RecordsSection({ model }: { model: TokenCenterModel }) {
  return (
    <SectionCard
      title="用量流水"
      description={`共 ${model.recordTotal} 条调用记录`}
      flush
      extra={
        <Button
          icon={<ReloadOutlined />}
          loading={model.recordLoading}
          onClick={() => model.loadRecords(1)}
        >
          刷新
        </Button>
      }
    >
      <DataTable<TokenUsageRecord>
        rowKey="id"
        loading={model.recordLoading}
        dataSource={model.records}
        columns={recordColumns}
        pagination={{
          current: model.recordPage,
          pageSize: TOKEN_PAGE_SIZE,
          total: model.recordTotal,
          showTotal: (t) => `共 ${t} 条`,
          onChange: (p) => model.loadRecords(p),
        }}
        emptyText={<EmptyState title="暂无调用流水" />}
      />
    </SectionCard>
  );
}

/** 配额管理区块（仅管理员） */
function AdminSection({ model }: { model: TokenCenterModel }) {
  return (
    <SectionCard
      title="用户配额分配"
      description="按用户调整 Token 配额，或重置为初始值"
      flush
      extra={
        <Button type="primary" icon={<PlusOutlined />} onClick={() => model.openAdminModal()}>
          分配配额
        </Button>
      }
    >
      <DataTable<TokenQuota>
        rowKey="userId"
        loading={model.adminLoading}
        dataSource={model.adminRows}
        columns={model.adminColumns}
        pagination={{
          current: model.adminPage,
          pageSize: TOKEN_PAGE_SIZE,
          total: model.adminTotal,
          showTotal: (t) => `共 ${t} 个用户`,
          onChange: (p) => model.loadAdminQuota(p),
        }}
        emptyText={<EmptyState title="暂无用户配额" />}
      />
    </SectionCard>
  );
}

/** 配额弹窗：调整我的配额 + 分配用户配额（桌面与移动端共用） */
export function TokenCenterModals({ model }: { model: TokenCenterModel }) {
  return (
    <>
      <Modal
        title="调整我的配额"
        open={model.myQuotaModal}
        onCancel={() => model.setMyQuotaModal(false)}
        onOk={model.saveMyQuota}
        destroyOnHidden
      >
        <InputNumber
          className={styles.fullWidth}
          min={0}
          value={model.myQuotaValue}
          onChange={(v) => model.setMyQuotaValue(v ?? 0)}
          addonAfter="Token"
        />
      </Modal>

      <Modal
        title="分配用户配额"
        open={model.adminModal}
        onCancel={() => model.setAdminModal(false)}
        onOk={model.submitAdminQuota}
        confirmLoading={model.adminSubmitting}
        destroyOnHidden
      >
        <Form form={model.adminForm} layout="vertical">
          <Form.Item name="userId" label="用户 ID" rules={[{ required: true, message: '请输入用户 ID' }]}>
            <Input placeholder="用户 ID" />
          </Form.Item>
          <Form.Item name="quota" label="配额" rules={[{ required: true, message: '请输入配额' }]}>
            <InputNumber className={styles.fullWidth} min={0} />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}

/** Token 中台（桌面端）：总览 / 用量流水 / 配额管理 */
export default function TokenCenterPage() {
  const model = useTokenCenter();

  const tabItems = [
    { key: 'overview', label: '总览', children: <OverviewSection model={model} /> },
    { key: 'records', label: '用量流水', children: <RecordsSection model={model} /> },
    ...(model.isAdmin
      ? [{ key: 'admin', label: '配额管理', children: <AdminSection model={model} /> }]
      : []),
  ];

  return (
    <PageContainer
      title="Token 中台"
      description="查看 Token 用量与个人配额，管理员可分配与重置用户配额"
      extra={
        <Button icon={<ReloadOutlined />} onClick={model.reload}>
          刷新
        </Button>
      }
    >
      <Tabs
        activeKey={model.tab}
        onChange={(key) => model.setTab(key as TokenTab)}
        items={tabItems}
      />
      <TokenCenterModals model={model} />
    </PageContainer>
  );
}
