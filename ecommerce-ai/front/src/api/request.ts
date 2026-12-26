import axios from 'axios';
import { message } from 'antd';
import type { ApiResponse } from './types';

export const TOKEN_KEY = 'ecom_token';
export const USER_KEY = 'ecom_user';

/** 清除登录态并跳转登录页 */
export function clearAuthAndRedirect() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
  if (window.location.pathname !== '/login') {
    window.location.href = '/login';
  }
}

/** axios 实例：不带 baseURL，走 Vite 代理 / nginx 反代 */
const request = axios.create({
  timeout: 30000,
});

// 请求拦截器：自动携带 token
request.interceptors.request.use((config) => {
  const token = localStorage.getItem(TOKEN_KEY);
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// 响应拦截器：统一处理业务 code 与 401
request.interceptors.response.use(
  (response) => {
    // 二进制下载响应不做业务 code 校验，原样返回
    if (response.config.responseType === 'blob') {
      return response;
    }
    const res = response.data as ApiResponse;
    if (res.code === 401) {
      const isLogin = (response.config.url ?? '').includes('/api/auth/login');
      // 登录失败属于业务错误（后端 HTTP 200 + code 401），把后端文案交给登录页提示，
      // 不要跳登录页、也不要用「登录已过期」覆盖真实原因。
      if (!isLogin) {
        clearAuthAndRedirect();
      }
      return Promise.reject(
        new Error(isLogin ? res.message || '用户名或密码错误' : '登录已过期，请重新登录'),
      );
    }
    if (res.code !== 0) {
      message.error(res.message || '请求失败');
      return Promise.reject(new Error(res.message || '请求失败'));
    }
    // 成功时直接返回 data，简化调用方
    return res.data as never;
  },
  (error) => {
    // 登录接口的错误文案由登录页统一提示，这里跳过，避免英文原始报错与重复提示
    const isLoginRequest = (error.config?.url ?? '').includes('/api/auth/login');
    if (isLoginRequest) {
      return Promise.reject(error);
    }
    if (error.response?.status === 401) {
      clearAuthAndRedirect();
    } else {
      const msg =
        error.response?.data?.message || error.message || '网络异常，请稍后重试';
      message.error(msg);
    }
    return Promise.reject(error);
  }
);

/** 类型友好的请求方法：返回值即业务 data */
export const http = {
  get<T>(url: string, params?: Record<string, unknown>) {
    return request.get<T, T>(url, { params });
  },
  post<T>(url: string, data?: unknown) {
    return request.post<T, T>(url, data);
  },
  put<T>(url: string, data?: unknown) {
    return request.put<T, T>(url, data);
  },
  delete<T>(url: string) {
    return request.delete<T, T>(url);
  },
  /** 上传 multipart 文件 */
  upload<T>(url: string, file: File) {
    const formData = new FormData();
    formData.append('file', file);
    return request.post<T, T>(url, formData);
  },
  /** 二进制下载（携带 token） */
  async download(url: string, fileName: string) {
    const response = await request.get(url, { responseType: 'blob' });
    const blobUrl = URL.createObjectURL(new Blob([response.data]));
    const link = document.createElement('a');
    link.href = blobUrl;
    link.download = fileName;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(blobUrl);
  },
};

export default request;
