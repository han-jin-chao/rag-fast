import type { ReactNode } from 'react';
import { Button, message, Space, Table, Tag, Tooltip, Tabs } from 'antd';
import { CopyOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { useIsMobile } from '../../../theme/responsive';
import type { DeviceField } from '../../../api/device';
import styles from './deviceCommon.module.css';

/** 表单字段标签类名（统一收口，避免各页面写内联样式） */
export const fieldLabelClass = styles.fieldLabel;

/**
 * device.ts 中 parseProtocol / analyzeFrame / suggestPlan 直接使用 axios 原生 post，
 * 编译期标注为 AxiosResponse<T>，但响应拦截器运行期已把业务 data 直接返回，
 * 这里按真实运行期形状归一化为 T。
 */
export function unwrapData<T>(promise: Promise<unknown>): Promise<T> {
  return promise as Promise<T>;
}

/** ISO 时间本地展示 */
export function fmtTime(value?: string): string {
  if (!value) return '—';
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? value : d.toLocaleString();
}

/** 判断字段类型是否为数值型（用于组帧表单渲染 InputNumber） */
const NUMERIC_TYPE_RE = /^(u?int(8|16|32|64)|float(32|64)?|double|decimal|number|num)/i;

export function isNumericFieldType(type: string): boolean {
  return NUMERIC_TYPE_RE.test(type);
}

/** 深色十六进制报文块，右上角一键复制 */
export function HexBlock({ text, title }: { text?: string; title?: string }) {
  const hasText = !!text && text.trim().length > 0;
  const copy = () => {
    if (!text) return;
    if (navigator.clipboard) {
      navigator.clipboard.writeText(text).then(
        () => message.success('已复制到剪贴板'),
        () => message.error('复制失败'),
      );
    } else {
      message.warning('当前环境不支持剪贴板');
    }
  };
  return (
    <div className={styles.hexWrap}>
      {title ? <div className={styles.hexTitle}>{title}</div> : null}
      <pre className={`mono ${styles.hexBlock}`}>{hasText ? text : '（无数据）'}</pre>
      {hasText ? (
        <Button
          size="small"
          icon={<CopyOutlined />}
          className={[styles.hexCopy, title ? styles.hexCopyWithTitle : '']
            .filter(Boolean)
            .join(' ')}
          onClick={copy}
        >
          复制
        </Button>
      ) : null}
    </div>
  );
}

/**
 * 协议字段表格：checksum 字段带「校验」标识，校验未通过显示红色。
 * showValue 时额外展示解析值（valueText / valueHex）。
 */
export function FieldsTable({
  fields,
  showValue = false,
}: {
  fields: DeviceField[];
  showValue?: boolean;
}) {
  const columns: ColumnsType<DeviceField> = [
    {
      title: '名称',
      dataIndex: 'name',
      render: (value: string, record) => (
        <Space size={4}>
          <span>{value}</span>
          {record.checksum ? (
            <Tooltip title={record.checksumValid === false ? '校验未通过' : '校验字段'}>
              <Tag color={record.checksumValid === false ? 'red' : 'geekblue'}>校验</Tag>
            </Tooltip>
          ) : null}
        </Space>
      ),
    },
    { title: '标签', dataIndex: 'label', width: 130, ellipsis: true },
    { title: '偏移', dataIndex: 'offset', width: 70 },
    { title: '长度', dataIndex: 'length', width: 70 },
    {
      title: '类型',
      dataIndex: 'type',
      width: 100,
      render: (value: string) => <Tag>{value}</Tag>,
    },
    {
      title: '默认值',
      dataIndex: 'defaultValue',
      width: 110,
      render: (value?: string) => value ?? '—',
    },
  ];
  if (showValue) {
    columns.push({
      title: '解析值',
      key: 'value',
      render: (_: unknown, record: DeviceField) => record.valueText || record.valueHex || '—',
    });
  }
  return (
    <Table<DeviceField>
      rowKey={(record, index) => `${record.name}-${index ?? 0}`}
      size="small"
      columns={columns}
      dataSource={fields}
      pagination={false}
      locale={{ emptyText: '无字段' }}
    />
  );
}

export interface TabItemDef<T extends string> {
  key: T;
  label: ReactNode;
  children: ReactNode;
}

/** 移动端横向滚动的分段控件（触控 ≥44px，容器内可横滑，不产生页面横向滚动） */
export function ScrollSegmented<T extends string>({
  options,
  activeKey,
  onChange,
}: {
  options: { key: T; label: ReactNode }[];
  activeKey: T;
  onChange: (key: T) => void;
}) {
  return (
    <div className={styles.scrollTabs} role="tablist">
      {options.map((opt) => (
        <button
          key={opt.key}
          type="button"
          role="tab"
          aria-selected={opt.key === activeKey}
          className={[styles.scrollTab, opt.key === activeKey ? styles.scrollTabActive : '']
            .filter(Boolean)
            .join(' ')}
          onClick={() => onChange(opt.key)}
        >
          {opt.label}
        </button>
      ))}
    </div>
  );
}

/**
 * 响应式 Tabs：桌面用 antd Tabs，移动端换成横向滚动的分段控件。
 * 仅渲染当前激活面板，避免移动端一次性挂载多个重表单。
 */
export function ResponsiveTabs<T extends string>({
  items,
  activeKey,
  onChange,
}: {
  items: TabItemDef<T>[];
  activeKey: T;
  onChange: (key: T) => void;
}) {
  const isMobile = useIsMobile();
  if (isMobile) {
    const active = items.find((item) => item.key === activeKey);
    return (
      <>
        <ScrollSegmented
          activeKey={activeKey}
          onChange={onChange}
          options={items.map((item) => ({ key: item.key, label: item.label }))}
        />
        <div className={styles.fullWidth}>{active?.children ?? null}</div>
      </>
    );
  }
  return (
    <Tabs
      activeKey={activeKey}
      onChange={(key) => onChange(key as T)}
      items={items}
    />
  );
}

/** 解析 / 组帧诊断列表：错误与警告分色展示 */
export function DiagList({
  errors,
  warnings,
  withPrefix = false,
}: {
  errors: string[];
  warnings: string[];
  withPrefix?: boolean;
}) {
  return (
    <ul className={styles.diagList}>
      {errors.map((e, i) => (
        <li key={`e-${i}`} className={styles.diagError}>
          {withPrefix ? `错误：${e}` : e}
        </li>
      ))}
      {warnings.map((w, i) => (
        <li key={`w-${i}`} className={styles.diagWarning}>
          {withPrefix ? `警告：${w}` : w}
        </li>
      ))}
    </ul>
  );
}
