import { lazy, Suspense } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { ConfigProvider, Spin } from 'antd';
import zhCN from 'antd/locale/zh_CN';
import { AuthProvider } from './context/AuthContext';
import { RequireAdmin, RequireAuth } from './components/Guards';
import AppLayout from './components/AppLayout';
import LoginPage from './pages/Login';

/**
 * 路由级懒加载：首屏只加载登录页 + 布局壳，其余页面按需加载。
 * 管理员页面（RequireAdmin 包裹）尤其应该懒加载——普通用户不会打开。
 */
const DashboardPage = lazy(() => import('./pages/Dashboard'));
const ChatPage = lazy(() => import('./pages/Chat'));
const SearchPage = lazy(() => import('./pages/Search'));
const AuditPage = lazy(() => import('./pages/Audit'));
const UsersPage = lazy(() => import('./pages/Users'));
const KbManagePage = lazy(() => import('./pages/KbManage'));
const VersionManagePage = lazy(() => import('./pages/VersionManage'));
const BidReviewPage = lazy(() => import('./pages/BidReview'));
const SkillsPage = lazy(() => import('./pages/Skills'));
const TokenCenterPage = lazy(() => import('./pages/TokenCenter'));
const ConfigCenterPage = lazy(() => import('./pages/ConfigCenter'));
const EvalCenterPage = lazy(() => import('./pages/EvalCenter'));
const AgentStudioPage = lazy(() => import('./pages/AgentStudio'));
const OpsMonitorPage = lazy(() => import('./pages/OpsMonitor'));
const BenchmarkPage = lazy(() => import('./pages/Benchmark'));
const QualityPage = lazy(() => import('./pages/Quality'));
const HarnessPage = lazy(() => import('./pages/Harness'));
const TracePage = lazy(() => import('./pages/Trace'));
const DeviceLinkPage = lazy(() => import('./pages/DeviceLinkPage'));
const IntegrationsPage = lazy(() => import('./pages/IntegrationsPage'));
const GuardCenterPage = lazy(() => import('./pages/GuardCenter'));
const LoopGuardPage = lazy(() => import('./pages/LoopGuardPage'));
const RagGuardPage = lazy(() => import('./pages/RagGuardPage'));

const routeFallback = <Spin style={{ display: 'block', margin: '120px auto' }} />;

/** 应用根组件：antd 中文 locale + 认证上下文 + 路由（懒加载） */
export default function App() {
  return (
    <ConfigProvider locale={zhCN}>
      <AuthProvider>
        <BrowserRouter>
          <Suspense fallback={routeFallback}>
            <Routes>
              <Route path="/login" element={<LoginPage />} />
              <Route
                element={
                  <RequireAuth>
                    <AppLayout />
                  </RequireAuth>
                }
              >
                <Route index element={<Navigate to="/chat" replace />} />
                <Route path="/dashboard" element={<DashboardPage />} />
                <Route path="/chat" element={<ChatPage />} />
                <Route path="/bid-review" element={<BidReviewPage />} />
                <Route path="/skills" element={<SkillsPage />} />
                <Route path="/token" element={<TokenCenterPage />} />
                <Route path="/search" element={<SearchPage />} />
                {/* 文件管理已并入知识库页，旧链接做重定向 */}
                <Route path="/files" element={<Navigate to="/kb" replace />} />
                <Route
                  path="/audit"
                  element={
                    <RequireAdmin>
                      <AuditPage />
                    </RequireAdmin>
                  }
                />
                <Route
                  path="/users"
                  element={
                    <RequireAdmin>
                      <UsersPage />
                    </RequireAdmin>
                  }
                />
                <Route path="/kb" element={<KbManagePage />} />
                <Route
                  path="/version"
                  element={
                    <RequireAdmin>
                      <VersionManagePage />
                    </RequireAdmin>
                  }
                />
                <Route
                  path="/config"
                  element={
                    <RequireAdmin>
                      <ConfigCenterPage />
                    </RequireAdmin>
                  }
                />
                <Route
                  path="/eval-dashboard"
                  element={
                    <RequireAdmin>
                      <EvalCenterPage />
                    </RequireAdmin>
                  }
                />
                <Route path="/agents" element={<AgentStudioPage />} />
                <Route
                  path="/benchmark"
                  element={
                    <RequireAdmin>
                      <BenchmarkPage />
                    </RequireAdmin>
                  }
                />
                <Route
                  path="/quality"
                  element={
                    <RequireAdmin>
                      <QualityPage />
                    </RequireAdmin>
                  }
                />
                <Route
                  path="/harness"
                  element={
                    <RequireAdmin>
                      <HarnessPage />
                    </RequireAdmin>
                  }
                />
                <Route
                  path="/guard"
                  element={
                    <RequireAdmin>
                      <GuardCenterPage />
                    </RequireAdmin>
                  }
                />
                <Route
                  path="/loop-guard"
                  element={
                    <RequireAdmin>
                      <LoopGuardPage />
                    </RequireAdmin>
                  }
                />
                <Route
                  path="/rag-guard"
                  element={
                    <RequireAdmin>
                      <RagGuardPage />
                    </RequireAdmin>
                  }
                />
                <Route
                  path="/trace"
                  element={
                    <RequireAdmin>
                      <TracePage />
                    </RequireAdmin>
                  }
                />
                <Route path="/device" element={<DeviceLinkPage />} />
                <Route path="/integrations" element={<IntegrationsPage />} />
                <Route path="/ops" element={<OpsMonitorPage />} />
              </Route>
              <Route path="*" element={<Navigate to="/chat" replace />} />
            </Routes>
          </Suspense>
        </BrowserRouter>
      </AuthProvider>
    </ConfigProvider>
  );
}
