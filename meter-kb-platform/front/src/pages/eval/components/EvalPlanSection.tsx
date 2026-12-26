import { useState } from 'react';
import { Alert, Button, Form, Input, InputNumber, Modal, Select, Space, Tooltip, message } from 'antd';
import { PlayCircleOutlined, SaveOutlined } from '@ant-design/icons';
import { evalApi } from '../../../api';
import type { ChatMode, EvalGroupPreset, EvalPlan } from '../../../api/types';
import { SectionCard } from '../../../components/ui';
import styles from './EvalPlanSection.module.css';

interface Props {
  /** 业务分组（共享查询） */
  groups: string[];
  /** 分组预设：用途说明 + 用例数（共享查询） */
  presets: EvalGroupPreset[];
  /** 已保存方案（共享查询） */
  plans: EvalPlan[];
  /** 重新拉取已保存方案 */
  onReloadPlans: () => void;
  /** 执行成功后回刷批次列表 */
  onRunCreated: () => Promise<void>;
}

/** 方案设计与执行：配置检索参数、复用已保存方案、按业务分组一键执行 */
export default function EvalPlanSection({
  groups,
  presets,
  plans,
  onReloadPlans,
  onRunCreated,
}: Props) {
  const [form] = Form.useForm();
  const [schemeLoading, setSchemeLoading] = useState(false);
  const [selectedPlanId, setSelectedPlanId] = useState<number | undefined>();
  const [planModalOpen, setPlanModalOpen] = useState(false);
  const [planName, setPlanName] = useState('');
  const [planSaving, setPlanSaving] = useState(false);

  /** 执行评测方案 */
  const handleRun = async (values: { name?: string; mode: ChatMode; k: number; group?: string }) => {
    setSchemeLoading(true);
    try {
      await evalApi.createRun({
        name: values.name,
        mode: values.mode,
        k: values.k,
        group: values.group,
        planId: selectedPlanId,
        planName: selectedPlanId ? undefined : values.name,
      });
      message.success('评测方案已创建，正在后台执行');
      form.resetFields();
      await onRunCreated();
    } finally {
      setSchemeLoading(false);
    }
  };

  /** 选择已保存方案：自动带入模式 / Top-K / 分组 */
  const handleApplyPlan = async (id?: number) => {
    if (!id) {
      setSelectedPlanId(undefined);
      return;
    }
    try {
      const p = await evalApi.planDetail(id);
      setSelectedPlanId(p.id);
      form.setFieldsValue({
        name: p.name,
        mode: p.mode,
        k: p.k,
        group: p.groupName || undefined,
      });
      message.success(`已载入方案「${p.name}」，可直接执行`);
    } catch {
      // 拦截器已提示
    }
  };

  /** 把当前表单参数保存为可复用方案 */
  const handleSavePlan = async () => {
    if (!planName.trim()) {
      message.warning('请填写方案名称');
      return;
    }
    const values = form.getFieldsValue() as { mode?: ChatMode; k?: number; group?: string };
    setPlanSaving(true);
    try {
      await evalApi.createPlan({
        name: planName.trim(),
        mode: values.mode || 'deep',
        k: values.k ?? 5,
        groupName: values.group,
        caseIds: [],
      });
      message.success('方案已保存，可在「已保存方案」中复用');
      setPlanModalOpen(false);
      setPlanName('');
      onReloadPlans();
    } finally {
      setPlanSaving(false);
    }
  };

  /** 删除方案 */
  const handleDeletePlan = async (id: number) => {
    try {
      await evalApi.deletePlan(id);
      if (selectedPlanId === id) setSelectedPlanId(undefined);
      message.success('已删除评测方案');
      onReloadPlans();
    } catch {
      // 拦截器已提示
    }
  };

  return (
    <div className={styles.section}>
      <SectionCard title="评测方案配置" description="设置检索模式与召回参数，执行后可在下方批次列表查看进度">
        <Form
          form={form}
          layout="inline"
          onFinish={(values) => void handleRun(values as { name?: string; mode: ChatMode; k: number; group?: string })}
          initialValues={{ mode: 'deep' as ChatMode, k: 5 }}
        >
          <Form.Item name="name" label="批次名称" tooltip="本次评测批次的名称，仅用于历史对比">
            <Input placeholder="如：召回质量回归 V2" className={styles.nameInput} />
          </Form.Item>
          <Form.Item
            name="mode"
            label="检索模式"
            rules={[{ required: true }]}
            tooltip="fast 仅向量粗召回；deep 混合检索+重排；auto 自动选择"
          >
            <Select
              className={styles.modeSelect}
              options={[
                { value: 'fast', label: 'fast 粗召回' },
                { value: 'deep', label: 'deep 精排' },
                { value: 'auto', label: 'auto 自动' },
              ]}
            />
          </Form.Item>
          <Form.Item name="k" label="召回 Top-K" tooltip="召回文档条数：越大召回越全，但上下文噪声越高">
            <InputNumber min={1} max={20} className={styles.kInput} />
          </Form.Item>
          <Form.Item
            name="group"
            label="用例分组"
            tooltip="按业务场景分组执行，便于定位是哪类问题退化；不选则跑全部启用用例"
          >
            <Select
              allowClear
              placeholder="全部启用用例"
              className={styles.groupSelect}
              options={groups.map((g) => ({ value: g, label: g }))}
            />
          </Form.Item>
          <Form.Item>
            <Button type="primary" htmlType="submit" icon={<PlayCircleOutlined />} loading={schemeLoading}>
              执行评测
            </Button>
          </Form.Item>
        </Form>

        <Space className={styles.planBar} wrap size={[12, 8]}>
          <span className={styles.planLabel}>已保存方案：</span>
          <Select
            className={styles.planSelect}
            allowClear
            placeholder="选择方案，自动带入参数"
            value={selectedPlanId}
            onChange={handleApplyPlan}
            options={plans.map((p) => ({ value: p.id, label: p.name }))}
          />
          <Button
            danger
            disabled={!selectedPlanId}
            onClick={() => selectedPlanId && void handleDeletePlan(selectedPlanId)}
          >
            删除方案
          </Button>
          <Button
            icon={<SaveOutlined />}
            onClick={() => {
              setPlanName(form.getFieldValue('name') || '');
              setPlanModalOpen(true);
            }}
          >
            保存为方案
          </Button>
          <span className={styles.metaText}>
            方案 = 一组可复用的检索参数（模式 / Top-K / 分组），执行时自动关联到批次，便于横向对比。
          </span>
        </Space>
      </SectionCard>

      <SectionCard title="业务分组说明" description="点击即可按该分组执行">
        <Space wrap size={[8, 8]}>
          {presets.length === 0 ? (
            <span className={styles.metaText}>暂无分组预设</span>
          ) : (
            presets.map((p) => (
              <Tooltip key={p.name} title={p.description}>
                <Button onClick={() => form.setFieldValue('group', p.name)}>
                  {p.name} · {p.caseCount} 条
                </Button>
              </Tooltip>
            ))
          )}
        </Space>
        <div className={styles.metaText}>
          分组通过率会汇总到「质量仪表盘」，用于快速定位是哪一类业务问题退化了。
        </div>
      </SectionCard>

      <Modal
        title="保存为评测方案"
        open={planModalOpen}
        onOk={() => void handleSavePlan()}
        onCancel={() => setPlanModalOpen(false)}
        okText="保存"
        cancelText="取消"
        confirmLoading={planSaving}
        destroyOnHidden
      >
        <Form layout="vertical">
          <Form.Item label="方案名称" required>
            <Input
              value={planName}
              onChange={(e) => setPlanName(e.target.value)}
              placeholder="如：召回质量回归基线"
              maxLength={64}
            />
          </Form.Item>
        </Form>
        <Alert
          type="info"
          showIcon
          message="保存后可在「已保存方案」中一键复用；评测批次会自动记录方案名称，便于横向对比不同参数的效果。"
        />
      </Modal>
    </div>
  );
}
