import { useEffect, useState } from 'react';
import { Button, Form, Input, Modal, Pagination, Select, Switch, message } from 'antd';
import { userApi } from '../../api';
import type { UserInfo } from '../../api/types';
import { useAuth } from '../../context/AuthContext';
import { formatDateTime } from '../../lib/format';
import { EmptyState, FilterBar, PageContainer, StatusTag } from '../../components/ui';
import styles from './UsersMobile.module.css';

/** 角色可选项（与后端 UserRole 契约一致） */
const ROLE_OPTIONS = [
  { label: '普通用户', value: 'USER' },
  { label: '管理员', value: 'ADMIN' },
  { label: '审核员', value: 'REVIEWER' },
];

const PAGE_SIZE = 10;

/** 用户管理（移动端，ADMIN）：卡片化列表，操作收进卡片底部，触控目标 ≥44px */
export default function UsersMobile() {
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

  return (
    <PageContainer title="用户管理" description="平台账号的检索、角色与部门调整、启停控制与密码重置。">
      <div className={styles.filterWrap}>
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

      {loading && rows.length === 0 ? <div className={styles.hint}>加载中…</div> : null}

      {!loading && rows.length === 0 ? (
        <EmptyState title="暂无用户" description="暂无符合条件的平台账号。" />
      ) : null}

      <div className={styles.list}>
        {rows.map((r) => (
          <article key={r.id} className={styles.card}>
            <div className={styles.cardHead}>
              <span className={styles.avatar}>{(r.nickname || r.username || '?').slice(0, 1)}</span>
              <div className={styles.cardTitleWrap}>
                <div className={styles.cardTitle}>{r.nickname || r.username}</div>
                <div className={styles.cardSub}>
                  @{r.username} · ID {r.id}
                </div>
              </div>
            </div>

            <div className={styles.rows}>
              <div className={styles.row}>
                <span className={styles.rowLabel}>角色</span>
                <Select
                  value={r.role}
                  options={ROLE_OPTIONS}
                  className={styles.roleSelect}
                  disabled={r.id === me?.id}
                  onChange={(v: string) => changeRole(r, v)}
                  aria-label="修改角色"
                />
              </div>
              <div className={styles.row}>
                <span className={styles.rowLabel}>部门</span>
                <span className={r.department ? styles.rowValue : `${styles.rowValue} ${styles.muted}`}>
                  {r.department || '未分配'}
                </span>
              </div>
              <div className={styles.row}>
                <span className={styles.rowLabel}>状态</span>
                <span className={styles.statusWrap}>
                  <Switch
                    size="small"
                    checked={r.status === 1}
                    disabled={r.id === me?.id}
                    onChange={(c: boolean) => toggleStatus(r, c ? 1 : 0)}
                    aria-label="切换启停状态"
                  />
                  <StatusTag tone={r.status === 1 ? 'success' : 'error'}>
                    {r.status === 1 ? '启用' : '停用'}
                  </StatusTag>
                </span>
              </div>
              <div className={styles.row}>
                <span className={styles.rowLabel}>创建时间</span>
                <span className={styles.rowValue}>{formatDateTime(r.createTime)}</span>
              </div>
            </div>

            <div className={styles.actions}>
              <Button onClick={() => openModal(r, 'department')}>修改部门</Button>
              <Button onClick={() => openModal(r, 'password')}>重置密码</Button>
            </div>
          </article>
        ))}
      </div>

      {total > PAGE_SIZE ? (
        <Pagination
          className={styles.pager}
          current={page}
          pageSize={PAGE_SIZE}
          total={total}
          onChange={(p: number) => load(p)}
          showTotal={(t: number) => `共 ${t} 个用户`}
          showSizeChanger={false}
          showLessItems
        />
      ) : null}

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
