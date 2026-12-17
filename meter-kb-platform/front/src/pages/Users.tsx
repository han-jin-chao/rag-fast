import { useCallback, useEffect, useState } from 'react';
import {
  Button,
  Card,
  Form,
  Input,
  Modal,
  Select,
  Space,
  Switch,
  Table,
  Tag,
  message,
} from 'antd';
import { KeyOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { userApi } from '../api';
import type { UserItem } from '../api/types';

/** 用户管理页（仅 ADMIN）：搜索、启用/禁用、角色调整、重置密码 */
export default function UsersPage() {
  const [records, setRecords] = useState<UserItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(10);
  const [keyword, setKeyword] = useState('');
  const [loading, setLoading] = useState(false);
  const [departmentTarget, setDepartmentTarget] = useState<UserItem | null>(null);
  const [department, setDepartment] = useState('');
  // 重置密码弹窗状态
  const [passwordTarget, setPasswordTarget] = useState<UserItem | null>(null);
  const [passwordForm] = Form.useForm<{ password: string }>();

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await userApi.list({ page, size, keyword: keyword || undefined });
      setRecords(data.records);
      setTotal(data.total);
    } finally {
      setLoading(false);
    }
  }, [page, size, keyword]);

  useEffect(() => {
    load();
  }, [load]);

  // 启用 / 禁用
  const handleStatusChange = async (record: UserItem, checked: boolean) => {
    await userApi.updateStatus(record.id, checked ? 1 : 0);
    message.success(checked ? '已启用' : '已禁用');
    load();
  };

  // 修改角色
  const handleRoleChange = async (record: UserItem, role: 'USER' | 'ADMIN' | 'REVIEWER') => {
    await userApi.updateRole(record.id, role);
    message.success('角色已更新，用户需重新登录');
    load();
  };

  const openDepartment = (record: UserItem) => {
    setDepartmentTarget(record);
    setDepartment(record.department || '');
  };

  const saveDepartment = async () => {
    if (!departmentTarget) return;
    await userApi.updateDepartment(departmentTarget.id, department.trim());
    message.success('部门已更新');
    setDepartmentTarget(null);
    load();
  };

  // 提交重置密码
  const handleResetPassword = async () => {
    if (!passwordTarget) return;
    const values = await passwordForm.validateFields();
    await userApi.resetPassword(passwordTarget.id, values.password);
    message.success(`已重置「${passwordTarget.username}」的密码`);
    setPasswordTarget(null);
    passwordForm.resetFields();
  };

  const columns: ColumnsType<UserItem> = [
    { title: '用户名', dataIndex: 'username' },
    { title: '昵称', dataIndex: 'nickname' },
    {
      title: '部门',
      dataIndex: 'department',
      width: 130,
      render: (value?: string, record?: UserItem) => (
        <Button type="link" size="small" style={{ padding: 0 }} onClick={() => record && openDepartment(record)}>
          {value || '未设置'}
        </Button>
      ),
    },
    {
      title: '角色',
      dataIndex: 'role',
      width: 140,
      render: (role: 'USER' | 'ADMIN' | 'REVIEWER', record) => (
        <Select
          size="small"
          style={{ width: 110 }}
          value={role}
          onChange={(value) => handleRoleChange(record, value)}
          options={[
            { value: 'USER', label: <Tag>普通用户</Tag> },
            { value: 'REVIEWER', label: <Tag color="blue">复核员</Tag> },
            { value: 'ADMIN', label: <Tag color="gold">管理员</Tag> },
          ]}
        />
      ),
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 110,
      render: (status: 0 | 1, record) => (
        <Switch
          checked={status === 1}
          checkedChildren="启用"
          unCheckedChildren="禁用"
          onChange={(checked) => handleStatusChange(record, checked)}
        />
      ),
    },
    { title: '创建时间', dataIndex: 'createTime', width: 180 },
    {
      title: '操作',
      width: 130,
      render: (_, record) => (
        <Button
          type="link"
          size="small"
          icon={<KeyOutlined />}
          onClick={() => setPasswordTarget(record)}
        >
          重置密码
        </Button>
      ),
    },
  ];

  return (
    <Card
      title="用户管理"
      extra={
        <Space>
          <Input.Search
            placeholder="搜索用户名 / 昵称"
            allowClear
            style={{ width: 260 }}
            onSearch={(value) => {
              setKeyword(value.trim());
              setPage(1);
            }}
          />
        </Space>
      }
    >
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
        title={`设置部门：${departmentTarget?.username ?? ''}`}
        open={!!departmentTarget}
        onOk={saveDepartment}
        onCancel={() => setDepartmentTarget(null)}
        okText="保存"
      >
        <Input
          placeholder="如：研发中心、计量部、营销部；留空表示不限制部门授权"
          value={department}
          maxLength={50}
          onChange={(e) => setDepartment(e.target.value)}
        />
      </Modal>

      <Modal
        title={`重置密码：${passwordTarget?.username ?? ''}`}
        open={!!passwordTarget}
        onOk={handleResetPassword}
        onCancel={() => {
          setPasswordTarget(null);
          passwordForm.resetFields();
        }}
        okText="确认重置"
        destroyOnClose
      >
        <Form form={passwordForm} layout="vertical">
          <Form.Item
            name="password"
            label="新密码"
            rules={[
              { required: true, message: '请输入新密码' },
              { min: 6, message: '密码至少 6 位' },
            ]}
          >
            <Input.Password placeholder="请输入新密码" />
          </Form.Item>
        </Form>
      </Modal>
    </Card>
  );
}