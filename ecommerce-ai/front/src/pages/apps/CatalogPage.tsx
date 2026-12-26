import { useEffect, useState } from 'react';
import { Button, Input, Space, Table, Tabs, message } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { SearchOutlined } from '@ant-design/icons';
import { DataTable, EmptyState, PageContainer, SectionCard, StatusTag } from '../../components/ui';
import { catalogApi } from '../../api';
import type { MaterialItem, ProductQueryResult, SalesLog } from '../../api/types';
import { normalizeMaterials, normalizeSales, toText } from './catalogUtils';
import ProductResultView from './components/ProductResultView';
import styles from './CatalogPage.module.css';

const materialColumns: ColumnsType<MaterialItem> = [
  { title: '型号', dataIndex: 'model', key: 'model', width: 140, render: (v: unknown) => toText(v) },
  {
    title: '类型',
    dataIndex: 'kind',
    key: 'kind',
    width: 100,
    render: (k: unknown) => <span className={styles.kindTag}>{toText(k)}</span>,
  },
  {
    title: '标题',
    dataIndex: 'title',
    key: 'title',
    ellipsis: true,
    render: (v: unknown) => toText(v),
  },
  {
    title: '内容',
    dataIndex: 'content',
    key: 'content',
    ellipsis: true,
    render: (v: unknown) => <span className={styles.muted}>{toText(v)}</span>,
  },
];

const salesColumns: ColumnsType<SalesLog> = [
  { title: '记录 ID', dataIndex: 'sid', key: 'sid', width: 140, render: (v: unknown) => toText(v) },
  { title: '客户', dataIndex: 'customer', key: 'customer', render: (v: unknown) => toText(v) },
  { title: '销售', dataIndex: 'sales', key: 'sales', render: (v: unknown) => toText(v) },
  {
    title: '轮次',
    key: 'turns',
    width: 100,
    render: (_: unknown, r: SalesLog) => (
      <StatusTag tone="neutral">{Array.isArray(r.turns) ? r.turns.length : 0} 轮</StatusTag>
    ),
  },
];

/** 销售对话明细：角色标签 + 内容，桌面端展开行渲染 */
function TurnsList({ record }: { record: SalesLog }) {
  const turns = Array.isArray(record.turns) ? record.turns : [];
  if (turns.length === 0) {
    return <span className={styles.muted}>无对话内容</span>;
  }
  return (
    <div className={styles.turns}>
      {turns.map((t, i) => (
        <div key={i} className={styles.turnRow}>
          <StatusTag tone={t?.role === 'user' ? 'info' : 'success'}>{toText(t?.role)}</StatusTag>
          <span className={styles.turnContent}>{toText(t?.content)}</span>
        </div>
      ))}
    </div>
  );
}

/** 商品中心：商品查询 / 素材 / 销售与同步记录 */
export default function CatalogPage() {
  const [model, setModel] = useState('');
  const [querying, setQuerying] = useState(false);
  const [productResult, setProductResult] = useState<ProductQueryResult | null>(null);
  const [materials, setMaterials] = useState<MaterialItem[]>([]);
  const [salesLogs, setSalesLogs] = useState<SalesLog[]>([]);
  const [salesTotal, setSalesTotal] = useState(0);
  const [salesPage, setSalesPage] = useState(1);
  const [salesLoading, setSalesLoading] = useState(false);

  const loadMaterials = async () => {
    try {
      setMaterials(normalizeMaterials(await catalogApi.materials()));
    } catch {
      setMaterials([]);
    }
  };

  const loadSales = async (p = 1) => {
    setSalesLoading(true);
    try {
      const { records, total } = normalizeSales(await catalogApi.salesLogs({ page: p, size: 10 }));
      setSalesLogs(records);
      setSalesTotal(total);
      setSalesPage(p);
    } catch {
      setSalesLogs([]);
      setSalesTotal(0);
    } finally {
      setSalesLoading(false);
    }
  };

  useEffect(() => {
    loadMaterials();
    loadSales(1);
  }, []);

  const queryProduct = async () => {
    if (!model.trim()) return;
    setQuerying(true);
    try {
      const raw: unknown = await catalogApi.product({ model: model.trim() });
      if (raw && typeof raw === 'object') {
        setProductResult(raw as ProductQueryResult);
      } else if (typeof raw === 'string') {
        setProductResult({ text: raw });
      } else {
        setProductResult(null);
      }
    } catch {
      setProductResult(null);
      message.error('商品查询失败，请稍后重试');
    } finally {
      setQuerying(false);
    }
  };

  const tabItems = [
    {
      key: 'product',
      label: '商品查询',
      children: (
        <SectionCard>
          <Space.Compact className={styles.searchBar}>
            <Input
              value={model}
              onChange={(e) => setModel(e.target.value)}
              placeholder="输入商品型号，例如 XYZ-100"
              onPressEnter={queryProduct}
            />
            <Button
              type="primary"
              icon={<SearchOutlined />}
              loading={querying}
              onClick={queryProduct}
            >
              查询
            </Button>
          </Space.Compact>
          <div className={styles.resultWrap}>
            <ProductResultView result={productResult} />
          </div>
        </SectionCard>
      ),
    },
    {
      key: 'materials',
      label: '素材列表',
      children: (
        <SectionCard flush>
          <DataTable<MaterialItem>
            rowKey={(r) => `${r.mid}-${r.kind}`}
            columns={materialColumns}
            dataSource={materials}
            pagination={false}
            emptyText={<EmptyState title="暂无素材" />}
          />
        </SectionCard>
      ),
    },
    {
      key: 'sales',
      label: '销售与同步记录',
      children: (
        <SectionCard flush>
          <Table<SalesLog>
            rowKey="sid"
            loading={salesLoading}
            dataSource={salesLogs}
            columns={salesColumns}
            expandable={{ expandedRowRender: (r) => <TurnsList record={r} /> }}
            pagination={{
              current: salesPage,
              pageSize: 10,
              total: salesTotal,
              showTotal: (t) => `共 ${t} 条`,
              onChange: (p) => loadSales(p),
            }}
            locale={{ emptyText: <EmptyState title="暂无销售记录" /> }}
          />
        </SectionCard>
      ),
    },
  ];

  return (
    <PageContainer
      title="商品中心"
      description="查询商品参数与报价、浏览素材、查看销售与同步记录"
    >
      <Tabs items={tabItems} />
    </PageContainer>
  );
}
