import { useMemo } from 'react';
import { Outlet, useLocation, useNavigate } from 'react-router-dom';
import { Avatar, Button, Dropdown, Layout, Menu, Space, theme } from 'antd';
import {
  AuditOutlined,
  CommentOutlined,
  DashboardOutlined,
  DatabaseOutlined,
  ExperimentOutlined,
  FileTextOutlined,
  GoldOutlined,
  LogoutOutlined,
  MonitorOutlined,
  ReadOutlined,
  SettingOutlined,
  SafetyCertificateOutlined,
  SearchOutlined,
  TeamOutlined,
  ThunderboltOutlined,
  UserOutlined,
} from '@ant-design/icons';
import { useAuth } from '../context/AuthContext';

const { Header, Sider, Content } = Layout;

/** 全局中后台布局：左侧菜单 + 顶栏 + 内容区 */
export default function AppLayout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const {
    token: { colorBgContainer },
  } = theme.useToken();

  const isAdmin = user?.role === 'ADMIN';

  // 菜单项：审核管理 / 用户管理仅管理员可见
  const menuItems = useMemo(() => {
    const items = [
      { key: '/dashboard', icon: <DashboardOutlined />, label: '仪表盘' },
      { key: '/chat', icon: <CommentOutlined />, label: '智能问答' },
      { key: '/bid-review', icon: <SafetyCertificateOutlined />, label: '投标合规审核' },
      { key: '/skills', icon: <ReadOutlined />, label: '技能中心' },
      { key: '/token', icon: <GoldOutlined />, label: 'Token 中台' },
      { key: '/search', icon: <SearchOutlined />, label: '知识库检索' },
      { key: '/files', icon: <FileTextOutlined />, label: '文件管理' },
      { key: '/eval-dashboard', icon: <DashboardOutlined />, label: '评测中心' },
      { key: '/agents', icon: <TeamOutlined />, label: '多 Agent' },
      { key: '/ops', icon: <MonitorOutlined />, label: '运维监控' },
    ];
    if (isAdmin) {
      items.push(
        { key: '/config', icon: <SettingOutlined />, label: '配置中心' },
        { key: '/kb', icon: <DatabaseOutlined />, label: '知识库管理' },
        { key: '/eval', icon: <ExperimentOutlined />, label: '评测管理' },
        { key: '/audit', icon: <AuditOutlined />, label: '审核管理' },
        { key: '/users', icon: <TeamOutlined />, label: '用户管理' }
      );
    }
    return items;
  }, [isAdmin]);

  const handleLogout = async () => {
    await logout();
    navigate('/login', { replace: true });
  };

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Sider theme="dark" width={220} breakpoint="lg" collapsedWidth={64}>
        <div className="app-logo">
          <ThunderboltOutlined style={{ color: '#fadb14', fontSize: 22 }} />
          <span className="app-logo-text">电表知识库 AI 平台</span>
        </div>
        <Menu
          theme="dark"
          mode="inline"
          selectedKeys={[location.pathname]}
          items={menuItems}
          onClick={({ key }) => navigate(key)}
        />
      </Sider>
      <Layout>
        <Header
          style={{
            background: colorBgContainer,
            padding: '0 24px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'flex-end',
            boxShadow: '0 1px 4px rgba(0,21,41,.08)',
          }}
        >
          <Dropdown
            menu={{
              items: [
                {
                  key: 'logout',
                  icon: <LogoutOutlined />,
                  label: '退出登录',
                  onClick: handleLogout,
                },
              ],
            }}
          >
            <Space style={{ cursor: 'pointer' }}>
              <Avatar size="small" icon={<UserOutlined />} />
              <span>{user?.nickname || user?.username}</span>
            </Space>
          </Dropdown>
          <Button type="link" icon={<LogoutOutlined />} onClick={handleLogout}>
            退出登录
          </Button>
        </Header>
        <Content style={{ margin: 16 }}>
          <Outlet />
        </Content>
      </Layout>
    </Layout>
  );
}