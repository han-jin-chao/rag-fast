import { useEffect, useState } from 'react';
import { Button, Input, Segmented, message } from 'antd';
import { SearchOutlined } from '@ant-design/icons';
import { EmptyState, PageContainer, SectionCard, StatusTag } from '../../components/ui';
import { catalogApi } from '../../api';
import type { MaterialItem, ProductQueryResult, SalesLog } from '../../api/types';
import { normalizeMaterials, normalizeSales, toText } from './catalogUtils';
import ProductResultView from './components/ProductResultView';
import styles from './CatalogMobile.module.css';

type TabKey = 'product' | 'materials' | 'sales';

const SEGMENTS: { label: string; value: TabKey }[] = [
  { label: '商品查询', value: 'product' },
  { label: '素材', value: 'materials' },
  { label: '销售记录', value: 'sales' },
];

/** 商品中心（移动端）：分段控件 + 卡片列表，无横向滚动 */
export default function CatalogMobile() {
  const [active, setActive] = useState<TabKey>('product');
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

  const pageCount = Math.max(1, Math.ceil(salesTotal / 10));

  return (
    <PageContainer title="商品中心" description="查询商品参数与报价、浏览素材、查看销售记录">
      <Segmented
        block
        options={SEGMENTS}
        value={active}
        onChange={(v) => setActive(String(v) as TabKey)}
        className={styles.segmented}
      />

      {active === 'product' ? (
        <SectionCard>
          <div className={styles.searchRow}>
            <Input
              value={model}
              onChange={(e) => setModel(e.target.value)}
              placeholder="输入商品型号，例如 XYZ-100"
              onPressEnter={queryProduct}
              className={styles.searchInput}
            />
            <Button
              type="primary"
              icon={<SearchOutlined />}
              loading={querying}
              onClick={queryProduct}
              className={styles.touchBtn}
            >
              查询
            </Button>
          </div>
          <div className={styles.resultWrap}>
            <ProductResultView result={productResult} />
          </div>
        </SectionCard>
      ) : null}

      {active === 'materials' ? (
        <div className={styles.list}>
          {materials.length === 0 ? <EmptyState title="暂无素材" /> : null}
          {materials.map((m) => (
            <div key={`${m.mid}-${m.kind}`} className={styles.card}>
              <div className={styles.cardHead}>
                <span className={styles.cardTitle}>{toText(m.model) || '-'}</span>
                <span className={styles.kindTag}>{toText(m.kind)}</span>
              </div>
              <div className={styles.cardSub}>{toText(m.title) || '-'}</div>
              <div className={styles.cardBody}>{toText(m.content) || '-'}</div>
            </div>
          ))}
        </div>
      ) : null}

      {active === 'sales' ? (
        <div className={styles.list}>
          {salesLoading ? <div className={styles.hint}>加载中…</div> : null}
          {!salesLoading && salesLogs.length === 0 ? <EmptyState title="暂无销售记录" /> : null}
          {salesLogs.map((r) => {
            const turns = Array.isArray(r.turns) ? r.turns : [];
            return (
              <div key={r.sid} className={styles.card}>
                <div className={styles.cardHead}>
                  <span className={styles.cardTitle}>{toText(r.customer) || '-'}</span>
                  <StatusTag tone="neutral">{turns.length} 轮</StatusTag>
                </div>
                <div className={styles.cardSub}>
                  销售：{toText(r.sales) || '-'} · 记录 {toText(r.sid) || '-'}
                </div>
                {turns.length > 0 ? (
                  <div className={styles.turns}>
                    {turns.map((t, i) => (
                      <div key={i} className={styles.turnRow}>
                        <StatusTag tone={t?.role === 'user' ? 'info' : 'success'}>
                          {toText(t?.role)}
                        </StatusTag>
                        <span className={styles.turnContent}>{toText(t?.content)}</span>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className={styles.hint}>无对话内容</div>
                )}
              </div>
            );
          })}
          <div className={styles.pager}>
            <Button
              disabled={salesPage <= 1}
              onClick={() => loadSales(salesPage - 1)}
              className={styles.touchBtn}
            >
              上一页
            </Button>
            <span className={styles.pageInfo}>
              {salesPage} / {pageCount}
            </span>
            <Button
              disabled={salesPage >= pageCount}
              onClick={() => loadSales(salesPage + 1)}
              className={styles.touchBtn}
            >
              下一页
            </Button>
          </div>
        </div>
      ) : null}
    </PageContainer>
  );
}
