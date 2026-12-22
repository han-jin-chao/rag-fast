import type { CSSProperties } from 'react';
import { Button, message, Space, Table, Tag, Tooltip } from 'antd';
import { CopyOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import type { DeviceField } from '../../api/device';

/** 十六进制报文统一等宽字体 */
export const HEX_FONT_FAMILY = 'Consolas, Monaco, monospace';

/** 深色十六进制代码块样式 */
export const hexBlockStyle: CSSProperties = {
  background: '#0b1021',
  color: '#d6e2ff',
  fontFamily: HEX_FONT_FAMILY,
  letterSpacing: '0.08em',
  padding: '10px 12px',
  borderRadius: 8,
  fontSize: 13,
  lineHeight: 1.7,
  whiteSpace: 'pre-wrap',
  wordBreak: 'break-all',
  margin: 0,
};

/** 表单字段标签样式 */
export const fieldLabelStyle: CSSProperties = {
  color: '#8c8c8c',
  fontSize: 12,
  marginBottom: 4,
};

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
    <div style={{ position: 'relative' }}>
      {title ? (
        <div style={{ color: '#8c8c8c', fontSize: 12, marginBottom: 4 }}>{title}</div>
      ) : null}
      <pre style={hexBlockStyle}>{hasText ? text : '（无数据）'}</pre>
      {hasText ? (
        <Button
          size="small"
          icon={<CopyOutlined />}
          style={{ position: 'absolute', right: 8, top: title ? 26 : 8 }}
          onClick={copy}
        >
          复制
        </Button>
      ) : null}
    </div>
  );
}

/** 判断字段类型是否为数值型（用于组帧表单渲染 InputNumber） */
const NUMERIC_TYPE_RE = /^(u?int(8|16|32|64)|float(32|64)?|double|decimal|number|num)/i;

export function isNumericFieldType(type: string): boolean {
  return NUMERIC_TYPE_RE.test(type);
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
