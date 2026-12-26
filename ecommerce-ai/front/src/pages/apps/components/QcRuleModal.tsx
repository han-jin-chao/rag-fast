import { Form, Input, InputNumber, Modal, Select } from 'antd';
import type { FormInstance } from 'antd';
import type { CsQcRule } from '../../../api/types';
import styles from './csPanels.module.css';

export type QcRuleForm = {
  name: string;
  ruleType?: string;
  keywords?: string;
  score?: number;
  enabled?: number;
};

interface QcRuleModalProps {
  open: boolean;
  editing: CsQcRule | null;
  submitting: boolean;
  form: FormInstance<QcRuleForm>;
  onCancel: () => void;
  onOk: () => void;
}

/** 质检规则新建 / 编辑弹窗（从主页面拆出，避免主页面超过 400 行） */
export default function QcRuleModal({
  open,
  editing,
  submitting,
  form,
  onCancel,
  onOk,
}: QcRuleModalProps) {
  return (
    <Modal
      title={editing ? '编辑质检规则' : '新建质检规则'}
      open={open}
      onCancel={onCancel}
      onOk={onOk}
      confirmLoading={submitting}
      destroyOnHidden
    >
      <Form form={form} layout="vertical">
        <Form.Item name="name" label="名称" rules={[{ required: true, message: '请输入规则名称' }]}>
          <Input placeholder="规则名称" />
        </Form.Item>
        <Form.Item name="ruleType" label="类型">
          <Input placeholder="规则类型" />
        </Form.Item>
        <Form.Item name="keywords" label="关键词">
          <Input placeholder="多个关键词用逗号分隔" />
        </Form.Item>
        <Form.Item name="score" label="扣分">
          <InputNumber placeholder="命中扣分" className={styles.full} />
        </Form.Item>
        <Form.Item name="enabled" label="启用">
          <Select
            options={[
              { label: '启用', value: 1 },
              { label: '停用', value: 0 },
            ]}
          />
        </Form.Item>
      </Form>
    </Modal>
  );
}
