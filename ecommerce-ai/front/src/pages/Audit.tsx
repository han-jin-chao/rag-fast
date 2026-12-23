import { useEffect, useState } from 'react';
import { Card, Empty, Input, Space, Table, Tabs, Tag } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { auditApi } from '../api';
import type { AuditLog } from '../api/types';

const columns: ColumnsType<AuditLog> = [
  { title: 'ID', dataIndex: 'id', key: 'id', width: 80 },
  {
    title: '动作',
    dataIndex: 'action',
    key: 'action',
    width: 160,
    render: (v: string) => <Tag color="blue">{v || '-'}</Tag>,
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
    render: (v: string) => (
      <Tag color={v === 'SUCCESS' || v === '成功' ? 'green' : v ? 'red' : 'default'}>
        {v || '-'}
      </Tag>
    ),
  },
  { title: '时间', dataIndex: 'createTime', key: 'createTime', width: 170 },
];

/** 审核管理（ADMIN）：全部审计 / 我的审计 */
export default function Audit() {
  const [tab, setTab] = useState('all');
  const [rows, setRows] = useState<AuditLog[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [keyword, setKeyword] = useState('');
  const [loading, setLoading] = useState(false);

  const load = async (p = 1) => {
    setLoading(true);
    try {
      const data =
        tab === 'mine'
          ? await auditApi.mine({ page: p, size: 10 })
          : await auditApi.list({ page: p, size: 10, keyword: keyword || undefined });
      setRows(data.records);
      setTotal(data.total);
      setPage(p);
    } catch {
      // 拦截器已提示
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setPage(1);
    load(1);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab]);

  const tabItems = [
    {
      key: 'all',
      label: '全部审计',
      children: (
        <Card className="enterprise-card">
          <Space style={{ marginBottom: 12 }}>
            <Input.Search
              allowClear
              placeholder="搜索操作人 / 对象"
              value={keyword}
              onChange={(e) => setKeyword(e.target.value)}
              onSearch={() => load(1)}
              style={{ width: 280 }}
            />
          </Space>
          <Table<AuditLog>
            rowKey={(r) => String(r.id ?? Math.random())}
            loading={loading}
            dataSource={rows}
            columns={columns}
            pagination={{
              current: page,
              pageSize: 10,
              total,
              showTotal: (t) => `共 ${t} 条`,
              onChange: (p) => load(p),
            }}
            locale={{ emptyText: <Empty description="暂无审计记录" /> }}
          />
        </Card>
      ),
    },
    {
      key: 'mine',
      label: '我的审计',
      children: (
        <Card className="enterprise-card">
          <Table<AuditLog>
            rowKey={(r) => String(r.id ?? Math.random())}
            loading={loading}
            dataSource={rows}
            columns={columns}
            pagination={{
              current: page,
              pageSize: 10,
              total,
              showTotal: (t) => `共 ${t} 条`,
              onChange: (p) => load(p),
            }}
            locale={{ emptyText: <Empty description="暂无审计记录" /> }}
          />
        </Card>
      ),
    },
  ];

  return (
    <div>
      <div style={{ marginBottom: 12 }}>
        <span className="page-hero-title">审核管理</span>
      </div>
      <Tabs activeKey={tab} onChange={setTab} items={tabItems} />
    </div>
  );
}
