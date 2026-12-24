import { useMemo } from 'react';
import { Outlet, useLocation, useNavigate } from 'react-router-dom';
import { Avatar, Button, Layout, Menu, Space, Tag, theme } from 'antd';
import {
  ApiOutlined,
  AppstoreOutlined,
  AuditOutlined,
  BarChartOutlined,
  ClusterOutlined,
  CommentOutlined,
  CustomerServiceOutlined,
  DashboardOutlined,
  DatabaseOutlined,
  ExperimentOutlined,
  GoldOutlined,
  LogoutOutlined,
  MonitorOutlined,
  NodeIndexOutlined,
  PictureOutlined,
  RobotOutlined,
  SafetyCertificateOutlined,
  SearchOutlined,
  SettingOutlined,
  ShoppingOutlined,
  TeamOutlined,
  ThunderboltOutlined,
  TrophyOutlined,
  UserOutlined,
} from '@ant-design/icons';
import { useAuth } from '../context/AuthContext';

const { Header, Sider, Content } = Layout;

/** 全局中后台布局：左侧分组菜单 + 顶栏（用户信息 / 退出） + 内容区 */
export default function AppLayout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const {
    token: { colorBgContainer },
  } = theme.useToken();

  const isAdmin = user?.role === 'ADMIN';

  // 企业级分组菜单：运营与质控、平台管理仅管理员可见
  const menuItems = useMemo(() => {
    const items: any[] = [
      { key: '/dashboard', icon: <DashboardOutlined />, label: '仪表盘' },
      {
        key: 'app',
        icon: <AppstoreOutlined />,
        label: '智能应用',
        children: [
          { key: '/chat', icon: <CommentOutlined />, label: '智能问答' },
          { key: '/agents', icon: <RobotOutlined />, label: 'Agent 协作' },
          { key: '/catalog', icon: <ShoppingOutlined />, label: '商品中心' },
          { key: '/customer-service', icon: <CustomerServiceOutlined />, label: 'AI 客服' },
        ],
      },
      {
        key: 'knowledge',
        icon: <DatabaseOutlined />,
        label: '知识与数据',
        children: [
          { key: '/kb', icon: <DatabaseOutlined />, label: '知识库' },
          { key: '/search', icon: <SearchOutlined />, label: '检索' },
          { key: '/materials', icon: <PictureOutlined />, label: '素材库' },
          { key: '/material-center', icon: <PictureOutlined />, label: 'AI 素材管理' },
          { key: '/data-platform', icon: <BarChartOutlined />, label: '数据中台' },
        ],
      },
      {
        key: 'governance',
        icon: <ClusterOutlined />,
        label: '经营与治理',
        children: [
          { key: '/sales-assess', icon: <TrophyOutlined />, label: '销售考核' },
          { key: '/mcp-registry', icon: <ApiOutlined />, label: 'MCP 注册中心' },
          { key: '/agent-cluster', icon: <ClusterOutlined />, label: 'Agent 集群' },
        ],
      },
      ...(isAdmin
        ? [
            {
              key: 'eval',
              icon: <ExperimentOutlined />,
              label: '运营与质控',
              children: [
                { key: '/eval-center', icon: <ExperimentOutlined />, label: '评测中心' },
                { key: '/benchmark', icon: <ThunderboltOutlined />, label: '压测看板' },
                { key: '/quality', icon: <SafetyCertificateOutlined />, label: '质量门禁' },
                { key: '/trace', icon: <NodeIndexOutlined />, label: 'Agent 轨迹' },
              ],
            },
          ]
        : []),
      ...(isAdmin
        ? [
            {
              key: 'platform',
              icon: <SettingOutlined />,
              label: '平台',
              children: [
                { key: '/token', icon: <GoldOutlined />, label: 'Token 中台' },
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
          <span className="app-logo-text">智衡 · 电商 AI 中台</span>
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
            justifyContent: 'space-between',
            boxShadow: '0 1px 4px rgba(0,21,41,.08)',
          }}
        >
          <span />
          <Space size="middle">
            <Tag color={user?.role === 'ADMIN' ? 'gold' : 'blue'}>
              {user?.role === 'ADMIN' ? '管理员' : '普通用户'}
            </Tag>
            <Space style={{ cursor: 'default' }}>
              <Avatar size="small" icon={<UserOutlined />} />
              <span>{user?.nickname || user?.username || '未登录'}</span>
            </Space>
            <Button type="link" icon={<LogoutOutlined />} onClick={handleLogout}>
              退出登录
            </Button>
          </Space>
        </Header>
        <Content style={{ margin: 16 }}>
          <Outlet />
        </Content>
      </Layout>
    </Layout>
  );
}
