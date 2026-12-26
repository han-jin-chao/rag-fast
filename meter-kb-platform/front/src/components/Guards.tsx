import type { ReactNode } from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';

interface GuardProps {
  children: ReactNode;
}

/** 登录守卫：未登录一律回登录页，并保留原目标路径 */
export function RequireAuth({ children }: GuardProps) {
  const { user } = useAuth();
  const location = useLocation();

  if (!user) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }
  return <>{children}</>;
}

/** 管理员守卫：普通用户访问管理页时退回首页，避免暴露管理入口 */
export function RequireAdmin({ children }: GuardProps) {
  const { user } = useAuth();

  if (!user) {
    return <Navigate to="/login" replace />;
  }
  if (user.role !== 'ADMIN') {
    return <Navigate to="/dashboard" replace />;
  }
  return <>{children}</>;
}
