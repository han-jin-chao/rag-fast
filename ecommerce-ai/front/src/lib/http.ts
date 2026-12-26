import axios from 'axios';
import { message } from 'antd';
import type { ApiResponse } from '../api/types';

/**
 * HTTP 层：唯一 axios 实例 + 统一拦截器。
 *
 * 与平台 A 的差异：本地存储 key 使用 ecom_ 前缀，两个平台同域部署时互不覆盖。
 */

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

/** 是否登录接口：登录失败由登录页统一提示，避免重复 toast 与误跳转 */
function isLoginRequest(url?: string) {
  return !!url && url.includes('/api/auth/login');
}

/** 登录失败文案：区分鉴权失败、网络错误与后端业务错误 */
export function loginErrorMessage(err: unknown): string {
  if (!axios.isAxiosError(err)) {
    return (err as Error | undefined)?.message || '登录失败，请稍后重试';
  }
  const status = err.response?.status;
  if (status === 401 || status === 403) {
    return '登录失败：账号或密码错误，或当前访问地址不在允许的跨域白名单内';
  }
  if (!err.response) {
    return '网络错误，请检查服务是否启动';
  }
  const data = err.response.data as { message?: string } | undefined;
  return data?.message || '登录失败，请稍后重试';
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
      // 登录失败属于业务错误（后端 HTTP 200 + code 401），把后端文案交给登录页
      if (!isLoginRequest(response.config.url)) {
        clearAuthAndRedirect();
      }
      return Promise.reject(
        new Error(isLoginRequest(response.config.url) ? res.message || '用户名或密码错误' : '登录已过期，请重新登录'),
      );
    }
    if (res.code !== 0) {
      if (!isLoginRequest(response.config.url)) {
        message.error(res.message || '请求失败');
      }
      return Promise.reject(new Error(res.message || '请求失败'));
    }
    // 成功时直接返回 data，简化调用方
    return res.data as never;
  },
  (error) => {
    // 登录接口的错误文案由登录页统一提示，这里跳过，避免重复提示
    if (isLoginRequest(error.config?.url)) {
      return Promise.reject(error);
    }
    if (error.response?.status === 401) {
      clearAuthAndRedirect();
    } else {
      const msg = error.response?.data?.message || error.message || '网络异常，请稍后重试';
      message.error(msg);
    }
    return Promise.reject(error);
  },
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
