import { useEffect, useState } from 'react';
import { Input, Tabs } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { auditApi } from '../../api';
import type { AuditLog } from '../../api/types';
import { useAsync } from '../../lib/useAsync';
import { DataTable, EmptyState, PageContainer, SectionCard, StatusTag } from '../../components/ui';
import type { StatusTone } from '../../components/ui';
import styles from './Audit.module.css';

type AuditTab = 'all' | 'mine';

const PAGE_SIZE = 10;

/** 结果语义色：成功绿、其余非空红、空为中性 */
function resultTone(result?: string): StatusTone {
  if (!result) return 'neutral';
  return result === 'SUCCESS' || result === '成功' ? 'success' : 'error';
}

/** 审核管理（桌面端，仅 ADMIN）：全部审计 / 我的审计，分页 + 关键字检索 */
export default function AuditPage() {
  const [tab, setTab] = useState<AuditTab>('all');
  const [page, setPage] = useState(1);
  /** 搜索框草稿 */
  const [keyword, setKeyword] = useState('');
  /** 已提交的关键字（避免逐字触发请求） */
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

  const columns: ColumnsType<AuditLog> = [
    { title: 'ID', dataIndex: 'id', key: 'id', width: 80 },
    {
      title: '动作',
      dataIndex: 'action',
      key: 'action',
      width: 160,
      render: (value?: string) => <StatusTag tone="info">{value || '-'}</StatusTag>,
    },
    { title: '操作人', dataIndex: 'operator', key: 'operator', width: 130 },
    { title: '对象', dataIndex: 'target', key: 'target', ellipsis: true },
    { title: '对象类型', dataIndex: 'targetType', key: 'targetType', width: 120 },
    { title: '详情', dataIndex: 'detail', key: 'detail', ellipsis: true },
    {
      title: '结果',
      dataIndex: 'result',
      key: 'result',
      width: 100,
      render: (value?: string) => (
        <StatusTag tone={resultTone(value)}>{value || '-'}</StatusTag>
      ),
    },
    { title: '时间', dataIndex: 'createTime', key: 'createTime', width: 170 },
  ];

  const tableNode = (
    <DataTable<AuditLog>
      rowKey="id"
      columns={columns}
      dataSource={records}
      loading={loading}
      pagination={{
        current: page,
        pageSize: PAGE_SIZE,
        total,
        showTotal: (count: number) => `共 ${count} 条`,
        onChange: (next: number) => setPage(next),
      }}
      emptyText={<EmptyState title="暂无审计记录" description="平台操作会在此留下审计记录。" />}
    />
  );

  const tabItems = [
    {
      key: 'all',
      label: '全部审计',
      children: (
        <SectionCard title="全部审计" description={`共 ${total} 条记录`} flush>
          <div className={styles.toolbar}>
            <Input.Search
              allowClear
              className={styles.search}
              placeholder="搜索操作人 / 对象"
              value={keyword}
              onChange={(e) => setKeyword(e.target.value)}
              onSearch={handleSearch}
            />
          </div>
          {tableNode}
        </SectionCard>
      ),
    },
    {
      key: 'mine',
      label: '我的审计',
      children: (
        <SectionCard title="我的审计" description={`共 ${total} 条记录`} flush>
          {tableNode}
        </SectionCard>
      ),
    },
  ];

  return (
    <PageContainer
      title="审核管理"
      description="查看平台操作日志：全部审计（仅管理员）与我的操作记录。"
    >
      <div className={styles.page}>
        <Tabs activeKey={tab} onChange={(key) => setTab(key as AuditTab)} items={tabItems} />
      </div>
    </PageContainer>
  );
}
