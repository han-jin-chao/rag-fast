import type { ReactNode } from 'react';
import { Button, Form, Input, InputNumber, Modal, Popconfirm, Space, Switch } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { PlusOutlined, ReloadOutlined } from '@ant-design/icons';
import { DataTable, EmptyState, SectionCard, StatusTag } from '../../../components/ui';
import type { AssessRule } from '../../../api/types';
import { enabledTone, pickNumber, redLineTone } from './assessMeta';
import type { AssessController } from './useAssessController';
import styles from './assessSections.module.css';

interface RuleSectionProps {
  controller: AssessController;
}

/** 考核规则区块：规则的新建、编辑、删除与刷新 */
export default function RuleSection({ controller }: RuleSectionProps) {
  const renderActions = (row: AssessRule): ReactNode => (
    <div className={styles.rowActions}>
      <Button type="link" size="small" onClick={() => controller.openRuleEdit(row)}>
        编辑
      </Button>
      <Popconfirm title="确认删除该规则？" onConfirm={() => controller.removeRule(row)}>
        <Button type="link" size="small" danger>
          删除
        </Button>
      </Popconfirm>
    </div>
  );

  const renderMobileActions = (row: AssessRule): ReactNode => (
    <div className={styles.cardActions}>
      <Button size="middle" onClick={() => controller.openRuleEdit(row)}>
        编辑
      </Button>
      <Popconfirm title="确认删除该规则？" onConfirm={() => controller.removeRule(row)}>
        <Button size="middle" danger>
          删除
        </Button>
      </Popconfirm>
    </div>
  );

  const columns: ColumnsType<AssessRule> = [
    { title: '名称', dataIndex: 'name', key: 'name', ellipsis: true },
    { title: '指标', dataIndex: 'metricCode', key: 'metricCode', width: 140 },
    { title: '类型', dataIndex: 'ruleType', key: 'ruleType', width: 110 },
    {
      title: '权重分',
      key: 'weightScore',
      width: 90,
      render: (_, row) => {
        const value = pickNumber(row as Record<string, unknown>, ['weightScore', 'weight', 'score']);
        return value === null ? '-' : value;
      },
    },
    {
      title: '是否红线',
      dataIndex: 'redLine',
      key: 'redLine',
      width: 100,
      render: (value?: number) => (
        <StatusTag tone={redLineTone(value)}>{Number(value) === 1 ? '是' : '否'}</StatusTag>
      ),
    },
    {
      title: '启用',
      dataIndex: 'enabled',
      key: 'enabled',
      width: 90,
      render: (value?: number) => (
        <StatusTag tone={enabledTone(value)}>{Number(value) === 1 ? '启用' : '停用'}</StatusTag>
      ),
    },
    { title: '操作', key: 'action', width: 160, render: (_, row) => renderActions(row) },
  ];

  const renderMobileCard = (row: AssessRule): ReactNode => {
    const weight = pickNumber(row as Record<string, unknown>, ['weightScore', 'weight', 'score']);
    return (
      <>
        <div className={styles.cardHead}>
          <div className={styles.cardTitle}>{row.name}</div>
          <StatusTag tone={enabledTone(row.enabled)}>
            {Number(row.enabled) === 1 ? '启用' : '停用'}
          </StatusTag>
        </div>
        <div className={styles.cardFields}>
          <div>
            <div className={styles.fieldLabel}>指标</div>
            <div className={styles.fieldValue}>{row.metricCode}</div>
          </div>
          <div>
            <div className={styles.fieldLabel}>类型</div>
            <div className={styles.fieldValue}>{row.ruleType || '-'}</div>
          </div>
          <div>
            <div className={styles.fieldLabel}>权重分</div>
            <div className={styles.fieldValue}>{weight ?? '-'}</div>
          </div>
          <div>
            <div className={styles.fieldLabel}>是否红线</div>
            <div className={styles.fieldValue}>{Number(row.redLine) === 1 ? '是' : '否'}</div>
          </div>
        </div>
      </>
    );
  };

  return (
    <>
      <SectionCard
        title="考核规则"
        description="定义指标阈值、权重分与红线规则"
        extra={
          <Space className={styles.toolbar} size={8} wrap>
            <Button icon={<ReloadOutlined />} onClick={() => controller.ruleReload()}>
              刷新
            </Button>
            <Button type="primary" icon={<PlusOutlined />} onClick={controller.openRuleCreate}>
              新建规则
            </Button>
          </Space>
        }
      >
        <DataTable<AssessRule>
          rowKey="id"
          columns={columns}
          dataSource={controller.rules}
          loading={controller.ruleLoading}
          pagination={false}
          emptyText={<EmptyState title="暂无考核规则" description="点击右上角「新建规则」定义考核口径" />}
          mobileTitle={(row) => row.name}
          renderMobileCard={renderMobileCard}
          mobileActions={renderMobileActions}
        />
      </SectionCard>

      <Modal
        title={controller.editingRule ? '编辑考核规则' : '新建考核规则'}
        open={controller.ruleModal}
        onCancel={() => controller.setRuleModal(false)}
        onOk={() => void controller.submitRule()}
        okText="保存"
        destroyOnHidden
      >
        <Form form={controller.ruleForm} layout="vertical" preserve={false}>
          <Form.Item name="name" label="名称" rules={[{ required: true, message: '请输入名称' }]}>
            <Input />
          </Form.Item>
          <Form.Item
            name="metricCode"
            label="指标"
            rules={[{ required: true, message: '请输入指标编码' }]}
          >
            <Input />
          </Form.Item>
          <Form.Item name="ruleType" label="类型">
            <Input placeholder="如：threshold" />
          </Form.Item>
          <Form.Item name="weightScore" label="权重分">
            <InputNumber className={styles.fullWidth} />
          </Form.Item>
          <Form.Item name="configJson" label="配置(JSON)">
            <Input.TextArea rows={4} placeholder='{"min":0,"max":100}' />
          </Form.Item>
          <Form.Item name="redLine" label="是否红线" valuePropName="checked">
            <Switch />
          </Form.Item>
          <Form.Item name="enabled" label="启用" valuePropName="checked">
            <Switch />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}
