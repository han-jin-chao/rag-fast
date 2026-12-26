import { Outlet, useLocation, useNavigate } from 'react-router-dom';
import { Avatar, Dropdown, Layout, Menu, theme } from 'antd';
import type { MenuProps } from 'antd';
import { LogoutOutlined, UserOutlined } from '@ant-design/icons';
import { useAuth } from '../../context/AuthContext';
import { brandInfo } from '../../theme/themes';
import { navGroups } from '../../app/navigation';
import { layout } from '../../theme/tokens';
import NotificationBell from '../NotificationBell';
import styles from './layout.module.css';

const { Header, Sider, Content } = Layout;

/** 品牌标识块：桌面侧边栏与移动端抽屉共用 */
export function BrandMark({ dark = true }: { dark?: boolean }) {
  return (
    <div className={styles.brand} style={dark ? undefined : { color: 'var(--neutral-text)' }}>
      <div className={styles.brandMark}>{brandInfo.name.slice(0, 1)}</div>
      <div className={styles.brandText}>
        <span className={styles.brandName}>{brandInfo.shortName}</span>
        <span className={styles.brandSub}>{brandInfo.product}</span>
      </div>
    </div>
  );
}

/** 用户菜单：头像 + 名称 + 退出 */
export function UserMenu({ compact = false }: { compact?: boolean }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  const handleLogout = async () => {
    await logout();
    navigate('/login', { replace: true });
  };

  return (
    <Dropdown
      menu={{
        items: [
          {
            key: 'logout',
            icon: <LogoutOutlined />,
            label: '退出登录',
            danger: true,
            onClick: handleLogout,
          },
        ],
      }}
      placement="bottomRight"
    >
      <div className={styles.userTrigger} role="button" tabIndex={0}>
        <Avatar size="small" icon={<UserOutlined />} />
        {compact ? null : (
          <span className={styles.userName}>{user?.nickname || user?.username}</span>
        )}
      </div>
    </Dropdown>
  );
}

/** 桌面端布局：深色侧边栏 + 白色顶栏 + 限宽内容区 */
export default function DesktopShell() {
  const { isAdmin } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const {
    token: { colorBgContainer },
  } = theme.useToken();

  const menuItems: MenuProps['items'] = navGroups
    .map((group) => {
      const children = group.children
        .filter((item) => !item.adminOnly || isAdmin)
        .map((item) => ({ key: item.path, icon: item.icon, label: item.label }));
      if (children.length === 0) return null;
      return {
        key: group.key,
        icon: group.icon,
        label: group.label,
        children,
      };
    })
    .filter((item): item is NonNullable<typeof item> => item !== null);

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Sider
        theme="dark"
        width={layout.siderWidth}
        collapsedWidth={layout.siderCollapsedWidth}
        collapsible
        breakpoint="lg"
        className={styles.sider}
      >
        <BrandMark />
        <Menu
          theme="dark"
          mode="inline"
          className={styles.siderMenu}
          selectedKeys={[location.pathname]}
          defaultOpenKeys={navGroups.map((group) => group.key)}
          items={menuItems}
          onClick={({ key }) => navigate(key)}
        />
      </Sider>
      <Layout style={{ minWidth: 0 }}>
        <Header className={styles.header} style={{ background: colorBgContainer }}>
          <div className={styles.headerTitle}>{brandInfo.slogan}</div>
          <div className={styles.headerRight}>
            <NotificationBell />
            <UserMenu />
          </div>
        </Header>
        <Content className={styles.content}>
          <div style={{ maxWidth: layout.contentMaxWidth, margin: '0 auto' }}>
            <Outlet />
          </div>
        </Content>
      </Layout>
    </Layout>
  );
}
