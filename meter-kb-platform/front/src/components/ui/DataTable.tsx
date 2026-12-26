import type { ReactNode } from 'react';
import { Table } from 'antd';
import type { TableProps } from 'antd';
import { useIsMobile } from '../../theme/responsive';
import styles from './ui.module.css';

type Column<T> = NonNullable<TableProps<T>['columns']>[number];

interface DataTableProps<T> {
  /** 列定义（桌面端） */
  columns: Column<T>[];
  dataSource: T[];
  rowKey: string | ((record: T) => string);
  loading?: boolean;
  pagination?: TableProps<T>['pagination'];
  scroll?: TableProps<T>['scroll'];
  rowSelection?: TableProps<T>['rowSelection'];
  /** 行点击，移动端卡片同样生效 */
  onRowClick?: (record: T) => void;
  /**
   * 移动端卡片自定义渲染。
   * 不传时自动取「第一列」作标题、其余列前 3 个做键值对。
   */
  renderMobileCard?: (record: T) => ReactNode;
  /** 移动端卡片标题，覆盖自动取列行为 */
  mobileTitle?: (record: T) => ReactNode;
  /** 移动端卡片底部操作 */
  mobileActions?: (record: T) => ReactNode;
  /** 表格上方工具条（批量操作、视图切换等） */
  toolbar?: ReactNode;
  /** 已选中的行（配合 rowSelection 显示批量操作条） */
  selectedCount?: number;
  onClearSelection?: () => void;
  emptyText?: ReactNode;
  size?: TableProps<T>['size'];
  /** 表格纵向滚动高度，桌面端固定表头用 */
  scrollY?: number;
}

/** 取单元格展示值：优先 render 结果，其次 dataIndex 取值 */
function resolveCellValue<T>(column: Column<T>, record: T): ReactNode {
  if ('render' in column && typeof column.render === 'function') {
    const rendered = column.render(record, record, 0) as unknown;
    if (rendered !== undefined && rendered !== null) {
      // antd 的 RenderedCell 允许 { props, children } 形态，统一按 ReactNode 透传
      return rendered as ReactNode;
    }
  }
  if (!('dataIndex' in column)) return null;
  const key = column.dataIndex;
  if (key === undefined || key === null) return null;
  const value = (record as Record<string, unknown>)[String(key)];
  if (value === null || value === undefined || value === '') return null;
  return String(value);
}

/**
 * 数据表格：
 * - 桌面端 antd Table（固定表头 / 横向滚动 / 分页）
 * - 移动端自动降级为卡片列表（每行一张卡，操作收进底部）
 *
 * 移动端不做"横向拖动表格"，避免手指在表格里滑动与页面滚动冲突。
 */
export default function DataTable<T>({
  columns,
  dataSource,
  rowKey,
  loading = false,
  pagination,
  scroll,
  rowSelection,
  onRowClick,
  renderMobileCard,
  mobileTitle,
  mobileActions,
  toolbar,
  selectedCount = 0,
  onClearSelection,
  emptyText,
  size = 'middle',
  scrollY,
}: DataTableProps<T>) {
  const isMobile = useIsMobile();

  const getKey = (record: T, index: number): string => {
    if (typeof rowKey === 'function') return rowKey(record);
    const value = (record as Record<string, unknown>)[rowKey];
    return value === undefined || value === null ? String(index) : String(value);
  };

  const table = (
    <Table<T>
      rowKey={rowKey as TableProps<T>['rowKey']}
      columns={columns}
      dataSource={dataSource}
      loading={loading}
      pagination={pagination}
      rowSelection={rowSelection}
      size={size}
      locale={{ emptyText: emptyText ?? '暂无数据' }}
      scroll={
        scroll ?? (scrollY ? { x: 'max-content', y: scrollY } : { x: 'max-content' })
      }
      onRow={
        onRowClick
          ? (record) => ({
              onClick: () => onRowClick(record),
              style: { cursor: 'pointer' },
            })
          : undefined
      }
    />
  );

  const mobileList = (
    <div className={styles.mobileList}>
      {loading ? <Table<T> loading dataSource={[]} pagination={false} columns={[]} /> : null}
      {!loading && dataSource.length === 0 ? (
        <div className={styles.tableEmpty}>{emptyText ?? '暂无数据'}</div>
      ) : null}
      {!loading &&
        dataSource.map((record, index) => {
          const key = getKey(record, index);
          const autoTitle = mobileTitle
            ? mobileTitle(record)
            : columns[0]
              ? resolveCellValue(columns[0], record)
              : key;
          const fields = columns
            .slice(1, 4)
            .map((column, columnIndex) => ({
              label: String(column.title ?? ''),
              value: resolveCellValue(column, record),
              key: `${key}-f${columnIndex}`,
            }))
            .filter((field) => field.value !== null && field.label !== '');

          return (
            <div
              key={key}
              className={styles.mobileCard}
              onClick={() => onRowClick?.(record)}
              role={onRowClick ? 'button' : undefined}
              tabIndex={onRowClick ? 0 : undefined}
              onKeyDown={
                onRowClick
                  ? (event) => {
                      if (event.key === 'Enter') {
                        event.preventDefault();
                        onRowClick(record);
                      }
                    }
                  : undefined
              }
            >
              {renderMobileCard ? (
                renderMobileCard(record)
              ) : (
                <>
                  <div className={styles.mobileCardHeader}>
                    <div className={styles.mobileCardTitle}>{autoTitle}</div>
                    {resolveCellValue(columns[1] ?? columns[0], record) && columns[1] ? (
                      <div className={styles.mobileCardMeta}>
                        {resolveCellValue(columns[1], record)}
                      </div>
                    ) : null}
                  </div>
                  {fields.length > 0 ? (
                    <div className={styles.mobileCardFields}>
                      {fields.map((field) => (
                        <div key={field.key}>
                          <div className={styles.mobileFieldLabel}>{field.label}</div>
                          <div className={styles.mobileFieldValue}>{field.value}</div>
                        </div>
                      ))}
                    </div>
                  ) : null}
                </>
              )}
              {mobileActions ? (
                <div className={styles.mobileCardFooter} onClick={(event) => event.stopPropagation()}>
                  {mobileActions(record)}
                </div>
              ) : null}
            </div>
          );
        })}
    </div>
  );

  return (
    <>
      {toolbar ? <div style={{ marginBottom: 12 }}>{toolbar}</div> : null}
      {selectedCount > 0 ? (
        <div className={styles.selectionBar}>
          <span>
            已选 <span className={styles.selectionCount}>{selectedCount}</span> 项
          </span>
          {onClearSelection ? (
            <a onClick={onClearSelection} style={{ marginLeft: 'auto' }}>
              清空选择
            </a>
          ) : null}
        </div>
      ) : null}
      {isMobile ? mobileList : <div className={styles.tableWrap}>{table}</div>}
    </>
  );
}
