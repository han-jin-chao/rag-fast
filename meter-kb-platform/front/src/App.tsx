import { Suspense, lazy, useEffect, type ReactNode } from 'react';
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { ConfigProvider, Spin } from 'antd';
import zhCN from 'antd/locale/zh_CN';
import { AuthProvider } from './context/AuthContext';
import { RequireAdmin, RequireAuth } from './components/Guards';
import ErrorBoundary from './components/ErrorBoundary';
import DesktopShell from './components/layout/DesktopShell';
import MobileShell from './components/layout/MobileShell';
import { antdTheme, brandInfo } from './theme/themes';
import { useIsMobile } from './theme/responsive';
import { desktopRoutes, mobileRoutes } from './app/routes';

const LoginPage = lazy(() => import('./pages/auth/LoginPage'));

const routeFallback = (
  <div style={{ display: 'flex', justifyContent: 'center', padding: '120px 0' }}>
    <Spin />
  </div>
);

/** 路由变化时同步浏览器标题：品牌 + 页面名 */
function DocumentTitle() {
  const location = useLocation();

  useEffect(() => {
    const map = new Map<string, string>();
    desktopRoutes.forEach((route) => map.set(route.path, route.title));
    mobileRoutes.forEach((route) => map.set(route.path, route.title));
    const title = map.get(location.pathname);
    document.title = title ? `${title} · ${brandInfo.name}` : brandInfo.name;
  }, [location.pathname]);

  return null;
}

/**
 * 设备分流：窄屏（<768px）只能进移动端页面树，宽屏访问 /m 时回到桌面。
 *
 * 没有这一层时，手机打开站点会落到桌面布局（实测 375px 下 /dashboard 渲染的是
 * 折叠侧边栏的桌面页：字号小、无底部导航、表格横向溢出），移动端页面等于白写。
 */
function DeviceGate({ mobile, children }: { mobile: boolean; children: ReactNode }) {
  const isMobile = useIsMobile();
  const location = useLocation();

  if (mobile && !isMobile) {
    const desktopPath = location.pathname.replace(/^\/m/, '') || '/dashboard';
    return <Navigate to={desktopPath} replace />;
  }
  if (!mobile && isMobile) {
    const path = location.pathname === '/' ? '/dashboard' : location.pathname;
    return <Navigate to={`/m${path}`} replace />;
  }
  return <>{children}</>;
}

/**
 * 应用根组件。
 *
 * 分层：
 * 1. ConfigProvider：双品牌主题 + 中文 locale（唯一主题入口）
 * 2. AuthProvider：登录态
 * 3. Router：桌面（/）与移动端（/m）两套独立页面树，由 DeviceGate 按视口自动分流
 */
export default function App() {
  return (
    <ConfigProvider locale={zhCN} theme={antdTheme}>
      <AuthProvider>
        <BrowserRouter>
          <DocumentTitle />
          <Suspense fallback={routeFallback}>
            <Routes>
              <Route
                path="/login"
                element={
                  <ErrorBoundary>
                    <LoginPage />
                  </ErrorBoundary>
                }
              />

              {/* 桌面端 */}
              <Route
                element={
                  <RequireAuth>
                    <DeviceGate mobile={false}>
                      <DesktopShell />
                    </DeviceGate>
                  </RequireAuth>
                }
              >
                <Route index element={<Navigate to="/dashboard" replace />} />
                {desktopRoutes.map(({ path, adminOnly, Component }) => (
                  <Route
                    key={path}
                    path={path}
                    element={
                      <ErrorBoundary>
                        {adminOnly ? (
                          <RequireAdmin>
                            <Component />
                          </RequireAdmin>
                        ) : (
                          <Component />
                        )}
                      </ErrorBoundary>
                    }
                  />
                ))}
                {/* 历史链接兼容：文件管理已并入知识库 */}
                <Route path="/files" element={<Navigate to="/kb" replace />} />
                <Route path="/eval-center" element={<Navigate to="/eval-dashboard" replace />} />
              </Route>

              {/* 移动端独立页面树 */}
              <Route
                path="/m"
                element={
                  <RequireAuth>
                    <DeviceGate mobile>
                      <MobileShell />
                    </DeviceGate>
                  </RequireAuth>
                }
              >
                <Route index element={<Navigate to="/m/dashboard" replace />} />
                {mobileRoutes.map(({ path, adminOnly, Component }) => (
                  <Route
                    key={path}
                    path={path.replace(/^\/m\/?/, '')}
                    element={
                      <ErrorBoundary>
                        {adminOnly ? (
                          <RequireAdmin>
                            <Component />
                          </RequireAdmin>
                        ) : (
                          <Component />
                        )}
                      </ErrorBoundary>
                    }
                  />
                ))}
              </Route>

              <Route path="*" element={<Navigate to="/dashboard" replace />} />
            </Routes>
          </Suspense>
        </BrowserRouter>
      </AuthProvider>
    </ConfigProvider>
  );
}
