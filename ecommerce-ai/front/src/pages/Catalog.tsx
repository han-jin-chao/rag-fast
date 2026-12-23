import { useEffect, useState } from 'react';
import {
  Button,
  Card,
  Empty,
  Input,
  Space,
  Table,
  Tabs,
  Tag,
  Typography,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { SearchOutlined } from '@ant-design/icons';
import { catalogApi } from '../api';
import type { MaterialItem, SalesLog } from '../api/types';

const { Paragraph } = Typography;

const materialColumns: ColumnsType<MaterialItem> = [
  { title: '型号', dataIndex: 'model', key: 'model', width: 140 },
  {
    title: '类型',
    dataIndex: 'kind',
    key: 'kind',
    width: 100,
    render: (k: string) => <Tag color="blue">{k}</Tag>,
  },
  { title: '标题', dataIndex: 'title', key: 'title', ellipsis: true },
  {
    title: '内容',
    dataIndex: 'content',
    key: 'content',
    ellipsis: true,
    render: (v: string) => <span style={{ color: '#595959' }}>{v}</span>,
  },
];

const salesColumns: ColumnsType<SalesLog> = [
  { title: '记录 ID', dataIndex: 'sid', key: 'sid', width: 120 },
  { title: '客户', dataIndex: 'customer', key: 'customer' },
  { title: '销售', dataIndex: 'sales', key: 'sales' },
  {
    title: '轮次',
    key: 'turns',
    render: (_, r) => <Tag>{r.turns?.length ?? 0} 轮</Tag>,
  },
];

/** 商品中心：商品查询 / 素材 / 销售与同步记录 */
export default function Catalog() {
  const [model, setModel] = useState('');
  const [querying, setQuerying] = useState(false);
  const [productText, setProductText] = useState('');
  const [materials, setMaterials] = useState<MaterialItem[]>([]);
  const [salesLogs, setSalesLogs] = useState<SalesLog[]>([]);
  const [salesTotal, setSalesTotal] = useState(0);
  const [salesPage, setSalesPage] = useState(1);
  const [salesLoading, setSalesLoading] = useState(false);

  const loadMaterials = async () => {
    try {
      setMaterials(await catalogApi.materials());
    } catch {
      // 拦截器已提示
    }
  };

  const loadSales = async (p = 1) => {
    setSalesLoading(true);
    try {
      const data = await catalogApi.salesLogs({ page: p, size: 10 });
      setSalesLogs(data.records);
      setSalesTotal(data.total);
      setSalesPage(p);
    } catch {
      // 拦截器已提示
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
      const text = await catalogApi.product({ model: model.trim() });
      setProductText(text);
    } catch {
      setProductText('');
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
          <div style={{ marginTop: 16 }}>
            {productText ? (
              <Paragraph
                style={{
                  whiteSpace: 'pre-wrap',
                  background: '#fafafa',
                  padding: 16,
                  borderRadius: 8,
                  marginBottom: 0,
                }}
              >
                {productText}
              </Paragraph>
            ) : (
              <Empty description="输入型号后查询商品参数 / 报价 / 库存" />
            )}
          </div>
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
              expandedRowRender: (r) => (
                <div style={{ paddingLeft: 24 }}>
                  {r.turns?.map((t, i) => (
                    <div key={i} style={{ marginBottom: 6 }}>
                      <Tag color={t.role === 'user' ? 'blue' : 'green'}>{t.role}</Tag>
                      <span style={{ marginLeft: 8 }}>{t.content}</span>
                    </div>
                  )) ?? <span style={{ color: '#bfbfbf' }}>无对话内容</span>}
                </div>
              ),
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
