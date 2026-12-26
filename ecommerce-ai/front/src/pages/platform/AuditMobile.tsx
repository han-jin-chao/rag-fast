import { useEffect, useState } from 'react';
import { Input, Pagination, Segmented, Spin } from 'antd';
import { auditApi } from '../../api';
import type { AuditLog } from '../../api/types';
import { useAsync } from '../../lib/useAsync';
import { EmptyState, PageContainer, StatusTag } from '../../components/ui';
import type { StatusTone } from '../../components/ui';
import styles from './Audit.module.css';

type AuditTab = 'all' | 'mine';

const PAGE_SIZE = 10;

const TAB_OPTIONS = [
  { label: '全部审计', value: 'all' },
  { label: '我的审计', value: 'mine' },
];

function resultTone(result?: string): StatusTone {
  if (!result) return 'neutral';
  return result === 'SUCCESS' || result === '成功' ? 'success' : 'error';
}

/** 单条审计记录卡片：字段纵向堆叠，禁止横向滚动 */
function AuditCard({ record }: { record: AuditLog }) {
  return (
    <div className={styles.card}>
      <div className={styles.cardHead}>
        <span className={styles.cardTitle}>{record.action || '未知动作'}</span>
        <StatusTag tone={resultTone(record.result)}>{record.result || '未知'}</StatusTag>
      </div>
      <div className={styles.cardFields}>
        <div>
          <div className={styles.fieldLabel}>操作人</div>
          <div className={styles.fieldValue}>{record.operator || '-'}</div>
        </div>
        <div>
          <div className={styles.fieldLabel}>对象类型</div>
          <div className={styles.fieldValue}>{record.targetType || '-'}</div>
        </div>
        <div>
          <div className={styles.fieldLabel}>对象</div>
          <div className={styles.fieldValue}>{record.target || '-'}</div>
        </div>
        <div>
          <div className={styles.fieldLabel}>时间</div>
          <div className={styles.fieldValue}>{record.createTime || '-'}</div>
        </div>
      </div>
      {record.detail ? <div className={styles.cardDetail}>{record.detail}</div> : null}
      <div className={styles.cardFoot}>ID：{record.id ?? '-'}</div>
    </div>
  );
}

/** 审核管理移动端（仅 ADMIN）：卡片列表 + 分段切换，无横向滚动 */
export default function AuditMobile() {
  const [tab, setTab] = useState<AuditTab>('all');
  const [page, setPage] = useState(1);
  const [keyword, setKeyword] = useState('');
  const [appliedKeyword, setAppliedKeyword] = useState('');

  const { data, loading, run } = useAsync(
    () =>
      tab === 'mine'
        ? auditApi.mine({ page, size: PAGE_SIZE })
        : auditApi.list({ page, size: PAGE_SIZE, keyword: appliedKeyword || undefined }),
    [tab, page, appliedKeyword],
  );

  useEffect(() => {
    setPage(1);
  }, [tab]);

  const handleSearch = () => {
    if (appliedKeyword === keyword) {
      setPage(1);
      void run();
      return;
    }
    setAppliedKeyword(keyword);
    setPage(1);
  };

  const records = data?.records ?? [];
  const total = data?.total ?? 0;

  return (
    <PageContainer
      title="审核管理"
      description={`平台操作日志，共 ${total} 条记录。`}
    >
      <div className={styles.page}>
        <Segmented
          block
          value={tab}
          options={TAB_OPTIONS}
          onChange={(value) => setTab(value as AuditTab)}
        />

        {tab === 'all' ? (
          <Input.Search
            allowClear
            className={styles.search}
            placeholder="搜索操作人 / 对象"
            value={keyword}
            onChange={(e) => setKeyword(e.target.value)}
            onSearch={handleSearch}
          />
        ) : null}

        {loading ? (
          <div className={styles.loadingWrap}>
            <Spin />
          </div>
        ) : records.length === 0 ? (
          <EmptyState
            title="暂无审计记录"
            description={tab === 'mine' ? '你的操作会在此留下记录。' : '平台操作会在此留下审计记录。'}
          />
        ) : (
          <div className={styles.cardList}>
            {records.map((record, index) => (
              <AuditCard key={String(record.id ?? index)} record={record} />
            ))}
          </div>
        )}

        {total > PAGE_SIZE ? (
          <div className={styles.pager}>
            <Pagination
              current={page}
              pageSize={PAGE_SIZE}
              total={total}
              showTotal={(count: number) => `共 ${count} 条`}
              onChange={(next: number) => setPage(next)}
            />
          </div>
        ) : null}
      </div>
    </PageContainer>
  );
}
