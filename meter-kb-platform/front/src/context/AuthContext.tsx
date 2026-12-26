import { createContext, useContext, useState, type ReactNode } from 'react';
import { authApi } from '../api';
import type { UserInfo } from '../api/types';

interface AuthContextValue {
  user: UserInfo | null;
  /** 登录成功后保存 token 与用户信息 */
  login: (token: string, user: UserInfo) => void;
  /** 退出登录：调用后端接口并清理本地状态 */
  logout: () => Promise<void>;
  /** 是否为管理员 */
  isAdmin: boolean;
}

const AuthContext = createContext<AuthContextValue>({
  user: null,
  login: () => undefined,
  logout: async () => undefined,
  isAdmin: false,
});

/** 从 localStorage 读取用户信息（容错处理脏数据） */
function readStoredUser(): UserInfo | null {
  try {
    const raw = localStorage.getItem('user');
    return raw ? (JSON.parse(raw) as UserInfo) : null;
  } catch {
    return null;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserInfo | null>(readStoredUser);

  const login = (token: string, userInfo: UserInfo) => {
    localStorage.setItem('token', token);
    localStorage.setItem('user', JSON.stringify(userInfo));
    setUser(userInfo);
  };

  const logout = async () => {
    try {
      await authApi.logout();
    } catch {
      // 即使后端退出失败也清理本地登录态
    }
    localStorage.removeItem('token');
    localStorage.removeItem('user');
    setUser(null);
  };

  return (
    <AuthContext.Provider
      value={{ user, login, logout, isAdmin: user?.role === 'ADMIN' }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  return useContext(AuthContext);
}
