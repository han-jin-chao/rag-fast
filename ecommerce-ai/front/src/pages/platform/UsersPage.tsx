import { useEffect, useState } from 'react';
import { Button, Form, Input, Modal, Select, Space, Switch, message } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { userApi } from '../../api';
import type { UserInfo } from '../../api/types';
import { useAuth } from '../../context/AuthContext';
import { formatDateTime } from '../../lib/format';
import {
  DataTable,
  EmptyState,
  FilterBar,
  PageContainer,
  SectionCard,
  StatusTag,
} from '../../components/ui';
import styles from './UsersPage.module.css';

/** 角色可选项（与后端 UserRole 契约一致） */
const ROLE_OPTIONS = [
  { label: '普通用户', value: 'USER' },
  { label: '管理员', value: 'ADMIN' },
  { label: '审核员', value: 'REVIEWER' },
];

const PAGE_SIZE = 10;

/** 用户管理（桌面端，ADMIN）：用户列表 / 搜索分页 / 角色 / 部门 / 启停 / 重置密码 */
export default function UsersPage() {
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

  const load = async (p = 1, kw = keyword) => {
    setLoading(true);
    try {
      const data = await userApi.list({ page: p, size: PAGE_SIZE, keyword: kw || undefined });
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
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const resetFilters = () => {
    setKeyword('');
    load(1, '');
  };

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
    {
      title: 'ID',
      dataIndex: 'id',
      key: 'id',
      width: 80,
      render: (v: number) => <span className="mono">{v}</span>,
    },
    { title: '用户名', dataIndex: 'username', key: 'username', width: 150 },
    {
      title: '昵称',
      dataIndex: 'nickname',
      key: 'nickname',
      width: 150,
      render: (v?: string) => v || <span className={styles.muted}>-</span>,
    },
    {
      title: '角色',
      dataIndex: 'role',
      key: 'role',
      width: 150,
      render: (role: UserInfo['role'], r) => (
        <Select
          value={role}
          options={ROLE_OPTIONS}
          className={styles.roleSelect}
          disabled={r.id === me?.id}
          onChange={(v: string) => changeRole(r, v)}
          aria-label="修改角色"
        />
      ),
    },
    {
      title: '部门',
      dataIndex: 'department',
      key: 'department',
      width: 200,
      render: (v: string | undefined, r) => (
        <Space size={4}>
          <span className={v ? undefined : styles.muted}>{v || '未分配'}</span>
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
      width: 150,
      render: (v: number | undefined, r) => (
        <Space size={8}>
          <Switch
            size="small"
            checked={v === 1}
            disabled={r.id === me?.id}
            onChange={(c: boolean) => toggleStatus(r, c ? 1 : 0)}
            aria-label="切换启停状态"
          />
          <StatusTag tone={v === 1 ? 'success' : 'error'}>{v === 1 ? '启用' : '停用'}</StatusTag>
        </Space>
      ),
    },
    {
      title: '创建时间',
      dataIndex: 'createTime',
      key: 'createTime',
      width: 170,
      render: (v?: string) => formatDateTime(v),
    },
    {
      title: '操作',
      key: 'action',
      width: 130,
      render: (_, r) => (
        <Button type="link" size="small" onClick={() => openModal(r, 'password')}>
          重置密码
        </Button>
      ),
    },
  ];

  return (
    <PageContainer title="用户管理" description="平台账号的检索、角色与部门调整、启停控制与密码重置。">
      <SectionCard flush>
        <div className={styles.toolbar}>
          <FilterBar
            renderFields={() => (
              <Input
                allowClear
                placeholder="搜索用户名 / 昵称"
                value={keyword}
                onChange={(e) => setKeyword(e.target.value)}
                onPressEnter={() => load(1)}
                className={styles.filterInput}
                aria-label="搜索关键词"
              />
            )}
            onSearch={() => load(1)}
            onReset={resetFilters}
          />
        </div>
        <DataTable<UserInfo>
          columns={columns}
          dataSource={rows}
          rowKey="id"
          loading={loading}
          pagination={{
            current: page,
            pageSize: PAGE_SIZE,
            total,
            showTotal: (t: number) => `共 ${t} 个用户`,
            onChange: (p: number) => load(p),
          }}
          emptyText={<EmptyState title="暂无用户" description="暂无符合条件的平台账号。" />}
        />
      </SectionCard>

      <Modal
        title={modal === 'password' ? '重置密码' : '修改部门'}
        open={modal !== null}
        onCancel={() => setModal(null)}
        onOk={submitModal}
        confirmLoading={submitting}
        destroyOnHidden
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
    </PageContainer>
  );
}
