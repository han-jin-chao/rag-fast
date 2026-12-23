import { useEffect, useState } from 'react';
import {
  Button,
  Card,
  Empty,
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
import type { ColumnsType } from 'antd/es/table';
import { userApi } from '../api';
import { useAuth } from '../context/AuthContext';
import type { UserInfo } from '../api/types';

const ROLE_OPTIONS = [
  { label: '普通用户', value: 'USER' },
  { label: '管理员', value: 'ADMIN' },
  { label: '审核员', value: 'REVIEWER' },
];

const ROLE_COLOR: Record<string, string> = {
  ADMIN: 'gold',
  REVIEWER: 'purple',
  USER: 'blue',
};

/** 用户管理（ADMIN）：用户列表 / 状态 / 角色 / 部门 / 密码 */
export default function Users() {
  const { user: me } = useAuth();
  const [rows, setRows] = useState<UserInfo[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [keyword, setKeyword] = useState('');
  const [loading, setLoading] = useState(false);
  const [modal, setModal] = useState<'department' | 'password' | null>(null);
  const [current, setCurrent] = useState<UserInfo | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [form] = Form.useForm<{ department?: string; password?: string }>();

  const load = async (p = 1) => {
    setLoading(true);
    try {
      const data = await userApi.list({ page: p, size: 10, keyword: keyword || undefined });
      setRows(data.records);
      setTotal(data.total);
      setPage(p);
    } catch {
      // 拦截器已提示
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load(1);
  }, []);

  const toggleStatus = async (r: UserInfo, status: number) => {
    await userApi.setStatus(r.id, status);
    message.success(status === 1 ? '已启用' : '已停用');
    load(page);
  };

  const changeRole = async (r: UserInfo, role: string) => {
    await userApi.setRole(r.id, role);
    message.success('角色已更新');
    load(page);
  };

  const openModal = (r: UserInfo, type: 'department' | 'password') => {
    setCurrent(r);
    form.resetFields();
    if (type === 'department') form.setFieldsValue({ department: r.department ?? '' });
    setModal(type);
  };

  const submitModal = async () => {
    if (!current) return;
    const values = await form.validateFields();
    setSubmitting(true);
    try {
      if (modal === 'department') {
        await userApi.setDepartment(current.id, values.department ?? '');
        message.success('部门已更新');
      } else {
        await userApi.setPassword(current.id, values.password ?? '');
        message.success('密码已重置');
      }
      setModal(null);
      load(page);
    } catch {
      // 校验或请求失败
    } finally {
      setSubmitting(false);
    }
  };

  const columns: ColumnsType<UserInfo> = [
    { title: 'ID', dataIndex: 'id', key: 'id', width: 80 },
    { title: '用户名', dataIndex: 'username', key: 'username', width: 140 },
    { title: '昵称', dataIndex: 'nickname', key: 'nickname', width: 140 },
    {
      title: '角色',
      dataIndex: 'role',
      key: 'role',
      width: 140,
      render: (role: UserInfo['role'], r) => (
        <Select
          value={role}
          options={ROLE_OPTIONS}
          style={{ width: 120 }}
          disabled={r.id === me?.id}
          onChange={(v) => changeRole(r, v)}
        />
      ),
    },
    {
      title: '部门',
      dataIndex: 'department',
      key: 'department',
      width: 160,
      render: (v: string, r) => (
        <Space size={4}>
          <span>{v || '-'}</span>
          <Button type="link" size="small" onClick={() => openModal(r, 'department')}>
            修改
          </Button>
        </Space>
      ),
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 110,
      render: (v: number, r) => (
        <Space size={6}>
          <Switch
            size="small"
            checked={v === 1}
            disabled={r.id === me?.id}
            onChange={(c) => toggleStatus(r, c ? 1 : 0)}
          />
          <Tag color={v === 1 ? 'green' : 'red'}>{v === 1 ? '启用' : '停用'}</Tag>
        </Space>
      ),
    },
    { title: '创建时间', dataIndex: 'createTime', key: 'createTime', width: 170 },
    {
      title: '操作',
      key: 'action',
      width: 150,
      render: (_, r) => (
        <Button type="link" size="small" onClick={() => openModal(r, 'password')}>
          重置密码
        </Button>
      ),
    },
  ];

  return (
    <div>
      <div style={{ marginBottom: 12 }}>
        <span className="page-hero-title">用户管理</span>
      </div>
      <Card className="enterprise-card">
        <Space style={{ marginBottom: 12 }}>
          <Input.Search
            allowClear
            placeholder="搜索用户名 / 昵称"
            value={keyword}
            onChange={(e) => setKeyword(e.target.value)}
            onSearch={() => load(1)}
            style={{ width: 280 }}
          />
        </Space>
        <Table<UserInfo>
          rowKey="id"
          loading={loading}
          dataSource={rows}
          columns={columns}
          pagination={{
            current: page,
            pageSize: 10,
            total,
            showTotal: (t) => `共 ${t} 个用户`,
            onChange: (p) => load(p),
          }}
          locale={{ emptyText: <Empty description="暂无用户" /> }}
        />
      </Card>

      <Modal
        title={modal === 'password' ? '重置密码' : '修改部门'}
        open={modal !== null}
        onCancel={() => setModal(null)}
        onOk={submitModal}
        confirmLoading={submitting}
        destroyOnClose
      >
        <Form form={form} layout="vertical">
          {modal === 'department' ? (
            <Form.Item
              name="department"
              label="部门"
              rules={[{ required: true, message: '请输入部门' }]}
            >
              <Input placeholder="部门名称" />
            </Form.Item>
          ) : (
            <Form.Item
              name="password"
              label="新密码"
              rules={[
                { required: true, message: '请输入新密码' },
                { min: 6, message: '密码至少 6 位' },
              ]}
            >
              <Input.Password placeholder="新密码" />
            </Form.Item>
          )}
        </Form>
      </Modal>
    </div>
  );
}
