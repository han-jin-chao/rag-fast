import { Form, Input, Modal, Select } from 'antd';
import type { FormInstance } from 'antd';
import type { ClusterRoute } from '../../../api/types';
import { STRATEGY_OPTIONS } from './clusterMeta';
import type { RouteForm } from './clusterMeta';

interface RouteFormModalProps {
  /** 是否打开 */
  open: boolean;
  /** 当前编辑的路由，null 表示新增 */
  editing: ClusterRoute | null;
  /** 提交中 */
  submitting: boolean;
  /** 表单实例 */
  form: FormInstance<RouteForm>;
  /** 确认提交 */
  onSubmit: () => void;
  /** 关闭 */
  onClose: () => void;
}

/** 新增 / 编辑路由弹窗 */
export default function RouteFormModal({
  open,
  editing,
  submitting,
  form,
  onSubmit,
  onClose,
}: RouteFormModalProps) {
  return (
    <Modal
      title={editing ? '编辑路由' : '新增路由'}
      open={open}
      onCancel={onClose}
      onOk={onSubmit}
      confirmLoading={submitting}
      destroyOnClose
    >
      <Form form={form} layout="vertical">
        <Form.Item
          name="routeKey"
          label="路由标识"
          rules={[{ required: true, message: '请输入路由标识' }]}
        >
          <Input placeholder="如 support" />
        </Form.Item>
        <Form.Item name="strategy" label="策略" rules={[{ required: true }]}>
          <Select options={STRATEGY_OPTIONS} />
        </Form.Item>
        <Form.Item name="fallbackRole" label="回退角色">
          <Input placeholder="如 default" />
        </Form.Item>
      </Form>
    </Modal>
  );
}
