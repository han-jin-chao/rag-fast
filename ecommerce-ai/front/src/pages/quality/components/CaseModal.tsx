import { Form, Input, Modal, Switch } from 'antd';
import type { EvalCenterModel } from './useEvalCenter';
import styles from './CaseModal.module.css';

interface CaseModalProps {
  model: EvalCenterModel;
}

/** 评测用例新建 / 编辑弹窗 */
export default function CaseModal({ model }: CaseModalProps) {
  return (
    <Modal
      title={model.editingCase ? '编辑用例' : '新建用例'}
      open={model.caseModal}
      onCancel={() => model.setCaseModal(false)}
      onOk={() => void model.submitCase()}
      confirmLoading={model.caseSubmitting}
      okText="保存"
      destroyOnHidden
    >
      <Form form={model.caseForm} layout="vertical" preserve={false} className={styles.form}>
        <Form.Item name="groupName" label="分组" rules={[{ required: true, message: '请输入分组' }]}>
          <Input placeholder="用例分组" />
        </Form.Item>
        <Form.Item name="question" label="问题" rules={[{ required: true, message: '请输入问题' }]}>
          <Input.TextArea rows={3} />
        </Form.Item>
        <Form.Item name="expectedAnswer" label="期望答案">
          <Input.TextArea rows={3} />
        </Form.Item>
        <Form.Item name="expectedDocs" label="期望文档">
          <Input placeholder="可多个，逗号分隔" />
        </Form.Item>
        <Form.Item
          name="enabled"
          label="启用"
          valuePropName="checked"
          rules={[{ required: true, message: '请设置启用状态' }]}
        >
          <Switch />
        </Form.Item>
      </Form>
    </Modal>
  );
}
