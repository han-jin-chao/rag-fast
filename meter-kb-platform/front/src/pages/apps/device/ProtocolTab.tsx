import { useCallback, useEffect, useState } from 'react';
import { Alert, Button, Input, Popconfirm, Space, Tag, Tooltip, Upload, message } from 'antd';
import {
  DeleteOutlined,
  EditOutlined,
  EyeOutlined,
  PlusOutlined,
  UploadOutlined,
} from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { deviceApi } from '../../../api/device';
import type { DeviceProtocol } from '../../../api/device';
import { DataTable, EmptyState, FilterBar, SectionCard, StatusTag } from '../../../components/ui';
import { fmtTime, unwrapData } from './common';
import { ProtocolEditModal, ProtocolParseModal, endianOf, type ParsedProtocol } from './ProtocolModals';
import ProtocolFieldsModal from './ProtocolFieldsModal';
import styles from './ProtocolTab.module.css';

/** 协议状态归一化：兼容 1/0 与 ACTIVE/ENABLED 等口径 */
function protocolStatusMeta(value: string): { tone: 'success' | 'neutral'; label: string } {
  const on = ['1', 'ACTIVE', 'ENABLED', 'ON', 'TRUE'].includes(String(value).toUpperCase());
  return on ? { tone: 'success', label: '启用' } : { tone: 'neutral', label: '停用' };
}

interface ProtocolTabProps {
  /** 创建协议后引导前往「② 通道与收发」 */
  onNext?: () => void;
}

