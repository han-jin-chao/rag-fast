import { useCallback, useEffect, useState } from 'react';
import {
  Button,
  Card,
  Form,
  Input,
  Modal,
  Popconfirm,
  Space,
  Table,
  message,
} from 'antd';
import { CheckOutlined, CloseOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { auditApi } from '../api';
import type { FileItem } from '../api/types';

/** 审核管理页（仅 ADMIN）：待审核文件列表，通过 / 驳回 */
export default function AuditPage() {
  const [records, setRecords] = useState<FileItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(10);
  const [loading, setLoading] = useState(false);
  // 驳回弹窗状态
  const [rejectTarget, setRejectTarget] = useState<FileItem | null>(null);
  const [rejectForm] = Form.useForm<{ remark: string }>();

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await auditApi.pending({ page, size });
      setRecords(data.records);
      setTotal(data.total);
    } finally {
      setLoading(false);
    }
  }, [page, size]);

  useEffect(() => {
    load();
  }, [load]);

  // 审核通过
  const handleApprove = async (record: FileItem) => {
    await auditApi.audit(record.id, { approved: true });
    message.success(`已通过「${record.fileName}」`);
    load();
  };

  // 提交驳回（需填写原因）
  const handleReject = async () => {
    if (!rejectTarget) return;
    const values = await rejectForm.validateFields();
    await auditApi.audit(rejectTarget.id, {
      approved: false,
      remark: values.remark,
    });
    message.success(`已驳回「${rejectTarget.fileName}」`);
    setRejectTarget(null);
    rejectForm.resetFields();
    load();
  };

  const columns: ColumnsType<FileItem> = [
    { title: '文件名', dataIndex: 'fileName', ellipsis: true },
    {
      title: '大小',
      dataIndex: 'fileSize',
      width: 110,
      render: (value: number) => `${(value / 1024).toFixed(1)} KB`,
    },
    { title: '上传时间', dataIndex: 'createTime', width: 180 },
    {
      title: '操作',
      width: 180,
      render: (_, record) => (
        <Space>
          <Popconfirm
            title="确认通过该文件审核？"
            onConfirm={() => handleApprove(record)}
          >
            <Button type="primary" size="small" icon={<CheckOutlined />}>
              通过
            </Button>
          </Popconfirm>
          <Button
            danger
            size="small"
            icon={<CloseOutlined />}
            onClick={() => setRejectTarget(record)}
          >
            驳回
          </Button>
        </Space>
      ),
    },
  ];

  return (
    <Card title="待审核文件">
      <Table
        rowKey="id"
        loading={loading}
        columns={columns}
        dataSource={records}
        pagination={{
          current: page,
          pageSize: size,
          total,
          showSizeChanger: true,
          showTotal: (t) => `共 ${t} 条`,
          onChange: (p, s) => {
            setPage(p);
            setSize(s);
          },
        }}
      />

      <Modal
        title={`驳回文件：${rejectTarget?.fileName ?? ''}`}
        open={!!rejectTarget}
        onOk={handleReject}
        onCancel={() => {
          setRejectTarget(null);
          rejectForm.resetFields();
        }}
        okText="确认驳回"
        okButtonProps={{ danger: true }}
        destroyOnClose
      >
        <Form form={rejectForm} layout="vertical">
          <Form.Item
            name="remark"
            label="驳回原因"
            rules={[{ required: true, message: '请填写驳回原因' }]}
          >
            <Input.TextArea rows={3} placeholder="请填写驳回原因，将展示给上传者" />
          </Form.Item>
        </Form>
      </Modal>
    </Card>
  );
}