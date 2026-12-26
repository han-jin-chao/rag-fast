import type {
  CatalogMaterialsResult,
  CatalogSalesResult,
  MaterialItem,
  PageData,
  SalesLog,
} from '../../api/types';

/**
 * 商品中心共享工具：桌面页与移动页共用同一套字段归一化逻辑，
 * 保证两端口径一致（业务逻辑 100% 保留）。
 */

/** 接口字段安全转字符串：非基本类型一律返回空串，避免对象被直接渲染 */
export function toText(v: unknown): string {
  if (typeof v === 'string') return v;
  if (typeof v === 'number' || typeof v === 'boolean') return String(v);
  return '';
}

/** 素材接口返回统一为数组：兼容 { items } 包裹结构，非数组按空数组处理 */
export function normalizeMaterials(raw: unknown): MaterialItem[] {
  const obj = (raw ?? {}) as CatalogMaterialsResult;
  const arr = Array.isArray(raw) ? raw : obj.items;
  return Array.isArray(arr)
    ? (arr as MaterialItem[]).filter((m) => m && typeof m === 'object')
    : [];
}

/** 销售记录接口返回统一为 { records, total }：兼容 { items, count }，非数组按空数组处理 */
export function normalizeSales(raw: unknown): { records: SalesLog[]; total: number } {
  const obj = (raw ?? {}) as PageData<SalesLog> & CatalogSalesResult;
  const records = Array.isArray(obj.records)
    ? obj.records
    : Array.isArray(obj.items)
      ? obj.items
      : [];
  const total = typeof obj.total === 'number' ? obj.total : records.length;
  return { records, total };
}

/** 商品结构化字段：按类型白名单取值，对象 / 数组必须判定后再渲染 */
export function readProductFields(p: {
  model?: unknown;
  category?: unknown;
  lead_time?: unknown;
  leadTime?: unknown;
  price?: unknown;
  stock?: unknown;
  specs?: unknown;
  certs?: unknown;
}) {
  const specsEntries =
    p.specs && typeof p.specs === 'object' && !Array.isArray(p.specs)
      ? Object.entries(p.specs as Record<string, unknown>)
      : [];
  const certs = Array.isArray(p.certs) ? p.certs.map(toText).filter(Boolean) : [];
  return {
    model: toText(p.model),
    category: toText(p.category),
    lead: toText(p.lead_time) || toText(p.leadTime),
    price: toText(p.price),
    stock: toText(p.stock),
    specsEntries,
    certs,
  };
}
