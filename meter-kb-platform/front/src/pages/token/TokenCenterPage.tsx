import { useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import {
  Alert,
  Button,
  Form,
  InputNumber,
  Modal,
  Progress,
  Select,
  Space,
  Tag,
  message,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { ReloadOutlined } from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import type { EChartsOption } from 'echarts';
import { tokenApi, userApi } from '../../api';
import type {
  MyQuota,
  TokenDailyPoint,
  TokenOverview,
  TokenQuota,
  TokenStatus,
  TokenUsageRecord,
  UserItem,
} from '../../api/types';
import {
  ChartCard,
  DataTable,
  EmptyState,
  PageContainer,
  SectionCard,
  StatCard,
  StatusTag,
} from '../../components/ui';
import { formatDateTime, formatNumber } from '../../lib/format';
import { useAsync } from '../../lib/useAsync';
import { brand } from '../../theme/tokens';
import styles from './token.module.css';

/** 配额未配置时的兜底默认值（与后端 quotaDefault 语义一致） */
const DEFAULT_QUOTA = 2_000_000;

/** 分配配额表单值 */
export interface AssignFormValues {
  quota: number;
  period: string;
  status: number;
}

/** 页面数据集合：状态 + 我的配额 + 管理员总览 + 调用流水 + 按天趋势 */
export interface TokenBundle {
  status: TokenStatus;
  myQuota: MyQuota;
  /** 仅管理员有值 */
  overview: TokenOverview | null;
  records: TokenUsageRecord[];
  /** 仅管理员有值 */
  daily: TokenDailyPoint[];
}

/** 拉取 Token 中台数据：管理员额外取全局总览与按天趋势（移动页复用同一份逻辑） */
export async function loadTokenBundle(): Promise<TokenBundle> {
  const [status, myQuota] = await Promise.all([tokenApi.status(), tokenApi.myQuota()]);
  const recordPage = await tokenApi.records({ limit: 100 });
  if (status.role !== 'ADMIN') {
    return { status, myQuota, overview: null, records: recordPage.records, daily: [] };
  }
  const [overview, daily] = await Promise.all([tokenApi.overview(30), tokenApi.daily(30)]);
  return { status, myQuota, overview, records: recordPage.records, daily: daily.series };
}

/** Token 计量与配额中台（桌面端）：全员看自己的用量与配额，管理员额外看全局看板并分配配额 */
export default function TokenCenterPage() {
  const { data, loading, error, reload } = useAsync<TokenBundle>(loadTokenBundle);

  const [assignTarget, setAssignTarget] = useState<UserItem | null>(null);
  const [userOptions, setUserOptions] = useState<UserItem[]>([]);
  const [assignForm] = Form.useForm<AssignFormValues>();

  const status = data?.status ?? null;
  const myQuota = data?.myQuota ?? null;
  const overview = data?.overview ?? null;
  const records = data?.records ?? [];
  const daily = data?.daily ?? [];

  const isAdmin = status?.role === 'ADMIN';
  const summary = overview?.summary;
  const hitRate =
    summary && summary.calls > 0 ? Math.round((summary.cacheHits / summary.calls) * 100) : 0;

  // 管理员：加载在册用户，供「按用户分配」下拉选择
  useEffect(() => {
    if (!isAdmin) return;
    let cancelled = false;
    userApi
      .list({ page: 1, size: 100 })
      .then((page) => {
        if (!cancelled) setUserOptions(page.records);
      })
      .catch(() => {
        if (!cancelled) setUserOptions([]);
      });
    return () => {
      cancelled = true;
    };
  }, [isAdmin]);

  const openAssign = (user: UserItem) => {
    const current = overview?.quotas.find((q) => q.user_id === String(user.id));
    setAssignTarget(user);
    assignForm.setFieldsValue({
      quota: current?.quota ?? status?.quotaDefault ?? DEFAULT_QUOTA,
      period: current?.period ?? status?.quotaPeriod ?? 'month',
      status: current?.status ?? 1,
    });
  };

  const saveAssign = async () => {
    if (!assignTarget) return;
    const values = await assignForm.validateFields().catch(() => null);
    if (!values) return;
    await tokenApi.assignQuota({
      userId: String(assignTarget.id),
      quota: values.quota,
      username: assignTarget.username,
      period: values.period,
      status: values.status,
    });
    message.success(`已更新「${assignTarget.username}」的 Token 配额`);
    setAssignTarget(null);
    reload();
  };

  const resetUsed = async (q: TokenQuota) => {
    await tokenApi.resetQuota(q.user_id);
    message.success(`已清零「${q.username || q.user_id}」本周期用量`);
    reload();
  };

  /** 按天用量趋势（近 30 天，仅管理员） */
  const trendOption = useMemo<EChartsOption>(
    () => ({
      color: [brand.primary, brand.primaryHover],
      tooltip: { trigger: 'axis' },
      legend: { data: ['Token 用量', '调用次数'], top: 0 },
      grid: { left: 56, right: 20, top: 32, bottom: 40 },
      xAxis: { type: 'category', data: daily.map((p) => p.day) },
      yAxis: [
        { type: 'value', name: 'Token' },
        { type: 'value', name: '次数' },
      ],
      series: [
        {
          name: 'Token 用量',
          type: 'line',
          smooth: true,
          showSymbol: false,
          areaStyle: {},
          data: daily.map((p) => p.tokens),
        },
        {
          name: '调用次数',
          type: 'line',
          yAxisIndex: 1,
          smooth: true,
          showSymbol: false,
          data: daily.map((p) => p.calls),
        },
      ],
    }),
    [daily],
  );

  /** 配额行的操作：调整（仅支持在册用户）+ 清零用量 */
  const renderQuotaActions = (r: TokenQuota): ReactNode => (
    <div className={styles.cardActions}>
      <Button
        type="link"
        onClick={async () => {
          const list = await userApi.list({ page: 1, size: 100, keyword: r.username || undefined });
          const hit = list.records.find((u) => String(u.id) === r.user_id);
          if (hit) openAssign(hit);
          else message.warning('该用户不在用户列表中，无法调整（仅支持在册用户）');
        }}
      >
        调整
      </Button>
      <Button type="link" danger onClick={() => resetUsed(r)}>
        清零用量
      </Button>
    </div>
  );

  /** 配额行的移动端卡片 */
  const renderQuotaCard = (r: TokenQuota): ReactNode => (
    <>
      <div className={styles.cardHead}>
        <div>
          <div className={styles.cardTitle}>{r.username || r.user_id}</div>
          <div className={styles.cardMeta}>
            #{r.user_id} · {r.period} / {r.period_key}
          </div>
        </div>
        {r.status === 1 ? (
          <StatusTag tone="success">限制中</StatusTag>
        ) : (
          <StatusTag tone="neutral">已停用</StatusTag>
        )}
      </div>
      <Progress
        className={styles.cardProgress}
        percent={r.quota ? Math.min(Math.round((r.effectiveUsed / r.quota) * 100), 100) : 0}
        size="small"
        status={r.quota && r.effectiveUsed >= r.quota ? 'exception' : 'normal'}
      />
      <div className={styles.cardMeta}>
        已用 {formatNumber(r.effectiveUsed)} / 上限 {r.quota === 0 ? '不限' : formatNumber(r.quota)}
      </div>
    </>
  );

  const quotaColumns: ColumnsType<TokenQuota> = [
    { title: '用户ID', dataIndex: 'user_id', width: 90 },
    { title: '用户名', dataIndex: 'username', width: 130 },
    {
      title: '配额上限',
      dataIndex: 'quota',
      width: 130,
      render: (v: number) => (v === 0 ? <Tag>不限</Tag> : formatNumber(v)),
    },
    {
      title: '已用 / 剩余',
      key: 'used',
      width: 220,
      render: (_, r) => (
        <div className={styles.usageRow}>
          <span className={styles.usageCount}>{formatNumber(r.effectiveUsed)}</span>
          <Progress
            className={styles.usageBar}
            percent={r.quota ? Math.min(Math.round((r.effectiveUsed / r.quota) * 100), 100) : 0}
            size="small"
            status={r.quota && r.effectiveUsed >= r.quota ? 'exception' : 'normal'}
          />
        </div>
      ),
    },
    { title: '周期', dataIndex: 'period', width: 90 },
    { title: '周期键', dataIndex: 'period_key', width: 100 },
    {
      title: '状态',
      dataIndex: 'status',
      width: 100,
      render: (s: number) =>
        s === 1 ? <StatusTag tone="success">限制中</StatusTag> : <StatusTag tone="neutral">已停用</StatusTag>,
    },
    { title: '操作', key: 'actions', width: 160, render: (_, r) => renderQuotaActions(r) },
  ];

  /** 调用流水的移动端卡片 */
  const renderRecordCard = (r: TokenUsageRecord): ReactNode => (
    <>
      <div className={styles.cardHead}>
        <div className={styles.cardTitle}>{r.username || r.user_id}</div>
        {r.cache_hit === 1 ? (
          <StatusTag tone="info">缓存命中</StatusTag>
        ) : (
          <StatusTag tone="neutral">未命中</StatusTag>
        )}
      </div>
      <div className={styles.cardMeta}>
        {formatDateTime(r.ts * 1000)} · {r.scene || '-'} · {r.mode || '-'} · {r.model || '-'}
      </div>
      <div className={styles.recordGrid}>
        <div>
          <div className={styles.fieldLabel}>输入</div>
          <div className={styles.fieldValue}>{formatNumber(r.prompt_tokens)}</div>
        </div>
        <div>
          <div className={styles.fieldLabel}>输出</div>
          <div className={styles.fieldValue}>{formatNumber(r.completion_tokens)}</div>
        </div>
        <div>
          <div className={styles.fieldLabel}>合计</div>
          <div className={styles.fieldValue}>{formatNumber(r.total_tokens)}</div>
        </div>
        <div>
          <div className={styles.fieldLabel}>耗时(ms)</div>
          <div className={styles.fieldValue}>{formatNumber(r.latency_ms)}</div>
        </div>
      </div>
    </>
  );

  const recordColumns: ColumnsType<TokenUsageRecord> = [
    {
      title: '时间',
      dataIndex: 'ts',
      width: 160,
      render: (v: number) => formatDateTime(v * 1000),
    },
    {
      title: '用户',
      dataIndex: 'username',
      width: 110,
      render: (v: string, r) => v || r.user_id,
    },
    { title: '场景', dataIndex: 'scene', width: 100 },
    { title: '模式', dataIndex: 'mode', width: 90 },
    { title: '模型', dataIndex: 'model', width: 140 },
    {
      title: '缓存',
      dataIndex: 'cache_hit',
      width: 90,
      render: (v: number) =>
        v === 1 ? <StatusTag tone="info">命中</StatusTag> : <StatusTag tone="neutral">未命中</StatusTag>,
    },
    { title: '输入', dataIndex: 'prompt_tokens', width: 100, render: (v: number) => formatNumber(v) },
    {
      title: '输出',
      dataIndex: 'completion_tokens',
      width: 100,
      render: (v: number) => formatNumber(v),
    },
    { title: '合计', dataIndex: 'total_tokens', width: 100, render: (v: number) => formatNumber(v) },
    { title: '耗时(ms)', dataIndex: 'latency_ms', width: 100, render: (v: number) => formatNumber(v) },
  ];

  return (
    <PageContainer
      title="Token 计量与配额中台"
      description="全员查看自己的用量与配额；管理员额外查看全局用量、按天趋势并分配配额。"
      extra={
        <Space size={8} wrap>
          <StatusTag tone={status?.enabled ? 'success' : 'neutral'}>
            计量{status?.enabled ? '已开启' : '已关闭'}
          </StatusTag>
          <StatusTag tone={status?.quotaEnabled ? 'warning' : 'neutral'}>
            配额拦截{status?.quotaEnabled ? '已开启' : '未开启'}
          </StatusTag>
          <Button icon={<ReloadOutlined />} onClick={() => void reload()}>
            刷新
          </Button>
        </Space>
      }
    >
      <div className={styles.page}>
        {error && (
          <Alert
            type="error"
            showIcon
            message="计量服务暂时不可用"
            description={
              <>
                <div>
                  用量数据由 AI 内核（ai-service）提供，它当前可能正在重启或尚未就绪。
                  该服务冷启动需要加载向量索引，通常 1–2 分钟内恢复。
                </div>
                <div style={{ marginTop: 4, opacity: 0.75 }}>
                  {error.message.slice(0, 160)}
                </div>
                <Button
                  size="small"
                  style={{ marginTop: 8 }}
                  icon={<ReloadOutlined />}
                  onClick={() => void reload()}
                >
                  重试
                </Button>
              </>
            }
          />
        )}
        {!status?.enabled && (
          <Alert type="warning" showIcon message="Token 计量未启用，当前不采集用量" />
        )}

        <div className={styles.statGrid}>
          <StatCard
            label="累计调用"
            value={formatNumber(summary?.calls ?? 0)}
            loading={loading && !data}
            footer={`近 30 天 · 缓存命中 ${formatNumber(summary?.cacheHits ?? 0)} 次（${hitRate}%）`}
          />
          <StatCard
            label="累计 Token"
            value={formatNumber(summary?.totalTokens ?? 0)}
            loading={loading && !data}
            footer={`输入 ${formatNumber(summary?.promptTokens ?? 0)} / 输出 ${formatNumber(
              summary?.completionTokens ?? 0,
            )}`}
          />
          <StatCard
            label="我的配额"
            loading={loading && !data}
            value={
              <>
                {formatNumber(myQuota?.used ?? 0)}
                <span className={styles.statInline}>
                  / {myQuota?.quota === 0 ? '不限' : formatNumber(myQuota?.quota ?? 0)}
                </span>
              </>
            }
            footer={
              <Progress
                className={styles.statProgress}
                percent={
                  myQuota?.quota ? Math.min(Math.round((myQuota.used / myQuota.quota) * 100), 100) : 0
                }
                size="small"
                status={myQuota?.allowed === false ? 'exception' : 'normal'}
              />
            }
          />
          <StatCard
            label="降本策略（裁剪 / 缓存）"
            loading={loading && !data}
            value={`${status?.trimContext ? '开' : '关'} / ${status?.cacheEnabled ? '开' : '关'}`}
            footer={`上下文预算 ${formatNumber(status?.contextTokenBudget ?? 0)} · 缓存相似度 ${
              status?.cacheSimilarity ?? 0
            }`}
          />
        </div>

        {isAdmin && summary && (
          <SectionCard title="全局用量" description="近 30 天 · 按场景与按用户 Top">
            <div className={styles.usageGrid}>
              <div className={styles.usageBlock}>
                <div className={styles.usageTitle}>按场景</div>
                {summary.byScene.length === 0 ? (
                  <div className={styles.usageEmpty}>暂无数据</div>
                ) : (
                  <div className={styles.usageList}>
                    {summary.byScene.map((s) => (
                      <div className={styles.usageItem} key={s.scene}>
                        <span className={styles.usageLabel}>{s.scene || '未标注'}</span>
                        <span className={styles.usageValue}>
                          {formatNumber(s.tokens)} token / {formatNumber(s.calls)} 次
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
              <div className={styles.usageBlock}>
                <div className={styles.usageTitle}>按用户 Top</div>
                {summary.byUser.length === 0 ? (
                  <div className={styles.usageEmpty}>暂无数据</div>
                ) : (
                  <div className={styles.usageList}>
                    {summary.byUser.slice(0, 8).map((u) => (
                      <div className={styles.usageItem} key={u.user_id}>
                        <span className={styles.usageLabel}>{u.username || u.user_id}</span>
                        <span className={styles.usageValue}>
                          {formatNumber(u.tokens)} token / {formatNumber(u.calls)} 次
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </SectionCard>
        )}

        {isAdmin && (
          <ChartCard
            title="用量趋势"
            toolbar={<span className={styles.metaText}>近 30 天 · 每日 Token 与调用次数</span>}
          >
            {daily.length > 0 ? (
              <ReactECharts className={styles.chart} option={trendOption} notMerge />
            ) : (
              <EmptyState title="暂无用量趋势" description="产生调用后，按天汇总会显示在这里" />
            )}
          </ChartCard>
        )}

        {isAdmin && (
          <SectionCard
            title="配额分配"
            description="调整单个用户的周期配额，或清零本周期已用量"
            extra={
              <div className={styles.toolbar}>
                <Select
                  className={styles.toolbarSelect}
                  showSearch
                  placeholder="选择用户"
                  optionFilterProp="label"
                  onChange={(v: number) => {
                    const hit = userOptions.find((u) => u.id === v);
                    if (hit) openAssign(hit);
                  }}
                  options={userOptions.map((u) => ({
                    value: u.id,
                    label: `${u.username}（#${u.id}）`,
                  }))}
                />
                <Button
                  type="primary"
                  onClick={async () => {
                    const list = await userApi.list({ page: 1, size: 100 });
                    if (list.records.length === 0) {
                      message.warning('用户列表为空');
                      return;
                    }
                    openAssign(list.records[0]);
                  }}
                >
                  按用户分配
                </Button>
              </div>
            }
          >
            <DataTable<TokenQuota>
              rowKey="user_id"
              columns={quotaColumns}
              dataSource={overview?.quotas ?? []}
              loading={loading && !data}
              pagination={{ pageSize: 10, showTotal: (t) => `共 ${t} 个用户` }}
              emptyText={
                <EmptyState title="暂无配额记录" description="用户首次提问后自动生成" />
              }
              mobileTitle={(r) => r.username || r.user_id}
              renderMobileCard={renderQuotaCard}
              mobileActions={renderQuotaActions}
            />
          </SectionCard>
        )}

        <SectionCard title="调用流水" description="最近 100 条模型调用明细">
          <DataTable<TokenUsageRecord>
            rowKey="id"
            columns={recordColumns}
            dataSource={records}
            loading={loading && !data}
            pagination={{ pageSize: 10, showTotal: (t) => `共 ${t} 条` }}
            emptyText={<EmptyState title="暂无调用记录" description="产生调用后在这里留痕" />}
            mobileTitle={(r) => r.username || r.user_id}
            renderMobileCard={renderRecordCard}
          />
        </SectionCard>
      </div>

      <Modal
        title={`分配 Token 配额：${assignTarget?.username ?? ''}`}
        open={!!assignTarget}
        onOk={() => void saveAssign()}
        onCancel={() => setAssignTarget(null)}
        okText="保存"
        destroyOnHidden
      >
        <Form form={assignForm} layout="vertical" preserve={false}>
          <Form.Item name="quota" label="周期配额上限（0 表示不限）" rules={[{ required: true }]}>
            <InputNumber min={0} step={100000} className={styles.formControl} />
          </Form.Item>
          <Form.Item name="period" label="配额周期" rules={[{ required: true }]}>
            <Select
              options={[
                { value: 'day', label: '按天' },
                { value: 'month', label: '按月' },
                { value: 'total', label: '累计不清零' },
              ]}
            />
          </Form.Item>
          <Form.Item name="status" label="是否启用配额限制">
            <Select
              options={[
                { value: 1, label: '启用（超额拒绝）' },
                { value: 0, label: '停用（仅计量不拦截）' },
              ]}
            />
          </Form.Item>
        </Form>
      </Modal>
    </PageContainer>
  );
}
