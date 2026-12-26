import { useEffect, useState } from 'react';
import { Col, Input, InputNumber, Modal, Row, Select, Space, message } from 'antd';
import { deviceApi } from '../../../api/device';
import type { DeviceChannel, DeviceProtocol, SerialPortItem } from '../../../api/device';
import styles from './ChannelTab.module.css';

const PARITY_OPTIONS = [
  { value: 'NONE', label: '无校验 NONE' },
  { value: 'ODD', label: '奇校验 ODD' },
  { value: 'EVEN', label: '偶校验 EVEN' },
];

const DATA_BIT_OPTIONS = [8, 7, 6, 5].map((v) => ({ value: v, label: `${v} 位` }));
const STOP_BIT_OPTIONS = [1, 2].map((v) => ({ value: v, label: `${v} 位` }));

interface ChannelForm {
  name: string;
  protocolId?: number;
  port: string;
  baudRate: number;
  dataBits: number;
  stopBits: number;
  parity: string;
  timeoutMs: number;
}

interface ChannelFormModalProps {
  open: boolean;
  /** 传入则为编辑，缺省为新增 */
  record?: DeviceChannel;
  protocols: DeviceProtocol[];
  ports: SerialPortItem[];
  onClose: () => void;
  onSaved: () => void;
}

/** 新增 / 编辑通道弹窗：绑定协议与端口，配置串口参数与超时 */
export default function ChannelFormModal({
  open,
  record,
  protocols,
  ports,
  onClose,
  onSaved,
}: ChannelFormModalProps) {
  const [editId, setEditId] = useState<number | undefined>(undefined);
  const [form, setForm] = useState<ChannelForm>({
    name: '',
    protocolId: undefined,
    port: '',
    baudRate: 9600,
    dataBits: 8,
    stopBits: 1,
    parity: 'NONE',
    timeoutMs: 2000,
  });
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    if (record) {
      setEditId(record.id);
      setForm({
        name: record.name,
        protocolId: record.protocolId,
        port: record.port,
        baudRate: record.baudRate,
        dataBits: record.dataBits,
        stopBits: record.stopBits,
        parity: record.parity || 'NONE',
        timeoutMs: record.timeoutMs,
      });
    } else {
      setEditId(undefined);
      setForm({
        name: '',
        protocolId: undefined,
        port: ports.find((p) => p.simulated)?.port ?? ports[0]?.port ?? '',
        baudRate: 9600,
        dataBits: 8,
        stopBits: 1,
        parity: 'NONE',
        timeoutMs: 2000,
      });
    }
  }, [open, record, ports]);

  const save = async () => {
    if (!form.name.trim()) {
      message.warning('请填写通道名称');
      return;
    }
    if (!form.port) {
      message.warning('请选择端口');
      return;
    }
    setSaving(true);
    try {
      await deviceApi.saveChannel(
        {
          name: form.name.trim(),
          protocolId: form.protocolId,
          port: form.port,
          baudRate: form.baudRate,
          dataBits: form.dataBits,
          stopBits: form.stopBits,
          parity: form.parity,
          timeoutMs: form.timeoutMs,
        },
        editId,
      );
      message.success('通道已保存');
      onSaved();
      onClose();
    } catch {
      /* 提示已统一 */
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      open={open}
      title={editId ? '编辑通道' : '新增通道'}
      width={560}
      onCancel={onClose}
      onOk={save}
      okText="保存通道"
      confirmLoading={saving}
      destroyOnHidden
    >
      <Space direction="vertical" size={12} className={styles.modalBody}>
        <div>
          <div className={styles.fieldLabel}>名称</div>
          <Input
            value={form.name}
            onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
          />
        </div>
        <div>
          <div className={styles.fieldLabel}>关联协议</div>
          <Select
            className={styles.control}
            allowClear
            value={form.protocolId}
            onChange={(v) => setForm((f) => ({ ...f, protocolId: v }))}
            placeholder="选择协议"
            options={protocols.map((p) => ({ value: p.id, label: p.name }))}
          />
        </div>
        <div>
          <div className={styles.fieldLabel}>端口</div>
          <Select
            className={styles.control}
            showSearch
            value={form.port}
            onChange={(v) => setForm((f) => ({ ...f, port: v }))}
            placeholder="选择端口"
            options={ports.map((p) => ({
              value: p.port,
              label: `${p.port} · ${p.description}${p.simulated ? '（内置模拟器）' : ''}`,
            }))}
          />
        </div>
        <Row gutter={12}>
          <Col xs={24} sm={8}>
            <div className={styles.fieldLabel}>波特率</div>
            <InputNumber
              className={styles.control}
              min={300}
              max={921600}
              value={form.baudRate}
              onChange={(v) => setForm((f) => ({ ...f, baudRate: v ?? 9600 }))}
            />
          </Col>
          <Col xs={24} sm={8}>
            <div className={styles.fieldLabel}>数据位</div>
            <Select
              className={styles.control}
              value={form.dataBits}
              onChange={(v) => setForm((f) => ({ ...f, dataBits: v }))}
              options={DATA_BIT_OPTIONS}
            />
          </Col>
          <Col xs={24} sm={8}>
            <div className={styles.fieldLabel}>停止位</div>
            <Select
              className={styles.control}
              value={form.stopBits}
              onChange={(v) => setForm((f) => ({ ...f, stopBits: v }))}
              options={STOP_BIT_OPTIONS}
            />
          </Col>
        </Row>
        <Row gutter={12}>
          <Col xs={24} sm={12}>
            <div className={styles.fieldLabel}>校验位</div>
            <Select
              className={styles.control}
              value={form.parity}
              onChange={(v) => setForm((f) => ({ ...f, parity: v }))}
              options={PARITY_OPTIONS}
            />
          </Col>
          <Col xs={24} sm={12}>
            <div className={styles.fieldLabel}>超时（ms）</div>
            <InputNumber
              className={styles.control}
              min={100}
              max={60000}
              value={form.timeoutMs}
              onChange={(v) => setForm((f) => ({ ...f, timeoutMs: v ?? 2000 }))}
            />
          </Col>
        </Row>
      </Space>
    </Modal>
  );
}
