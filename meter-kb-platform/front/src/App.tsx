import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { ConfigProvider } from 'antd';
import zhCN from 'antd/locale/zh_CN';
import { AuthProvider } from './context/AuthContext';
import { RequireAdmin, RequireAuth } from './components/Guards';
import AppLayout from './components/AppLayout';
import LoginPage from './pages/Login';
import DashboardPage from './pages/Dashboard';
import ChatPage from './pages/Chat';
import SearchPage from './pages/Search';
import AuditPage from './pages/Audit';
import UsersPage from './pages/Users';
import KbManagePage from './pages/KbManage';
import VersionManagePage from './pages/VersionManage';
import BidReviewPage from './pages/BidReview';
import SkillsPage from './pages/Skills';
import TokenCenterPage from './pages/TokenCenter';
import ConfigCenterPage from './pages/ConfigCenter';
import EvalCenterPage from './pages/EvalCenter';
import AgentStudioPage from './pages/AgentStudio';
import OpsMonitorPage from './pages/OpsMonitor';
import BenchmarkPage from './pages/Benchmark';
import QualityPage from './pages/Quality';
import HarnessPage from './pages/Harness';
import TracePage from './pages/Trace';
import DeviceLinkPage from './pages/DeviceLinkPage';
import IntegrationsPage from './pages/IntegrationsPage';
import GuardCenterPage from './pages/GuardCenter';
import LoopGuardPage from './pages/LoopGuardPage';
import RagGuardPage from './pages/RagGuardPage';

/** 应用根组件：antd 中文 locale + 认证上下文 + 路由 */
export default function App() {
  return (
    <ConfigProvider locale={zhCN}>
      <AuthProvider>
        <BrowserRouter>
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
        </BrowserRouter>
      </AuthProvider>
    </ConfigProvider>
  );
}