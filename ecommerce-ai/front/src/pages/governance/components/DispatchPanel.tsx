import { Alert, Button, Col, Descriptions, Form, Input, Row } from 'antd';
import type { FormInstance } from 'antd';
import type { ClusterDispatchResult } from '../../../api/types';
import type { DispatchForm } from './useAgentCluster';
import styles from './clusterForm.module.css';

interface DispatchPanelProps {
  /** 派发表单实例 */
  form: FormInstance<DispatchForm>;
  /** 派发中 */
  dispatching: boolean;
  /** 最近一次派发结果 */
  result: ClusterDispatchResult | null;
  /** 提交派发 */
  onSubmit: () => void;
}

/** 任务派发：按路由标识把任务派发给匹配的 Agent 节点 */
export default function DispatchPanel({ form, dispatching, result, onSubmit }: DispatchPanelProps) {
  return (
    <>
      <Form form={form} layout="vertical">
        <Row gutter={16}>
          <Col xs={24} md={10}>
            <Form.Item
              name="routeKey"
              label="路由标识"
              rules={[{ required: true, message: '请输入路由标识' }]}
            >
              <Input placeholder="如 support" />
            </Form.Item>
          </Col>
          <Col xs={24} md={10}>
            <Form.Item name="task" label="任务">
              <Input.TextArea rows={2} placeholder="待派发的任务描述" />
            </Form.Item>
          </Col>
          <Col xs={24} md={4} className={styles.dispatchAction}>
            <Button type="primary" loading={dispatching} onClick={onSubmit}>
              派发
            </Button>
          </Col>
        </Row>
      </Form>

      {result ? (
        <Alert
          type="success"
          showIcon
          message="派发成功"
          description={
            <Descriptions column={2} size="small">
              <Descriptions.Item label="节点编码">{result.nodeCode || '-'}</Descriptions.Item>
              <Descriptions.Item label="节点名称">{result.nodeName || '-'}</Descriptions.Item>
              <Descriptions.Item label="端点">{result.endpoint || '-'}</Descriptions.Item>
              <Descriptions.Item label="策略">{result.strategy || '-'}</Descriptions.Item>
            </Descriptions>
          }
        />
      ) : null}
    </>
  );
}
