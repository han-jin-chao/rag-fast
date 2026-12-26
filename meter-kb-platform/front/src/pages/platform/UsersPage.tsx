import { useState, type ReactNode } from 'react';
import { Button, Form, Input, Modal, Select, Switch, message } from 'antd';
import { KeyOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { userApi } from '../../api';
import type { UserItem } from '../../api/types';
import { useAsync } from '../../lib/useAsync';
import { formatDateTime } from '../../lib/format';
import { DataTable, FilterBar, PageContainer, SectionCard, StatusTag } from '../../components/ui';
import styles from './Users.module.css';

type Role = 'USER' | 'ADMIN' | 'REVIEWER';

/** 角色 → 语义色标签：统一走 StatusTag，页面不自配颜色 */
function roleTag(role: Role) {
  switch (role) {
    case 'ADMIN':
      return <StatusTag tone="warning">管理员</StatusTag>;
    case 'REVIEWER':
      return <StatusTag tone="info">复核员</StatusTag>;
    default:
      return <StatusTag tone="neutral">普通用户</StatusTag>;
  }
}

const ROLE_OPTIONS: Array<{ value: Role; label: ReactNode }> = [
  { value: 'USER', label: roleTag('USER') },
  { value: 'REVIEWER', label: roleTag('REVIEWER') },
  { value: 'ADMIN', label: roleTag('ADMIN') },
];

/** 用户管理页（仅 ADMIN）：搜索、启用/禁用、角色调整、部门设置、重置密码 */
export default function UsersPage() {
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(10);
  const [keyword, setKeyword] = useState('');
  const [keywordInput, setKeywordInput] = useState('');
  const [departmentTarget, setDepartmentTarget] = useState<UserItem | null>(null);
  const [department, setDepartment] = useState('');
  // 重置密码弹窗状态
  const [passwordTarget, setPasswordTarget] = useState<UserItem | null>(null);
  const [passwordForm] = Form.useForm<{ password: string }>();

  const { data, loading, run } = useAsync(
    () => userApi.list({ page, size, keyword: keyword || undefined }),
    [page, size, keyword],
  );
  const records = data?.records ?? [];
  const total = data?.total ?? 0;

  const onSearch = () => {
    setKeyword(keywordInput.trim());
    setPage(1);
  };

  const onReset = () => {
    setKeywordInput('');
    setKeyword('');
    setPage(1);
  };

  // 启用 / 禁用
  const handleStatusChange = async (record: UserItem, checked: boolean) => {
    await userApi.updateStatus(record.id, checked ? 1 : 0);
    message.success(checked ? '已启用' : '已禁用');
    void run();
  };

  // 修改角色
  const handleRoleChange = async (record: UserItem, role: Role) => {
    await userApi.updateRole(record.id, role);
    message.success('角色已更新，用户需重新登录');
    void run();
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
    void run();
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
      render: (value: string | undefined, record: UserItem) => (
        <Button
          type="link"
          size="small"
          className={styles.linkBtn}
          onClick={() => openDepartment(record)}
        >
          {value || '未设置'}
        </Button>
      ),
    },
    {
      title: '角色',
      dataIndex: 'role',
      width: 150,
      render: (role: Role, record: UserItem) => (
        <Select
          size="small"
          className={styles.roleSelect}
          value={role}
          onChange={(value: Role) => handleRoleChange(record, value)}
          options={ROLE_OPTIONS}
        />
      ),
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 110,
      render: (status: 0 | 1, record: UserItem) => (
        <Switch
          checked={status === 1}
          checkedChildren="启用"
          unCheckedChildren="禁用"
          onChange={(checked) => handleStatusChange(record, checked)}
        />
      ),
    },
    {
      title: '创建时间',
      dataIndex: 'createTime',
      width: 180,
      render: (value: string) => formatDateTime(value),
    },
    {
      title: '操作',
      width: 130,
      render: (_, record) => (
        <Button
          type="link"
          size="small"
          className={styles.linkBtn}
          icon={<KeyOutlined />}
          onClick={() => setPasswordTarget(record)}
        >
          重置密码
        </Button>
      ),
    },
  ];

  return (
    <PageContainer
      title="用户管理"
      description="搜索用户、调整角色与部门、启用 / 禁用账号、重置密码。"
    >
      <div className={styles.page}>
        <SectionCard title="用户列表" description={`共 ${total} 个用户`}>
          <DataTable<UserItem>
            rowKey="id"
            loading={loading}
            columns={columns}
            dataSource={records}
            toolbar={
              <FilterBar
                renderFields={() => (
                  <Input
                    className={styles.searchInput}
                    placeholder="搜索用户名 / 昵称"
                    allowClear
                    value={keywordInput}
                    onChange={(e) => setKeywordInput(e.target.value)}
                    onPressEnter={onSearch}
                  />
                )}
                onSearch={onSearch}
                onReset={onReset}
              />
            }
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
        </SectionCard>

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
          destroyOnHidden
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
      </div>
    </PageContainer>
  );
}
