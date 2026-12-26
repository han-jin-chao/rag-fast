import type { ReactNode } from 'react';
import { Button, Form, Input, Modal, Popconfirm, Select, Space } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { PlusOutlined } from '@ant-design/icons';
import { DataTable, EmptyState, SectionCard, StatusTag } from '../../../components/ui';
import type { McpRegistryItem } from '../../../api/types';
import { AUTH_OPTIONS, TRANSPORT_OPTIONS, authTone, registryStatus } from './mcpMeta';
import type { McpController } from './useMcpController';
import styles from './mcpSections.module.css';

interface RegistrySectionProps {
  controller: McpController;
}

/** 服务注册区块：MCP 服务清单的注册、编辑、删除 */
export default function RegistrySection({ controller }: RegistrySectionProps) {
  const renderActions = (row: McpRegistryItem): ReactNode => (
    <div className={styles.rowActions}>
      <Button type="link" size="small" onClick={() => controller.openEdit(row)}>
        编辑
      </Button>
      <Popconfirm title="确认删除该服务？" onConfirm={() => controller.remove(row)}>
        <Button type="link" size="small" danger>
          删除
        </Button>
      </Popconfirm>
    </div>
  );

  const renderMobileActions = (row: McpRegistryItem): ReactNode => (
    <div className={styles.cardActions}>
      <Button size="middle" onClick={() => controller.openEdit(row)}>
        编辑
      </Button>
      <Popconfirm title="确认删除该服务？" onConfirm={() => controller.remove(row)}>
        <Button size="middle" danger>
          删除
        </Button>
      </Popconfirm>
    </div>
  );

  const columns: ColumnsType<McpRegistryItem> = [
    { title: '服务名', dataIndex: 'serverName', key: 'serverName', width: 150 },
    { title: '显示名', dataIndex: 'displayName', key: 'displayName', width: 150 },
    {
      title: '传输',
      dataIndex: 'transport',
      key: 'transport',
      width: 140,
      render: (value?: string) => <StatusTag tone="info">{value || '-'}</StatusTag>,
    },
    { title: '端点', dataIndex: 'endpoint', key: 'endpoint', ellipsis: true },
    { title: '协议版本', dataIndex: 'protocolVersion', key: 'protocolVersion', width: 110 },
    {
      title: '鉴权',
      dataIndex: 'authType',
      key: 'authType',
      width: 100,
      render: (value?: string) => (
        <StatusTag tone={authTone(value)}>{value || 'none'}</StatusTag>
      ),
    },
    { title: '工具数', dataIndex: 'toolCount', key: 'toolCount', width: 90 },
    {
      title: '状态',
      key: 'status',
      width: 100,
      render: (_, row) => {
        const status = registryStatus(row);
        return <StatusTag tone={status.tone}>{status.text}</StatusTag>;
      },
    },
    { title: '操作', key: 'action', width: 160, render: (_, row) => renderActions(row) },
  ];

  const renderMobileCard = (row: McpRegistryItem): ReactNode => {
    const status = registryStatus(row);
    return (
      <>
        <div className={styles.cardHead}>
          <div>
            <div className={styles.cardTitle}>{row.displayName || row.serverName}</div>
            <div className={styles.cardMeta}>{row.serverName}</div>
          </div>
          <StatusTag tone={status.tone}>{status.text}</StatusTag>
        </div>
        {row.endpoint ? <div className={styles.cardText}>{row.endpoint}</div> : null}
        <div className={styles.cardFields}>
          <div>
            <div className={styles.fieldLabel}>传输</div>
            <div className={styles.fieldValue}>{row.transport || '-'}</div>
          </div>
          <div>
            <div className={styles.fieldLabel}>鉴权</div>
            <div className={styles.fieldValue}>{row.authType || 'none'}</div>
          </div>
          <div>
            <div className={styles.fieldLabel}>协议版本</div>
            <div className={styles.fieldValue}>{row.protocolVersion || '-'}</div>
          </div>
          <div>
            <div className={styles.fieldLabel}>工具数</div>
            <div className={styles.fieldValue}>{row.toolCount ?? '-'}</div>
          </div>
        </div>
      </>
    );
  };

  return (
    <>
      <SectionCard
        title="服务注册"
        description={`已注册 ${controller.rows.length} 个 MCP 服务`}
        extra={
          <Button
            type="primary"
            className={styles.actionBtn}
            icon={<PlusOutlined />}
            onClick={controller.openCreate}
          >
            新增服务
          </Button>
        }
      >
        <DataTable<McpRegistryItem>
          rowKey="id"
          columns={columns}
          dataSource={controller.rows}
          loading={controller.registryLoading}
          pagination={false}
          emptyText={<EmptyState title="暂无注册服务" description="点击右上角「新增服务」接入第一个 MCP 服务" />}
          mobileTitle={(row) => row.displayName || row.serverName}
          renderMobileCard={renderMobileCard}
          mobileActions={renderMobileActions}
        />
      </SectionCard>

      <Modal
        title={controller.editing ? '编辑服务' : '新增服务'}
        open={controller.modalOpen}
        onCancel={() => controller.setModalOpen(false)}
        onOk={() => void controller.submit()}
        okText="保存"
        confirmLoading={controller.submitting}
        destroyOnHidden
      >
        <Form form={controller.form} layout="vertical" preserve={false}>
          <Form.Item
            name="serverName"
            label="服务名"
            rules={[{ required: true, message: '请输入服务名' }]}
          >
            <Input placeholder="如 weather-mcp" />
          </Form.Item>
          <Form.Item name="displayName" label="显示名">
            <Input placeholder="展示名称" />
          </Form.Item>
          <Form.Item name="transport" label="传输" rules={[{ required: true }]}>
            <Select options={TRANSPORT_OPTIONS} />
          </Form.Item>
          <Form.Item name="endpoint" label="端点">
            <Input placeholder="命令或 URL" />
          </Form.Item>
          <Form.Item name="protocolVersion" label="协议版本">
            <Input placeholder="如 2024-11-05" />
          </Form.Item>
          <Form.Item name="authType" label="鉴权" rules={[{ required: true }]}>
            <Select options={AUTH_OPTIONS} />
          </Form.Item>
          <Form.Item name="tools" label="工具">
            <Input.TextArea rows={4} placeholder="逗号分隔，如 search,query" />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}
