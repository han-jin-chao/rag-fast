import { useState, type ReactNode } from 'react';
import { Button, Form, Input, Modal, Pagination, Select, Spin, Switch, message } from 'antd';
import { KeyOutlined } from '@ant-design/icons';
import { userApi } from '../../api';
import type { UserItem } from '../../api/types';
import { useAsync } from '../../lib/useAsync';
import { formatDateTime } from '../../lib/format';
import { EmptyState, PageContainer, StatusTag } from '../../components/ui';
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

/** 用户管理移动端（仅 ADMIN）：卡片列表 + 搜索 + 角色/部门/启停/重置密码 */
export default function UsersMobile() {
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(10);
  const [keyword, setKeyword] = useState('');
  const [keywordInput, setKeywordInput] = useState('');
  const [departmentTarget, setDepartmentTarget] = useState<UserItem | null>(null);
  const [department, setDepartment] = useState('');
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

  const handleStatusChange = async (record: UserItem, checked: boolean) => {
    await userApi.updateStatus(record.id, checked ? 1 : 0);
    message.success(checked ? '已启用' : '已禁用');
    void run();
  };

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

  const handleResetPassword = async () => {
    if (!passwordTarget) return;
    const values = await passwordForm.validateFields();
    await userApi.resetPassword(passwordTarget.id, values.password);
    message.success(`已重置「${passwordTarget.username}」的密码`);
    setPasswordTarget(null);
    passwordForm.resetFields();
  };

  return (
    <PageContainer title="用户管理" description={`共 ${total} 个用户`}>
      <div className={styles.page}>
        <div className={styles.searchWrap}>
          <Input.Search
            placeholder="搜索用户名 / 昵称"
            allowClear
            value={keywordInput}
            onChange={(e) => setKeywordInput(e.target.value)}
            onSearch={onSearch}
          />
        </div>

        {loading ? (
          <div className={styles.loadingWrap}>
            <Spin />
          </div>
        ) : records.length === 0 ? (
          <EmptyState title="暂无用户" description="换个关键词试试，或确认后端数据是否就绪。" />
        ) : (
          <div className={styles.cardList}>
            {records.map((record) => (
              <div className={styles.card} key={record.id}>
                <div className={styles.cardHeader}>
                  <span className={styles.userName}>{record.username}</span>
                  {roleTag(record.role)}
                </div>

                <div className={styles.cardFields}>
                  <div>
                    <div className={styles.fieldLabel}>昵称</div>
                    <div className={styles.fieldValue}>{record.nickname || '-'}</div>
                  </div>
                  <div>
                    <div className={styles.fieldLabel}>部门</div>
                    <div className={styles.fieldValue}>
                      <Button
                        type="link"
                        size="small"
                        className={styles.linkBtn}
                        onClick={() => openDepartment(record)}
                      >
                        {record.department || '未设置'}
                      </Button>
                    </div>
                  </div>
                  <div>
                    <div className={styles.fieldLabel}>创建时间</div>
                    <div className={styles.fieldValue}>{formatDateTime(record.createTime)}</div>
                  </div>
                </div>

                <div className={styles.cardActions}>
                  <div className={styles.actionRow}>
                    <span className={styles.actionLabel}>角色</span>
                    <Select
                      className={styles.actionControl}
                      value={record.role}
                      options={ROLE_OPTIONS}
                      onChange={(value: Role) => handleRoleChange(record, value)}
                    />
                  </div>
                  <div className={styles.actionRow}>
                    <span className={styles.actionLabel}>状态</span>
                    <Switch
                      checked={record.status === 1}
                      checkedChildren="启用"
                      unCheckedChildren="禁用"
                      onChange={(checked) => handleStatusChange(record, checked)}
                    />
                  </div>
                  <Button
                    block
                    className={styles.touchBtn}
                    icon={<KeyOutlined />}
                    onClick={() => setPasswordTarget(record)}
                  >
                    重置密码
                  </Button>
                </div>
              </div>
            ))}
          </div>
        )}

        {total > size && (
          <div className={styles.pager}>
            <Pagination
              current={page}
              pageSize={size}
              total={total}
              showSizeChanger
              showTotal={(t) => `共 ${t} 条`}
              onChange={(p, s) => {
                setPage(p);
                setSize(s);
              }}
            />
          </div>
        )}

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
