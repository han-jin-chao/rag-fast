import { useEffect, useState } from 'react';
import { Alert, Button, Input, Modal, Select, Space, message } from 'antd';
import { RobotOutlined } from '@ant-design/icons';
import { deviceApi } from '../../../api/device';
import type { DeviceChannel, DeviceProtocol, DeviceStep, DeviceTestPlan } from '../../../api/device';
import { unwrapData } from './common';
import styles from './TestPlanTab.module.css';

interface PlanFormModalProps {
  open: boolean;
  /** ai：AI 生成方案；edit：编辑已有方案 */
  mode: 'ai' | 'edit';
  /** 编辑目标；AI 生成时用于继承协议 */
  plan?: DeviceTestPlan;
  protocols: DeviceProtocol[];
  channels: DeviceChannel[];
  onClose: () => void;
  onSaved: () => void;
}

/** 新增 / 编辑 / AI 生成测试方案弹窗 */
export default function PlanFormModal({
  open,
  mode,
  plan,
  protocols,
  channels,
  onClose,
  onSaved,
}: PlanFormModalProps) {
  const [planName, setPlanName] = useState('');
  const [protocolId, setProtocolId] = useState<number | undefined>(undefined);
  const [channelId, setChannelId] = useState<number | undefined>(undefined);
  const [stepsText, setStepsText] = useState('');
  const [advice, setAdvice] = useState('');
  const [saving, setSaving] = useState(false);
  const [aiLoading, setAiLoading] = useState(false);

  useEffect(() => {
    if (!open) return;
    if (mode === 'edit' && plan) {
      setPlanName(plan.name);
      setProtocolId(plan.protocolId);
      setChannelId(plan.channelId);
      setAdvice('');
      try {
        setStepsText(JSON.stringify(JSON.parse(plan.steps || '[]'), null, 2));
      } catch {
        setStepsText(plan.steps || '');
      }
    } else {
      setPlanName('');
      setProtocolId(plan?.protocolId);
      setChannelId(undefined);
      setStepsText('');
      setAdvice('');
    }
  }, [open, mode, plan]);

  /** AI 依据协议生成方案步骤 */
  const handleSuggest = async () => {
    if (!protocolId) {
      message.warning('请选择协议');
      return;
    }
    setAiLoading(true);
    try {
      const res = await unwrapData<{ name: string; steps: DeviceStep[]; advice: string }>(
        deviceApi.suggestPlan(protocolId),
      );
      setPlanName(res.name);
      setStepsText(JSON.stringify(res.steps, null, 2));
      setAdvice(res.advice);
    } catch {
      /* 提示已统一 */
    } finally {
      setAiLoading(false);
    }
  };

  const save = async () => {
    if (!planName.trim()) {
      message.warning('请填写方案名称');
      return;
    }
    let steps: DeviceStep[];
    try {
      steps = JSON.parse(stepsText || '[]') as DeviceStep[];
    } catch {
      message.error('steps JSON 格式错误，请检查后重试');
      return;
    }
    setSaving(true);
    try {
      await deviceApi.savePlan(
        {
          name: planName.trim(),
          protocolId,
          channelId,
          steps: JSON.stringify(steps),
        },
        mode === 'edit' ? plan?.id : undefined,
      );
      message.success('方案已保存');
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
      title={
        mode === 'ai' ? 'AI 生成测试方案' : plan ? '编辑测试方案' : '新增测试方案'
      }
      width={720}
      onCancel={onClose}
      onOk={save}
      okText="保存方案"
      confirmLoading={saving}
      destroyOnHidden
    >
      <Space direction="vertical" size={12} className={styles.modalBody}>
        {mode === 'ai' ? (
          <div>
            <div className={styles.fieldLabel}>选择协议</div>
            <Space className={styles.fullWidth}>
              <Select
                className={styles.flexItem}
                value={protocolId}
                onChange={setProtocolId}
                placeholder="选择协议"
                showSearch
                optionFilterProp="label"
                options={protocols.map((p) => ({ value: p.id, label: p.name }))}
              />
              <Button
                type="primary"
                icon={<RobotOutlined />}
                loading={aiLoading}
                onClick={handleSuggest}
              >
                AI 生成
              </Button>
            </Space>
          </div>
        ) : (
          <div>
            <div className={styles.fieldLabel}>关联协议</div>
            <Select
              className={styles.control}
              allowClear
              value={protocolId}
              onChange={setProtocolId}
              placeholder="选择协议"
              options={protocols.map((p) => ({ value: p.id, label: p.name }))}
            />
          </div>
        )}

        <div>
          <div className={styles.fieldLabel}>方案名称</div>
          <Input
            value={planName}
            onChange={(e) => setPlanName(e.target.value)}
            placeholder="例如：电表参数读取回归"
          />
        </div>
        <div>
          <div className={styles.fieldLabel}>绑定通道（可选）</div>
          <Select
            className={styles.control}
            allowClear
            value={channelId}
            onChange={setChannelId}
            placeholder="默认使用方案绑定的通道"
            options={channels.map((c) => ({ value: c.id, label: `${c.name}（${c.port}）` }))}
          />
        </div>
        {advice ? <Alert type="info" showIcon message="AI 建议" description={advice} /> : null}
        <div>
          <div className={styles.fieldLabel}>步骤（steps JSON）</div>
          <Input.TextArea
            rows={10}
            value={stepsText}
            onChange={(e) => setStepsText(e.target.value)}
            className={`mono ${styles.stepsInput}`}
            placeholder='[{"name":"读取参数","params":{"addr":1},"waitMs":200,"retry":2}]'
          />
        </div>
      </Space>
    </Modal>
  );
}
