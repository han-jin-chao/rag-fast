import { useEffect, useState } from 'react';
import { Alert, Col, Input, Modal, Row, Select, Space, message } from 'antd';
import { deviceApi } from '../../../api/device';
import type { DeviceProtocol } from '../../../api/device';
import styles from './ProtocolTab.module.css';

export const TRANSPORT_OPTIONS = [
  { value: 'SERIAL', label: '串口 SERIAL' },
  { value: 'TCP', label: 'TCP' },
];

export const ENDIAN_OPTIONS = [
  { value: 'big', label: '大端 big' },
  { value: 'little', label: '小端 little' },
];

/** 从 spec JSON 中解析字节序（仅用于展示） */
export function endianOf(spec?: string): string {
  if (!spec) return '—';
  try {
    const obj = JSON.parse(spec) as { endian?: string };
    return obj.endian || '—';
  } catch {
    return '—';
  }
}

/** 设备说明书 AI 解析结果 */
export interface ParsedProtocol {
  docName: string;
  text: string;
  spec: string | null;
  name: string;
  transport: string;
  endian: string;
  errors: string[];
  warnings: string[];
  rawAdvice?: string;
}

interface ProtocolEditModalProps {
  open: boolean;
  /** 传入则为编辑，缺省为新增 */
  record?: DeviceProtocol;
  onClose: () => void;
  /** 保存成功后回调（刷新列表 / 提示下一步） */
  onSaved: (created: boolean) => void;
}

/** 新增 / 编辑协议弹窗 */
export function ProtocolEditModal({ open, record, onClose, onSaved }: ProtocolEditModalProps) {
  const [editId, setEditId] = useState<number | undefined>(undefined);
  const [form, setForm] = useState({
    name: '',
    transport: 'SERIAL',
    endian: 'big',
    spec: '',
    docName: '',
  });
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    if (record) {
      setEditId(record.id);
      const endian = endianOf(record.spec);
      setForm({
        name: record.name,
        transport: record.transport || 'SERIAL',
        endian: endian === '—' ? 'big' : endian,
        spec: record.spec || '',
        docName: record.docName || '',
      });
    } else {
      setEditId(undefined);
      setForm({ name: '', transport: 'SERIAL', endian: 'big', spec: '', docName: '' });
    }
  }, [open, record]);

  const save = async () => {
    if (!form.name.trim()) {
      message.warning('请填写协议名称');
      return;
    }
    setSaving(true);
    try {
      await deviceApi.saveProtocol(
        {
          name: form.name.trim(),
          transport: form.transport,
          spec: form.spec,
          docName: form.docName || undefined,
        },
        editId,
      );
      message.success('协议已保存');
      onSaved(!editId);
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
      title={editId ? '编辑协议' : '新增协议'}
      width={720}
      onCancel={onClose}
      onOk={save}
      okText="保存协议"
      confirmLoading={saving}
      destroyOnHidden
    >
      <Space direction="vertical" size={12} className={styles.modalBody}>
        <div>
          <div className={styles.fieldLabel}>协议名称</div>
          <Input
            value={form.name}
            onChange={(e) => setForm((p) => ({ ...p, name: e.target.value }))}
          />
        </div>
        <Row gutter={12}>
          <Col xs={24} sm={12}>
            <div className={styles.fieldLabel}>传输方式</div>
            <Select
              className={styles.control}
              value={form.transport}
              onChange={(v) => setForm((p) => ({ ...p, transport: v }))}
              options={TRANSPORT_OPTIONS}
            />
          </Col>
          <Col xs={24} sm={12}>
            <div className={styles.fieldLabel}>字节序</div>
            <Select
              className={styles.control}
              value={form.endian}
              onChange={(v) => setForm((p) => ({ ...p, endian: v }))}
              options={ENDIAN_OPTIONS}
            />
          </Col>
        </Row>
        <div>
          <div className={styles.fieldLabel}>协议 spec JSON（可粘贴手动录入）</div>
          <Input.TextArea
            rows={10}
            value={form.spec}
            onChange={(e) => setForm((p) => ({ ...p, spec: e.target.value }))}
            className={`mono ${styles.specInput}`}
            placeholder='{"endian":"big","request":[],"response":[]}'
          />
        </div>
      </Space>
    </Modal>
  );
}

interface ProtocolParseModalProps {
  parsed: ParsedProtocol | null;
  onClose: () => void;
  onSaved: () => void;
}

/** 设备说明书 AI 解析结果弹窗：确认字段后可保存为协议 */
export function ProtocolParseModal({ parsed, onClose, onSaved }: ProtocolParseModalProps) {
  const [form, setForm] = useState({ name: '', transport: 'SERIAL', endian: 'big', spec: '' });
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!parsed) return;
    setForm({
      name: parsed.name || '',
      transport: parsed.transport || 'SERIAL',
      endian: parsed.endian || 'big',
      spec: parsed.spec ?? '',
    });
  }, [parsed]);

  const save = async () => {
    if (!form.name.trim()) {
      message.warning('请填写协议名称');
      return;
    }
    setSaving(true);
    try {
      await deviceApi.saveProtocol({
        name: form.name.trim(),
        transport: form.transport,
        spec: form.spec,
        docName: parsed?.docName || undefined,
      });
      message.success('协议已保存');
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
      open={!!parsed}
      title="AI 解析结果"
      width={720}
      onCancel={onClose}
      onOk={save}
      okText="保存协议"
      confirmLoading={saving}
      destroyOnHidden
    >
      <Space direction="vertical" size={12} className={styles.modalBody}>
        {parsed ? (
          <Alert
            type={parsed.errors.length ? 'error' : parsed.warnings.length ? 'warning' : 'success'}
            showIcon
            message="解析诊断"
            description={
              <ul className={styles.diagList}>
                {parsed.errors.map((e, i) => (
                  <li key={`e-${i}`} className={styles.diagError}>
                    错误：{e}
                  </li>
                ))}
                {parsed.warnings.map((w, i) => (
                  <li key={`w-${i}`} className={styles.diagWarning}>
                    警告：{w}
                  </li>
                ))}
                {parsed.errors.length === 0 && parsed.warnings.length === 0 ? (
                  <li className={styles.diagOk}>未发现问题</li>
                ) : null}
              </ul>
            }
          />
        ) : null}
        <div>
          <div className={styles.fieldLabel}>协议名称</div>
          <Input
            value={form.name}
            onChange={(e) => setForm((p) => ({ ...p, name: e.target.value }))}
            placeholder="例如：Modbus-RTU 电表协议"
          />
        </div>
        <Row gutter={12}>
          <Col xs={24} sm={12}>
            <div className={styles.fieldLabel}>传输方式</div>
            <Select
              className={styles.control}
              value={form.transport}
              onChange={(v) => setForm((p) => ({ ...p, transport: v }))}
              options={TRANSPORT_OPTIONS}
            />
          </Col>
          <Col xs={24} sm={12}>
            <div className={styles.fieldLabel}>字节序</div>
            <Select
              className={styles.control}
              value={form.endian}
              onChange={(v) => setForm((p) => ({ ...p, endian: v }))}
              options={ENDIAN_OPTIONS}
            />
          </Col>
        </Row>
        <div>
          <div className={styles.fieldLabel}>协议 spec JSON</div>
          <Input.TextArea
            rows={8}
            value={form.spec}
            onChange={(e) => setForm((p) => ({ ...p, spec: e.target.value }))}
            className={`mono ${styles.specInput}`}
            placeholder='{"endian":"big","request":[{"name":"addr","offset":0,"length":1,"type":"uint8"}]}'
          />
        </div>
      </Space>
    </Modal>
  );
}
