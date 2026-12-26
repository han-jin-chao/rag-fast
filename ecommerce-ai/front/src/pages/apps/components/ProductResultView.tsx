import { Descriptions, Typography } from 'antd';
import { EmptyState } from '../../../components/ui';
import type { ProductInfo, ProductQueryResult } from '../../../api/types';
import { readProductFields, toText } from '../catalogUtils';
import styles from './ProductResultView.module.css';

const { Paragraph } = Typography;

/** 结构化商品渲染：字段按类型白名单输出，对象 / 数组必须判定后再渲染 */
function ProductView({ product }: { product: ProductInfo }) {
  const { model, category, lead, price, stock, specsEntries, certs } = readProductFields(product);

  return (
    <div>
      {model || category ? (
        <div className={styles.head}>
          <span className={styles.model}>{model}</span>
          {category ? <span className={styles.category}>{category}</span> : null}
        </div>
      ) : null}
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
        {certs.length > 0 ? (
          <Descriptions.Item label="资质">{certs.join('、')}</Descriptions.Item>
        ) : null}
      </Descriptions>
    </div>
  );
}

/**
 * 商品查询结果渲染：优先结构化 product，缺失时回退到 text 文本，
 * 绝不直接渲染对象。桌面页与移动页共用。
 */
export default function ProductResultView({ result }: { result: ProductQueryResult | null }) {
  if (!result) {
    return <EmptyState title="输入型号后查询商品参数 / 报价 / 库存" />;
  }
  const product = result.product;
  if (product && typeof product === 'object') {
    return <ProductView product={product} />;
  }
  const text = toText(result.text);
  if (text) {
    return <Paragraph className={styles.textResult}>{text}</Paragraph>;
  }
  return <EmptyState title="未查询到该型号的商品信息" />;
}
