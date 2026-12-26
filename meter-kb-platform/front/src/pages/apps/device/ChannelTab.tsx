import { useCallback, useEffect, useState } from 'react';
import { Badge, Button, Popconfirm, Row, Col, Space, Tooltip, message } from 'antd';
import { DeleteOutlined, EditOutlined, PlusOutlined, PoweroffOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { deviceApi } from '../../../api/device';
import type { DeviceChannel, DeviceProtocol, SerialPortItem } from '../../../api/device';
import { DataTable, EmptyState, SectionCard, StatusTag } from '../../../components/ui';
import ChannelFormModal from './ChannelFormModal';
import FrameWorkbench from './FrameWorkbench';
import styles from './ChannelTab.module.css';

interface ChannelTabProps {
  /** 通道打开后引导前往「③ 测试与执行」 */
  onNext?: () => void;
}

/** Tab2：通道与报文收发（通道管理 + 组帧 / 发送 / 报文解析工作台） */
export default function ChannelTab({ onNext }: ChannelTabProps) {
  const [channels, setChannels] = useState<DeviceChannel[]>([]);
  const [protocols, setProtocols] = useState<DeviceProtocol[]>([]);
  const [ports, setPorts] = useState<SerialPortItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [actionId, setActionId] = useState<number | null>(null);
  const [showNextGuide, setShowNextGuide] = useState(false);

  const [modalOpen, setModalOpen] = useState(false);
  const [editRecord, setEditRecord] = useState<DeviceChannel | undefined>(undefined);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [chs, protos, pts] = await Promise.all([
        deviceApi.channels(),
        deviceApi.protocols(),
        deviceApi.ports(),
      ]);
      setChannels(chs);
      setProtocols(protos);
      setPorts(pts);
    } catch {
      /* 提示已统一 */
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const protoName = (id?: number) =>
    id === undefined ? '—' : protocols.find((p) => p.id === id)?.name ?? `#${id}`;

  /** 打开 / 关闭通道 */
  const toggle = async (record: DeviceChannel) => {
    setActionId(record.id);
    try {
      if (record.status === 1) {
        await deviceApi.closeChannel(record.id);
        message.success('通道已关闭');
        setShowNextGuide(false);
      } else {
        await deviceApi.openChannel(record.id);
        message.success('通道已打开');
        if (onNext) {
          setShowNextGuide(true);
        }
      }
      load();
    } catch {
      /* 提示已统一 */
    } finally {
      setActionId(null);
    }
  };

  const openCreate = () => {
    setEditRecord(undefined);
    setModalOpen(true);
  };

  const openEdit = (record: DeviceChannel) => {
    setEditRecord(record);
    setModalOpen(true);
  };

  const handleDelete = async (id: number) => {
    await deviceApi.deleteChannel(id);
    message.success('通道已删除');
    load();
  };

  const columns: ColumnsType<DeviceChannel> = [
    { title: '名称', dataIndex: 'name', ellipsis: true },
    {
      title: '关联协议',
      key: 'protocol',
      width: 130,
      ellipsis: true,
      render: (_, r) => protoName(r.protocolId),
    },
    {
      title: '端口',
      dataIndex: 'port',
      width: 160,
      ellipsis: true,
      render: (value: string, r) => {
        const simulated = r.simulated === 1 || value.toUpperCase() === 'SIMULATOR';
        return (
          <Tooltip title={simulated ? `${value}（内置模拟器）` : value}>
            <Space size={4}>
              <span>{value}</span>
              {simulated ? <Badge status="processing" text="内置模拟器" /> : null}
            </Space>
          </Tooltip>
        );
      },
    },
    {
      title: '串口参数',
      key: 'serial',
      width: 130,
      ellipsis: true,
      render: (_, r) => {
        const text = `${r.baudRate}/${r.dataBits}${r.parity || 'N'}/${r.stopBits}`;
        return (
          <Tooltip title={text}>
            <span>{text}</span>
          </Tooltip>
        );
      },
    },
    {
      title: '超时',
      key: 'timeout',
      width: 90,
      render: (_, r) => `${r.timeoutMs} ms`,
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 100,
      render: (value: number) =>
        value === 1 ? (
          <StatusTag tone="success">已连接</StatusTag>
        ) : (
          <StatusTag tone="neutral">已断开</StatusTag>
        ),
    },
    {
      title: '操作',
      key: 'actions',
      width: 120,
      render: (_, r) => (
        <Space size={0}>
          <Tooltip title={r.status === 1 ? '关闭通道' : '打开通道'}>
            <Button
              type="text"
              size="small"
              loading={actionId === r.id}
              icon={<PoweroffOutlined />}
              aria-label={r.status === 1 ? '关闭通道' : '打开通道'}
              onClick={() => toggle(r)}
            />
          </Tooltip>
          <Tooltip title="编辑通道">
            <Button
              type="text"
              size="small"
              icon={<EditOutlined />}
              aria-label="编辑通道"
              onClick={() => openEdit(r)}
            />
          </Tooltip>
          <Popconfirm title="确定删除该通道？" onConfirm={() => handleDelete(r.id)}>
            <Tooltip title="删除通道">
              <Button
                type="text"
                size="small"
                danger
                icon={<DeleteOutlined />}
                aria-label="删除通道"
              />
            </Tooltip>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  const mobileActions = (r: DeviceChannel) => (
    <Space size={4} wrap>
      <Button
        size="small"
        type="primary"
        loading={actionId === r.id}
        onClick={() => toggle(r)}
      >
        {r.status === 1 ? '关闭' : '打开'}
      </Button>
      <Button size="small" icon={<EditOutlined />} onClick={() => openEdit(r)}>
        编辑
      </Button>
      <Popconfirm title="确定删除该通道？" onConfirm={() => handleDelete(r.id)}>
        <Button size="small" danger icon={<DeleteOutlined />}>
          删除
        </Button>
      </Popconfirm>
    </Space>
  );

  return (
    <Row gutter={[16, 16]}>
      <Col xs={24} lg={10}>
        <SectionCard
          title="通道管理"
          description="通道 = 串口 / TCP 连接配置"
          extra={
            <Button type="primary" size="small" icon={<PlusOutlined />} onClick={openCreate}>
              新增通道
            </Button>
          }
          flush
        >
          <DataTable<DeviceChannel>
            rowKey="id"
            size="small"
            loading={loading}
            columns={columns}
            dataSource={channels}
            pagination={{ pageSize: 6, showTotal: (t) => `共 ${t} 条` }}
            emptyText={
              <EmptyState
                title="暂无通道"
                description="先选一个协议，再绑定串口或 IP，就能收发报文。"
                action={
                  <Button type="primary" onClick={openCreate}>
                    新增通道
                  </Button>
                }
              />
            }
            mobileActions={mobileActions}
          />
        </SectionCard>
      </Col>

      <Col xs={24} lg={14}>
        <SectionCard title="报文收发工作台" className={styles.workbench}>
          <FrameWorkbench
            channels={channels}
            protocols={protocols}
            showNextGuide={showNextGuide}
            onNext={onNext}
          />
        </SectionCard>
      </Col>

      <ChannelFormModal
        open={modalOpen}
        record={editRecord}
        protocols={protocols}
        ports={ports}
        onClose={() => setModalOpen(false)}
        onSaved={load}
      />
    </Row>
  );
}
