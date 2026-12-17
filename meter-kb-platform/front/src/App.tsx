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
import FilesPage from './pages/Files';
import AuditPage from './pages/Audit';
import UsersPage from './pages/Users';
import EvalPage from './pages/Eval';
import KbManagePage from './pages/KbManage';
import BidReviewPage from './pages/BidReview';
import SkillsPage from './pages/Skills';
import TokenCenterPage from './pages/TokenCenter';
import ConfigCenterPage from './pages/ConfigCenter';
import EvalCenterPage from './pages/EvalCenter';
import AgentStudioPage from './pages/AgentStudio';
import OpsMonitorPage from './pages/OpsMonitor';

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
              <Route path="/files" element={<FilesPage />} />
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
              <Route
                path="/eval"
                element={
                  <RequireAdmin>
                    <EvalPage />
                  </RequireAdmin>
                }
              />
              <Route
                path="/kb"
                element={
                  <RequireAdmin>
                    <KbManagePage />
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
              <Route path="/ops" element={<OpsMonitorPage />} />
            </Route>
            <Route path="*" element={<Navigate to="/chat" replace />} />
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </ConfigProvider>
  );
}