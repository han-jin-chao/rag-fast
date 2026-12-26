import { useMemo } from 'react';
import { Outlet, useLocation, useNavigate } from 'react-router-dom';
import { Avatar, Button, Dropdown, Layout, Menu, Space, theme } from 'antd';
import type { MenuProps } from 'antd';
import {
  AppstoreOutlined,
  AuditOutlined,
  CloudOutlined,
  CommentOutlined,
  DashboardOutlined,
  DatabaseOutlined,
  ExperimentOutlined,
  GoldOutlined,
  HistoryOutlined,
  InteractionOutlined,
  LogoutOutlined,
  MonitorOutlined,
  NodeIndexOutlined,
  ReadOutlined,
  RocketOutlined,
  SafetyCertificateOutlined,
  SafetyOutlined,
  ScanOutlined,
  SearchOutlined,
  SettingOutlined,
  SyncOutlined,
  TeamOutlined,
  ThunderboltOutlined,
  UserOutlined,
} from '@ant-design/icons';
import { useAuth } from '../context/AuthContext';
import NotificationBell from './NotificationBell';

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

  // 企业级分组菜单：平台管理/评测管理仅管理员可见
  const menuItems = useMemo(() => {
    const items: MenuProps['items'] = [
      { key: '/dashboard', icon: <DashboardOutlined />, label: '仪表盘' },
      {
        key: 'app',
        icon: <AppstoreOutlined />,
        label: '智能应用',
        children: [
          { key: '/chat', icon: <CommentOutlined />, label: '智能问答' },
          { key: '/search', icon: <SearchOutlined />, label: '知识库检索' },
          { key: '/bid-review', icon: <SafetyCertificateOutlined />, label: '投标合规审核' },
          { key: '/agents', icon: <TeamOutlined />, label: '多 Agent 协作' },
          { key: '/skills', icon: <ReadOutlined />, label: '技能中心' },
          { key: '/device', icon: <InteractionOutlined />, label: '设备通讯工作台' },
          { key: '/integrations', icon: <CloudOutlined />, label: 'SaaS 集成' },
        ],
      },
      {
        key: 'knowledge',
        icon: <DatabaseOutlined />,
        label: '知识与数据',
        children: [
          { key: '/kb', icon: <DatabaseOutlined />, label: '知识库' },
          { key: '/version', icon: <HistoryOutlined />, label: '索引版本' },
        ],
      },
      ...(isAdmin
        ? [
            {
              key: 'eval',
              icon: <ExperimentOutlined />,
              label: '评测与质控',
              children: [
                { key: '/eval-dashboard', icon: <DashboardOutlined />, label: '评测中心' },
                { key: '/benchmark', icon: <ThunderboltOutlined />, label: '压测看板' },
                { key: '/quality', icon: <SafetyCertificateOutlined />, label: '质量门禁' },
                { key: '/harness', icon: <RocketOutlined />, label: '评测 Harness' },
                { key: '/trace', icon: <NodeIndexOutlined />, label: 'Agent 轨迹' },
                { key: '/guard', icon: <SafetyOutlined />, label: '越权防护' },
                { key: '/loop-guard', icon: <SyncOutlined />, label: '循环防护' },
                { key: '/rag-guard', icon: <ScanOutlined />, label: 'RAG 质检' },
              ],
            },
          ]
        : []),
      {
        key: 'token',
        icon: <GoldOutlined />,
        label: 'Token 与配额',
        children: [{ key: '/token', icon: <GoldOutlined />, label: 'Token 中台' }],
      },
      ...(isAdmin
        ? [
            {
              key: 'platform',
              icon: <SettingOutlined />,
              label: '平台管理',
              children: [
                { key: '/config', icon: <SettingOutlined />, label: '配置中心' },
                { key: '/audit', icon: <AuditOutlined />, label: '审核管理' },
                { key: '/users', icon: <TeamOutlined />, label: '用户管理' },
              ],
            },
          ]
        : []),
      { key: '/ops', icon: <MonitorOutlined />, label: '运维监控' },
    ];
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
          <span className="app-logo-text">智衡 · 企业知识中枢</span>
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
          <NotificationBell />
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