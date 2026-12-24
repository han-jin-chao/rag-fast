import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { ConfigProvider } from 'antd';
import zhCN from 'antd/locale/zh_CN';
import { AuthProvider } from './context/AuthContext';
import { RequireAdmin, RequireAuth } from './components/Guards';
import AppLayout from './components/AppLayout';
import Login from './components/Login';
import Dashboard from './pages/Dashboard';
import Chat from './pages/Chat';
import Agents from './pages/Agents';
import Catalog from './pages/Catalog';
import KbManage from './pages/KbManage';
import Search from './pages/Search';
import Materials from './pages/Materials';
import EvalCenter from './pages/EvalCenter';
import TokenCenter from './pages/TokenCenter';
import ConfigCenter from './pages/ConfigCenter';
import Audit from './pages/Audit';
import Users from './pages/Users';
import OpsMonitor from './pages/OpsMonitor';
import Benchmark from './pages/Benchmark';
import Quality from './pages/Quality';
import Trace from './pages/Trace';
import CustomerService from './pages/CustomerService';
import DataPlatform from './pages/DataPlatform';
import MaterialCenter from './pages/MaterialCenter';
import SalesAssess from './pages/SalesAssess';
import McpRegistry from './pages/McpRegistry';
import AgentCluster from './pages/AgentCluster';

/** 应用根组件：antd 中文 locale + 认证上下文 + 路由 */
export default function App() {
  return (
    <ConfigProvider locale={zhCN}>
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            {/* 公开路由 */}
            <Route path="/login" element={<Login />} />

            {/* 登录即可访问 */}
            <Route
              element={
                <RequireAuth>
                  <AppLayout />
                </RequireAuth>
              }
            >
              <Route index element={<Navigate to="/dashboard" replace />} />
              <Route path="dashboard" element={<Dashboard />} />
              {/* 智能应用 */}
              <Route path="chat" element={<Chat />} />
              <Route path="agents" element={<Agents />} />
              <Route path="catalog" element={<Catalog />} />
              <Route path="customer-service" element={<CustomerService />} />
              {/* 知识与数据 */}
              <Route path="kb" element={<KbManage />} />
              <Route path="search" element={<Search />} />
              <Route path="materials" element={<Materials />} />
              <Route path="material-center" element={<MaterialCenter />} />
              <Route path="data-platform" element={<DataPlatform />} />
              {/* 经营与治理 */}
              <Route path="sales-assess" element={<SalesAssess />} />
              <Route path="mcp-registry" element={<McpRegistry />} />
              <Route path="agent-cluster" element={<AgentCluster />} />
              {/* 运维监控 */}
              <Route path="ops" element={<OpsMonitor />} />

              {/* 仅管理员：运营与质控 */}
              <Route
                path="eval-center"
                element={
                  <RequireAdmin>
                    <EvalCenter />
                  </RequireAdmin>
                }
              />
              <Route
                path="benchmark"
                element={
                  <RequireAdmin>
                    <Benchmark />
                  </RequireAdmin>
                }
              />
              <Route
                path="quality"
                element={
                  <RequireAdmin>
                    <Quality />
                  </RequireAdmin>
                }
              />
              <Route
                path="trace"
                element={
                  <RequireAdmin>
                    <Trace />
                  </RequireAdmin>
                }
              />

              {/* 仅管理员：平台 */}
              <Route
                path="token"
                element={
                  <RequireAdmin>
                    <TokenCenter />
                  </RequireAdmin>
                }
              />
              <Route
                path="config"
                element={
                  <RequireAdmin>
                    <ConfigCenter />
                  </RequireAdmin>
                }
              />
              <Route
                path="audit"
                element={
                  <RequireAdmin>
                    <Audit />
                  </RequireAdmin>
                }
              />
              <Route
                path="users"
                element={
                  <RequireAdmin>
                    <Users />
                  </RequireAdmin>
                }
              />
            </Route>

            <Route path="*" element={<Navigate to="/dashboard" replace />} />
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </ConfigProvider>
  );
}
