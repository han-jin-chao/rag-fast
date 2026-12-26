import { Pagination } from 'antd';
import { useIsMobile } from '../../../theme/responsive';
import styles from './MobilePager.module.css';

interface MobilePagerProps {
  /** 当前页码 */
  current: number;
  /** 总条数 */
  total: number;
  /** 每页条数 */
  pageSize?: number;
  /** 页码变化 */
  onChange: (page: number) => void;
}

/**
 * 移动端分页器。
 * 共用 DataTable 在移动端降级为卡片列表、不再渲染表格分页，
 * 这里补一个只在小屏出现的分页器，保证服务端分页在移动端仍然可用。
 */
export default function MobilePager({
  current,
  total,
  pageSize = 10,
  onChange,
}: MobilePagerProps) {
  const isMobile = useIsMobile();

  if (!isMobile || total <= pageSize) return null;

  return (
    <div className={styles.pager}>
      <Pagination
        current={current}
        pageSize={pageSize}
        total={total}
        showTotal={(count) => `共 ${count} 条`}
        onChange={(next) => onChange(next)}
      />
    </div>
  );
}
