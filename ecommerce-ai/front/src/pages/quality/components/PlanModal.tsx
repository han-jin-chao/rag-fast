import { Form, Input, Modal, Select } from 'antd';
import type { EvalCenterModel } from './useEvalCenter';
import styles from './PlanModal.module.css';

interface PlanModalProps {
  model: EvalCenterModel;
}

/** 评测方案新建 / 编辑弹窗 */
export default function PlanModal({ model }: PlanModalProps) {
  return (
    <Modal
      title={model.editingPlan ? '编辑方案' : '新建方案'}
      open={model.planModal}
      onCancel={() => model.setPlanModal(false)}
      onOk={() => void model.submitPlan()}
      confirmLoading={model.planSubmitting}
      okText="保存"
      destroyOnHidden
    >
      <Form form={model.planForm} layout="vertical" preserve={false} className={styles.form}>
        <Form.Item name="name" label="方案名" rules={[{ required: true, message: '请输入方案名' }]}>
          <Input />
        </Form.Item>
        <Form.Item name="groupName" label="分组">
          <Select
            allowClear
            options={model.groups.map((group) => ({ label: group, value: group }))}
            placeholder="选择用例分组"
          />
        </Form.Item>
      </Form>
    </Modal>
  );
}
