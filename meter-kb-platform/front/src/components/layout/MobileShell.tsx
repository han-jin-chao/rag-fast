import { useState } from 'react';
import { Outlet, useLocation, useNavigate } from 'react-router-dom';
import { Avatar, Button, Drawer, Menu } from 'antd';
import type { MenuProps } from 'antd';
import { LogoutOutlined, MenuOutlined, UserOutlined } from '@ant-design/icons';
import { useAuth } from '../../context/AuthContext';
import { brandInfo } from '../../theme/themes';
import { findNavLabel, mobileTabs, navGroups } from '../../app/navigation';
import NotificationBell from '../NotificationBell';
import styles from './layout.module.css';

/** 移动端布局：顶栏 + 抽屉导航 + 底部 4 项 tab
 *
 * 依据调研结论：
 * - 28 项菜单不适合放底部 tab（Material / iOS 均限定 3–5 项），主导航走抽屉
 * - 底部只放 4 个高频入口，降低拇指操作成本
 * - 顶栏 56px、触控目标 44px，满足移动端可用性基线
 */
export default function MobileShell() {
  const { isAdmin, user, logout } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const [drawerOpen, setDrawerOpen] = useState(false);

  /** 去掉 /m 前缀，拿到与桌面端一致的菜单 key */
  const basePath = location.pathname.replace(/^\/m/, '') || '/dashboard';
  const title = findNavLabel(basePath) || '智衡';

  const tabs = mobileTabs(isAdmin);

  const menuItems: MenuProps['items'] = navGroups
    .map((group) => {
      const children = group.children
        .filter((item) => !item.adminOnly || isAdmin)
        .map((item) => ({ key: item.path, icon: item.icon, label: item.label }));
      if (children.length === 0) return null;
      return { key: group.key, icon: group.icon, label: group.label, children };
    })
    .filter((item): item is NonNullable<typeof item> => item !== null);

  return (
    <div>
      <header className={styles.mobileHeader}>
        <button
          type="button"
          className={styles.mobileIconBtn}
          aria-label="打开导航菜单"
          onClick={() => setDrawerOpen(true)}
        >
          <MenuOutlined />
        </button>
        <div className={styles.mobileHeaderTitle}>{title}</div>
        <NotificationBell />
        <div className={styles.mobileIconBtn} style={{ width: 40, height: 40 }}>
          <Avatar size="small" icon={<UserOutlined />} />
        </div>
      </header>

      <main className={styles.mobileContent}>
        <Outlet />
      </main>

      <nav className={styles.tabBar} aria-label="底部导航">
        {tabs.map((tab) => {
          const active = basePath === tab.path;
          return (
            <button
              key={tab.path}
              type="button"
              className={`${styles.tabItem} ${active ? styles.tabItemActive : ''}`}
              aria-current={active ? 'page' : undefined}
              onClick={() => navigate(`/m${tab.path}`)}
            >
              <span className={styles.tabIcon}>{tab.icon}</span>
              {tab.label}
            </button>
          );
        })}
      </nav>

      <Drawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        placement="left"
        width={280}
        styles={{ body: { padding: 0 } }}
        title={null}
        closable={false}
      >
        <div className={styles.drawerBrand}>
          <div className={styles.brandMark}>{brandInfo.name.slice(0, 1)}</div>
          <div>
            <div className={styles.drawerBrandName}>{brandInfo.shortName}</div>
            <div className={styles.drawerBrandSub}>{user?.nickname || user?.username}</div>
          </div>
        </div>
        <Menu
          mode="inline"
          className={styles.drawerMenu}
          selectedKeys={[basePath]}
          defaultOpenKeys={navGroups.map((group) => group.key)}
          items={menuItems}
          onClick={({ key }) => {
            navigate(`/m${key}`);
            setDrawerOpen(false);
          }}
        />
        <div style={{ padding: 16 }}>
          <Button
            block
            icon={<LogoutOutlined />}
            onClick={async () => {
              await logout();
              navigate('/login', { replace: true });
            }}
          >
            退出登录
          </Button>
        </div>
      </Drawer>
    </div>
  );
}
