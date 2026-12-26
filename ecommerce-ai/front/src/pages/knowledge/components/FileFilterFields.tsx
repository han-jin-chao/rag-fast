import { Input, Select } from 'antd';
import { STATUS_OPTIONS } from './kbMeta';
import styles from './FileFilterFields.module.css';

interface FileFilterFieldsProps {
  status: string;
  /** 关键词草稿（输入框内容，未提交） */
  keyword: string;
  onStatusChange: (value: string) => void;
  onKeywordChange: (value: string) => void;
  onSearch: () => void;
}

/**
 * 文件列表筛选字段：不包一层容器，直接作为 Fragment 返回，
 * 让桌面筛选栏（横向）与移动筛选抽屉（纵向）各自决定排列方向。
 */
export default function FileFilterFields({
  status,
  keyword,
  onStatusChange,
  onKeywordChange,
  onSearch,
}: FileFilterFieldsProps) {
  return (
    <>
      <Select
        className={styles.statusSelect}
        value={status}
        onChange={onStatusChange}
        options={STATUS_OPTIONS}
      />
      <Input.Search
        allowClear
        className={styles.keywordInput}
        placeholder="搜索文件名"
        value={keyword}
        onChange={(event) => onKeywordChange(event.target.value)}
        onSearch={onSearch}
      />
    </>
  );
}
