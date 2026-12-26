import { Button, Pagination, Popconfirm, Progress, Segmented } from 'antd';
import { PlusOutlined, ReloadOutlined } from '@ant-design/icons';
import ReactECharts from 'echarts-for-react';
import { pickSummary } from '../../api/types';
import type { TokenQuota, TokenUsageRecord } from '../../api/types';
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
import {
  TOKEN_PAGE_SIZE,
  TokenCenterModals,
  buildTrendOption,
  recordColumns,
  useTokenCenter,
} from './TokenCenterPage';
import type { TokenCenterModel, TokenTab } from './TokenCenterPage';
import styles from './TokenCenterMobile.module.css';

const TAB_OPTIONS: { label: string; value: TokenTab }[] = [
  { label: '总览', value: 'overview' },
  { label: '用量流水', value: 'records' },
  { label: '配额管理', value: 'admin' },
];

/** 移动端分页器：DataTable 在移动端降级为卡片列表，服务端分页由这里补上 */
function MobilePager({
  current,
  total,
  showTotalText,
  onChange,
}: {
  current: number;
  total: number;
  showTotalText: (total: number) => string;
  onChange: (page: number) => void;
}) {
  if (total <= TOKEN_PAGE_SIZE) return null;

  return (
    <div className={styles.pager}>
      <Pagination
        current={current}
        pageSize={TOKEN_PAGE_SIZE}
        total={total}
        showTotal={(t) => showTotalText(t)}
        onChange={(p) => onChange(p)}
      />
    </div>
  );
}

/** 总览（移动端）：指标卡纵向堆叠、图表单列 */
function OverviewMobile({ model }: { model: TokenCenterModel }) {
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

      <div className={styles.section}>
        <ChartCard title="Token 趋势" minHeight={240}>
          {daily.length ? (
            <ReactECharts option={buildTrendOption(daily)} notMerge style={{ height: 240 }} />
          ) : (
            <div className={styles.chartEmpty}>
              <EmptyState title="暂无用量数据" />
            </div>
          )}
        </ChartCard>
      </div>

      <SectionCard
        title="我的配额"
        className={styles.section}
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
            <Progress percent={usedPercent} size="small" status={usedPercent > 90 ? 'exception' : 'active'} />
            <div className={styles.quotaMeta}>周期 {quota.period || '-'}</div>
            <Button className={styles.quotaAction} onClick={openMyQuotaModal}>
              调整配额
            </Button>
          </>
        ) : (
          <EmptyState title="暂无配额" />
        )}
      </SectionCard>
    </>
  );
}

/** 用量流水卡片（移动端） */
function renderRecordCard(r: TokenUsageRecord) {
  return (
    <div>
      <div className={styles.rowTitle}>{r.scene || r.model || '未标注场景'}</div>
      <div className={styles.rowMeta}>
        <span>{formatDateTime(r.ts)}</span>
        <span>{r.mode || '-'}</span>
        <span>{formatDuration(r.latencyMs)}</span>
      </div>
      <div className={styles.tokenRow}>
        <span>Prompt {formatNumber(r.promptTokens)}</span>
        <span>Completion {formatNumber(r.completionTokens)}</span>
        <span className={styles.tokenTotal}>合计 {formatNumber(r.totalTokens)}</span>
      </div>
    </div>
  );
}

/** 用量流水（移动端）：表格改卡片 + 独立分页器 */
function RecordsMobile({ model }: { model: TokenCenterModel }) {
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
        size="small"
        loading={model.recordLoading}
        dataSource={model.records}
        columns={recordColumns}
        pagination={false}
        renderMobileCard={renderRecordCard}
        emptyText={<EmptyState title="暂无调用流水" />}
      />
      <MobilePager
        current={model.recordPage}
        total={model.recordTotal}
        showTotalText={(t) => `共 ${t} 条`}
        onChange={(p) => model.loadRecords(p)}
      />
    </SectionCard>
  );
}

/** 用户配额卡片（移动端） */
function renderAdminCard(r: TokenQuota) {
  return (
    <div>
      <div className={styles.rowTitle}>
        {r.username}
        <span className={styles.rowSub}>{r.userId}</span>
      </div>
      <div className={styles.adminMeta}>
        配额 {formatNumber(r.quota)} · 已用 {formatNumber(r.used)} · 周期 {r.period || '-'}
      </div>
      <div className={styles.rowMeta}>
        <StatusTag tone={r.remaining > 0 ? 'success' : 'warning'}>
          {r.remaining > 0 ? `剩余 ${formatNumber(r.remaining)}` : '配额已用尽'}
        </StatusTag>
      </div>
    </div>
  );
}

/** 配额管理（移动端，仅管理员）：卡片底部操作 调整 / 重置 */
function AdminMobile({ model }: { model: TokenCenterModel }) {
  return (
    <SectionCard
      title="用户配额分配"
      description={`共 ${model.adminTotal} 个用户`}
      flush
      extra={
        <Button type="primary" icon={<PlusOutlined />} onClick={() => model.openAdminModal()}>
          分配配额
        </Button>
      }
    >
      <DataTable<TokenQuota>
        rowKey="userId"
        size="small"
        loading={model.adminLoading}
        dataSource={model.adminRows}
        columns={model.adminColumns}
        pagination={false}
        renderMobileCard={renderAdminCard}
        mobileActions={(r) => (
          <>
            <Button size="small" onClick={() => model.openAdminModal(r)}>
              调整
            </Button>
            <Popconfirm title="重置该用户配额？" onConfirm={() => model.resetQuota(r)}>
              <Button size="small" danger>
                重置
              </Button>
            </Popconfirm>
          </>
        )}
        emptyText={<EmptyState title="暂无用户配额" />}
      />
      <MobilePager
        current={model.adminPage}
        total={model.adminTotal}
        showTotalText={(t) => `共 ${t} 个用户`}
        onChange={(p) => model.loadAdminQuota(p)}
      />
    </SectionCard>
  );
}

/** Token 中台（移动端）：分段控件切分栏，列表降级为卡片，触控目标 ≥44px */
export default function TokenCenterMobile() {
  const model = useTokenCenter();
  const options = model.isAdmin
    ? TAB_OPTIONS
    : TAB_OPTIONS.filter((option) => option.value !== 'admin');

  return (
    <PageContainer
      title="Token 中台"
      description="查看 Token 用量与个人配额，管理员可分配与重置用户配额"
      className={styles.page}
      extra={
        <Button icon={<ReloadOutlined />} onClick={model.reload}>
          刷新
        </Button>
      }
    >
      <Segmented
        className={styles.segmented}
        block
        value={model.tab}
        options={options}
        onChange={(value) => model.setTab(value as TokenTab)}
      />

      {model.tab === 'overview' ? <OverviewMobile model={model} /> : null}
      {model.tab === 'records' ? <RecordsMobile model={model} /> : null}
      {model.isAdmin && model.tab === 'admin' ? <AdminMobile model={model} /> : null}

      <TokenCenterModals model={model} />
    </PageContainer>
  );
}
