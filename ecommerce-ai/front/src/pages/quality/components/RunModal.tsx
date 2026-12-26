import { Form, Input, InputNumber, Modal, Segmented } from 'antd';
import type { EvalCenterModel } from './useEvalCenter';
import styles from './RunModal.module.css';

interface RunModalProps {
  model: EvalCenterModel;
}

/** 发起评测弹窗：批次名称 / 模式 / 召回数量 */
export default function RunModal({ model }: RunModalProps) {
  return (
    <Modal
      title="发起评测"
      open={model.runModal}
      onCancel={() => model.setRunModal(false)}
      onOk={() => void model.submitRun()}
      confirmLoading={model.runSubmitting}
      okText="发起"
      destroyOnHidden
    >
      <Form form={model.runForm} layout="vertical" preserve={false} className={styles.form}>
        <Form.Item name="name" label="批次名称" rules={[{ required: true, message: '请输入批次名称' }]}>
          <Input />
        </Form.Item>
        <Form.Item name="mode" label="模式">
          <Segmented
            className={styles.segmented}
            options={[
              { label: '快速', value: 'fast' },
              { label: '深度', value: 'deep' },
            ]}
          />
        </Form.Item>
        <Form.Item name="k" label="召回数量 k">
          <InputNumber min={1} max={20} className={styles.block} />
        </Form.Item>
      </Form>
    </Modal>
  );
}