/** Tab1：协议管理（说明书导入 + AI 解析 + 字段查看 + 增删改） */
export default function ProtocolTab({ onNext }: ProtocolTabProps) {
  const [list, setList] = useState<DeviceProtocol[]>([]);
  const [loading, setLoading] = useState(false);
  const [keyword, setKeyword] = useState('');
  const [showNextHint, setShowNextHint] = useState(false);

  const [importing, setImporting] = useState(false);
  const [parsed, setParsed] = useState<ParsedProtocol | null>(null);

  const [editOpen, setEditOpen] = useState(false);
  const [editRecord, setEditRecord] = useState<DeviceProtocol | undefined>(undefined);

  const [fieldsProto, setFieldsProto] = useState<DeviceProtocol | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setList(await deviceApi.protocols(keyword || undefined));
    } catch {
      /* 请求拦截器已统一提示 */
    } finally {
      setLoading(false);
    }
  }, [keyword]);

  useEffect(() => {
    void load();
  }, [load]);

  /** 导入设备说明书：上传后弹出 AI 解析结果 */
  const handleImport = async (file: File) => {
    setImporting(true);
    try {
      const res = await unwrapData<ParsedProtocol>(deviceApi.parseProtocol(file));
      setParsed(res);
    } catch {
      /* 提示已统一 */
    } finally {
      setImporting(false);
    }
  };

  const openCreate = () => {
    setEditRecord(undefined);
    setEditOpen(true);
  };

  const openEdit = (record: DeviceProtocol) => {
    setEditRecord(record);
    setEditOpen(true);
  };

  const handleDelete = async (id: number) => {
    await deviceApi.deleteProtocol(id);
    message.success('协议已删除');
    load();
  };

  const columns: ColumnsType<DeviceProtocol> = [
    { title: '名称', dataIndex: 'name', ellipsis: true },
    {
      title: '来源文档',
      dataIndex: 'docName',
      width: 180,
      ellipsis: true,
      render: (value?: string) => value || '—',
    },
    {
      title: '传输方式',
      dataIndex: 'transport',
      width: 120,
      render: (value: string) => (
        <Tag color={value === 'TCP' ? 'geekblue' : 'blue'}>{value || '—'}</Tag>
      ),
    },
    {
      title: '字节序',
      key: 'endian',
      width: 100,
      render: (_, record) => <Tag>{endianOf(record.spec)}</Tag>,
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 100,
      render: (value: string) => {
        const meta = protocolStatusMeta(value);
        return <StatusTag tone={meta.tone}>{meta.label}</StatusTag>;
      },
    },
    {
      title: '创建时间',
      dataIndex: 'createTime',
      width: 180,
      render: (value?: string) => fmtTime(value),
    },
    {
      title: '操作',
      key: 'actions',
      width: 130,
      render: (_, record) => (
        <Space size={0}>
          <Tooltip title="查看字段">
            <Button
              type="text"
              size="small"
              icon={<EyeOutlined />}
              aria-label="查看字段"
              onClick={() => setFieldsProto(record)}
            />
          </Tooltip>
          <Tooltip title="编辑">
            <Button
              type="text"
              size="small"
              icon={<EditOutlined />}
              aria-label="编辑"
              onClick={() => openEdit(record)}
            />
          </Tooltip>
          <Popconfirm title="确定删除该协议？" onConfirm={() => handleDelete(record.id)}>
            <Tooltip title="删除">
              <Button
                type="text"
                size="small"
                danger
                icon={<DeleteOutlined />}
                aria-label="删除"
              />
            </Tooltip>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  const importButton = (
    <Upload
      accept=".pdf,.docx,.doc,.txt,.md,.xlsx,.xls"
      showUploadList={false}
      beforeUpload={(file) => {
        void handleImport(file);
        return false;
      }}
    >
      <Button type="primary" icon={<UploadOutlined />} loading={importing}>
        导入设备说明书
      </Button>
    </Upload>
  );

  const mobileActions = (record: DeviceProtocol) => (
    <Space size={4} wrap>
      <Button size="small" icon={<EyeOutlined />} onClick={() => setFieldsProto(record)}>
        字段
      </Button>
      <Button size="small" icon={<EditOutlined />} onClick={() => openEdit(record)}>
        编辑
      </Button>
      <Popconfirm title="确定删除该协议？" onConfirm={() => handleDelete(record.id)}>
        <Button size="small" danger icon={<DeleteOutlined />}>
          删除
        </Button>
      </Popconfirm>
    </Space>
  );

  return (
    <SectionCard title="协议管理" description="协议是设备通讯的第一步：定义请求 / 响应报文的字段与字节序" flush>
      <div className={styles.toolbar}>
        <FilterBar
          renderFields={() => (
            <Input
              allowClear
              className={styles.searchInput}
              placeholder="搜索协议名称 / 来源文档"
              value={keyword}
              onChange={(e) => setKeyword(e.target.value)}
              onPressEnter={() => load()}
            />
          )}
          onSearch={() => load()}
          onReset={() => {
            setKeyword('');
          }}
          extra={
            <Space wrap>
              {importButton}
              <Button icon={<PlusOutlined />} onClick={openCreate}>
                新增协议
              </Button>
            </Space>
          }
        />
      </div>

      {showNextHint && onNext ? (
        <div className={styles.alertWrap}>
          <Alert
            type="success"
            showIcon
            closable
            onClose={() => setShowNextHint(false)}
            message={
              <Space size={8} wrap>
                <span>协议已创建，下一步：配置通道</span>
                <Button
                  type="link"
                  size="small"
                  className={styles.inlineLink}
                  onClick={() => {
                    setShowNextHint(false);
                    onNext();
                  }}
                >
                  配置通道 →
                </Button>
              </Space>
            }
          />
        </div>
      ) : null}

      <DataTable<DeviceProtocol>
        rowKey="id"
        loading={loading}
        columns={columns}
        dataSource={list}
        pagination={{ pageSize: 8, showTotal: (t) => `共 ${t} 条` }}
        emptyText={
          <EmptyState
            title="暂无协议"
            description="协议是设备通讯的第一步：定义请求 / 响应报文的字段与字节序。建议先导入说明书，AI 会自动解析出字段。"
          />
        }
        mobileActions={mobileActions}
      />

      <ProtocolEditModal
        open={editOpen}
        record={editRecord}
        onClose={() => setEditOpen(false)}
        onSaved={(created) => {
          if (created) setShowNextHint(true);
          load();
        }}
      />
      <ProtocolParseModal
        parsed={parsed}
        onClose={() => setParsed(null)}
        onSaved={() => {
          setShowNextHint(true);
          load();
        }}
      />
      <ProtocolFieldsModal proto={fieldsProto} onClose={() => setFieldsProto(null)} />
    </SectionCard>
  );
}
