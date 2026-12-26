import { useState, type ReactNode } from 'react';
import { Button, Drawer, Space } from 'antd';
import { FilterOutlined } from '@ant-design/icons';
import { useIsMobile } from '../../theme/responsive';
import styles from './ui.module.css';

interface FilterBarProps {
  /** 渲染筛选字段（桌面与移动抽屉共用同一份定义，避免两套表单不同步） */
  renderFields: () => ReactNode;
  /** 查询 */
  onSearch?: () => void;
  /** 重置 */
  onReset?: () => void;
  /** 桌面端右侧额外操作 */
  extra?: ReactNode;
  searchText?: string;
  resetText?: string;
}

/**
 * 筛选栏：
 * - 桌面端横向排列，操作按钮靠右
 * - 移动端折叠为一个「筛选」按钮，点击从底部弹出抽屉
 *
 * 移动端不把整排筛选控件直接铺在页面上：竖屏宽度下会把内容挤出首屏。
 */
export default function FilterBar({
  renderFields,
  onSearch,
  onReset,
  extra,
  searchText = '查询',
  resetText = '重置',
}: FilterBarProps) {
  const isMobile = useIsMobile();
  const [open, setOpen] = useState(false);

  const actions = (
    <Space className={styles.filterActions} size={8}>
      {extra}
      {onReset ? (
        <Button onClick={onReset} disabled={false}>
          {resetText}
        </Button>
      ) : null}
      {onSearch ? (
        <Button type="primary" onClick={onSearch}>
          {searchText}
        </Button>
      ) : null}
    </Space>
  );

  if (!isMobile) {
    return (
      <div className={styles.filterBar}>
        {renderFields()}
        {actions}
      </div>
    );
  }

  return (
    <>
      <Button
        className={styles.filterMobileTrigger}
        icon={<FilterOutlined />}
        onClick={() => setOpen(true)}
      >
        筛选与排序
      </Button>
      <Drawer
        open={open}
        onClose={() => setOpen(false)}
        placement="bottom"
        height="auto"
        title="筛选与排序"
        styles={{ body: { padding: 16 } }}
        destroyOnHidden
      >
        <div className={styles.filterDrawerBody}>{renderFields()}</div>
        <div className={styles.filterDrawerFooter}>
          {onReset ? (
            <Button
              onClick={() => {
                onReset();
              }}
            >
              {resetText}
            </Button>
          ) : null}
          {onSearch ? (
            <Button
              type="primary"
              onClick={() => {
                onSearch();
                setOpen(false);
              }}
            >
              {searchText}
            </Button>
          ) : null}
        </div>
      </Drawer>
    </>
  );
}
