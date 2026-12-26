import { useEffect, useState } from 'react';
import {
  Button,
  Card,
  Descriptions,
  Empty,
  Input,
  Space,
  Table,
  Tabs,
  Tag,
  Typography,
  message,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { SearchOutlined } from '@ant-design/icons';
import { catalogApi } from '../api';
import type {
  CatalogMaterialsResult,
  CatalogSalesResult,
  MaterialItem,
  PageData,
  ProductInfo,
  ProductQueryResult,
  SalesLog,
} from '../api/types';

const { Paragraph } = Typography;

/** 接口字段安全转字符串：非基本类型一律返回空串，避免对象被直接渲染 */
function toText(v: unknown): string {
  if (typeof v === 'string') return v;
  if (typeof v === 'number' || typeof v === 'boolean') return String(v);
  return '';
}

/** 素材接口返回统一为数组：兼容 { items } 包裹结构，非数组按空数组处理 */
function normalizeMaterials(raw: unknown): MaterialItem[] {
  const obj = (raw ?? {}) as CatalogMaterialsResult;
  const arr = Array.isArray(raw) ? raw : obj.items;
  return Array.isArray(arr)
    ? (arr as MaterialItem[]).filter((m) => m && typeof m === 'object')
    : [];
}

/** 销售记录接口返回统一为 { records, total }：兼容 { items, count }，非数组按空数组处理 */
function normalizeSales(raw: unknown): { records: SalesLog[]; total: number } {
  const obj = (raw ?? {}) as PageData<SalesLog> & CatalogSalesResult;
  const records = Array.isArray(obj.records)
    ? obj.records
    : Array.isArray(obj.items)
      ? obj.items
      : [];
  const total = typeof obj.total === 'number' ? obj.total : records.length;
  return { records, total };
}

/** 结构化商品渲染：字段按类型白名单输出，对象 / 数组必须判定后再渲染 */
function renderProduct(p: ProductInfo) {
  const model = toText(p.model);
  const category = toText(p.category);
  const lead = toText(p.lead_time) || toText(p.leadTime);
  const price = toText(p.price);
  const stock = toText(p.stock);
  const specsEntries =
    p.specs && typeof p.specs === 'object' && !Array.isArray(p.specs)
      ? Object.entries(p.specs)
      : [];
  const certs = Array.isArray(p.certs) ? p.certs.map(toText).filter(Boolean) : [];

  return (
    <div>
      {(model || category) && (
        <div style={{ fontSize: 16, fontWeight: 600, marginBottom: 12 }}>
          {model}
          {category ? (
            <span style={{ color: '#8c8c8c', fontWeight: 400, marginLeft: 8 }}>{category}</span>
          ) : null}
        </div>
      )}
      <Descriptions bordered size="small" column={1}>
        {model ? <Descriptions.Item label="型号">{model}</Descriptions.Item> : null}
        {category ? <Descriptions.Item label="类别">{category}</Descriptions.Item> : null}
        {specsEntries.length > 0 ? (
          <Descriptions.Item label="参数">
            {specsEntries.map(([k, v]) => (
              <div key={k}>
                {k}：{toText(v)}
              </div>
            ))}
          </Descriptions.Item>
        ) : null}
        {price ? <Descriptions.Item label="单价">{price} 元</Descriptions.Item> : null}
        {stock ? <Descriptions.Item label="库存">{stock} 只</Descriptions.Item> : null}
        {lead ? <Descriptions.Item label="交期">{lead}</Descriptions.Item> : null}
        {certs.length > 0 ? <Descriptions.Item label="资质">{certs.join('、')}</Descriptions.Item> : null}
      </Descriptions>
    </div>
  );
}

/** 查询结果渲染：优先结构化 product，缺失时回退到 text 文本，绝不直接渲染对象 */
function renderProductResult(res: ProductQueryResult | null) {
  if (!res) {
    return <Empty description="输入型号后查询商品参数 / 报价 / 库存" />;
  }
  const product = res.product;
  if (product && typeof product === 'object') {
    return renderProduct(product);
  }
  const text = toText(res.text);
  if (text) {
    return (
      <Paragraph
        style={{
          whiteSpace: 'pre-wrap',
          background: '#fafafa',
          padding: 16,
          borderRadius: 8,
          marginBottom: 0,
        }}
      >
        {text}
      </Paragraph>
    );
  }
  return <Empty description="未查询到该型号的商品信息" />;
}

const materialColumns: ColumnsType<MaterialItem> = [
  { title: '型号', dataIndex: 'model', key: 'model', width: 140, render: (v) => toText(v) },
  {
    title: '类型',
    dataIndex: 'kind',
    key: 'kind',
    width: 100,
    render: (k) => <Tag color="blue">{toText(k)}</Tag>,
  },
  { title: '标题', dataIndex: 'title', key: 'title', ellipsis: true, render: (v) => toText(v) },
  {
    title: '内容',
    dataIndex: 'content',
    key: 'content',
    ellipsis: true,
    render: (v) => <span style={{ color: '#595959' }}>{toText(v)}</span>,
  },
];

const salesColumns: ColumnsType<SalesLog> = [
  { title: '记录 ID', dataIndex: 'sid', key: 'sid', width: 120, render: (v) => toText(v) },
  { title: '客户', dataIndex: 'customer', key: 'customer', render: (v) => toText(v) },
  { title: '销售', dataIndex: 'sales', key: 'sales', render: (v) => toText(v) },
  {
    title: '轮次',
    key: 'turns',
    render: (_, r) => <Tag>{Array.isArray(r.turns) ? r.turns.length : 0} 轮</Tag>,
  },
];

/** 商品中心：商品查询 / 素材 / 销售与同步记录 */
export default function Catalog() {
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
        <Card className="enterprise-card">
          <Space.Compact style={{ width: '100%', maxWidth: 560 }}>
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
          <div style={{ marginTop: 16 }}>{renderProductResult(productResult)}</div>
        </Card>
      ),
    },
    {
      key: 'materials',
      label: '素材列表',
      children: (
        <Card className="enterprise-card">
          <Table<MaterialItem>
            rowKey={(r) => `${r.mid}-${r.kind}`}
            dataSource={materials}
            columns={materialColumns}
            pagination={false}
            locale={{ emptyText: <Empty description="暂无素材" /> }}
          />
        </Card>
      ),
    },
    {
      key: 'sales',
      label: '销售与同步记录',
      children: (
        <Card className="enterprise-card">
          <Table<SalesLog>
            rowKey="sid"
            loading={salesLoading}
            dataSource={salesLogs}
            columns={salesColumns}
            expandable={{
              expandedRowRender: (r) => {
                const turns = Array.isArray(r.turns) ? r.turns : [];
                return (
                  <div style={{ paddingLeft: 24 }}>
                    {turns.length > 0 ? (
                      turns.map((t, i) => (
                        <div key={i} style={{ marginBottom: 6 }}>
                          <Tag color={t?.role === 'user' ? 'blue' : 'green'}>{toText(t?.role)}</Tag>
                          <span style={{ marginLeft: 8 }}>{toText(t?.content)}</span>
                        </div>
                      ))
                    ) : (
                      <span style={{ color: '#bfbfbf' }}>无对话内容</span>
                    )}
                  </div>
                );
              },
            }}
            pagination={{
              current: salesPage,
              pageSize: 10,
              total: salesTotal,
              showTotal: (t) => `共 ${t} 条`,
              onChange: (p) => loadSales(p),
            }}
            locale={{ emptyText: <Empty description="暂无销售记录" /> }}
          />
        </Card>
      ),
    },
  ];

  return (
    <div>
      <div style={{ marginBottom: 12 }}>
        <span className="page-hero-title">商品中心</span>
      </div>
      <Tabs items={tabItems} />
    </div>
  );
}
