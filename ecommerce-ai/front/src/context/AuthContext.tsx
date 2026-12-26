import { createContext, useContext, useState, type ReactNode } from 'react';
import { authApi } from '../api';
import { TOKEN_KEY, USER_KEY } from '../lib/http';
import type { UserInfo } from '../api/types';

interface AuthContextValue {
  /** 当前登录用户（只读，变更请走 login / logout） */
  user: UserInfo | null;
  /** 登录成功后保存 token 与用户信息 */
  login: (token: string, user: UserInfo) => void;
  /** 退出登录：调用后端接口并清理本地状态（后端失败也继续清理） */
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
    const raw = localStorage.getItem(USER_KEY);
    return raw ? (JSON.parse(raw) as UserInfo) : null;
  } catch {
    return null;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserInfo | null>(readStoredUser);

  const login = (token: string, userInfo: UserInfo) => {
    localStorage.setItem(TOKEN_KEY, token);
    localStorage.setItem(USER_KEY, JSON.stringify(userInfo));
    setUser(userInfo);
  };

  const logout = async () => {
    try {
      await authApi.logout();
    } catch {
      // 即使后端退出失败也清理本地登录态
    }
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
    setUser(null);
  };

  return (
    <AuthContext.Provider value={{ user, login, logout, isAdmin: user?.role === 'ADMIN' }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  return useContext(AuthContext);
}
