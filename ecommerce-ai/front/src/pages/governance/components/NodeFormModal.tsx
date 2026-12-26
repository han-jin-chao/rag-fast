import { Form, Input, InputNumber, Modal } from 'antd';
import type { FormInstance } from 'antd';
import type { ClusterNode } from '../../../api/types';
import type { NodeForm } from './clusterMeta';
import styles from './clusterForm.module.css';

interface NodeFormModalProps {
  /** 是否打开 */
  open: boolean;
  /** 当前编辑的节点，null 表示新增 */
  editing: ClusterNode | null;
  /** 提交中 */
  submitting: boolean;
  /** 表单实例（由控制器统一持有，保证默认值逻辑与原页面一致） */
  form: FormInstance<NodeForm>;
  /** 确认提交 */
  onSubmit: () => void;
  /** 关闭 */
  onClose: () => void;
}

/** 新增 / 编辑节点弹窗 */
export default function NodeFormModal({
  open,
  editing,
  submitting,
  form,
  onSubmit,
  onClose,
}: NodeFormModalProps) {
  return (
    <Modal
      title={editing ? '编辑节点' : '新增节点'}
      open={open}
      onCancel={onClose}
      onOk={onSubmit}
      confirmLoading={submitting}
      destroyOnClose
    >
      <Form form={form} layout="vertical">
        <Form.Item
          name="nodeCode"
          label="节点编码"
          rules={[{ required: true, message: '请输入节点编码' }]}
        >
          <Input placeholder="如 node-01" />
        </Form.Item>
        <Form.Item name="nodeName" label="名称">
          <Input placeholder="展示名称" />
        </Form.Item>
        <Form.Item name="agentRole" label="角色">
          <Input placeholder="如 support / sales" />
        </Form.Item>
        <Form.Item name="endpoint" label="端点">
          <Input placeholder="http://host:port" />
        </Form.Item>
        <Form.Item name="version" label="版本">
          <Input placeholder="如 v1.0.0" />
        </Form.Item>
        <Form.Item name="weight" label="权重">
          <InputNumber min={0} className={styles.fullWidth} />
        </Form.Item>
      </Form>
    </Modal>
  );
}
