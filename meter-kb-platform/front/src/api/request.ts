import axios from 'axios';
import { message } from 'antd';
import type { ApiResponse } from './types';

/** 清除登录态并跳转登录页 */
export function clearAuthAndRedirect() {
  localStorage.removeItem('token');
  localStorage.removeItem('user');
  if (window.location.pathname !== '/login') {
    window.location.href = '/login';
  }
}

/**
 * 是否登录接口。
 * 登录失败由登录页统一提示（区分 401/403 / 网络错误 / 其他），
 * 拦截器对登录接口不再重复 toast，也不触发 401 跳转，避免误伤登录流程。
 */
function isLoginRequest(url?: string) {
  return !!url && url.includes('/api/auth/login');
}

/**
 * 登录失败文案：区分鉴权失败（401/403）、网络错误、后端业务错误与其他错误。
 * 说明：拦截器对登录接口不再 toast，失败统一抛给登录页提示。
 * - 后端业务失败（HTTP 200 + code!=0）已被拦截器包成普通 Error，message 即后端文案；
 * - HTTP 401/403 为 AxiosError，带 response.status；
 * - 无 response 的 AxiosError 视为网络层错误（服务未启动 / 跨域被拦截 / 超时）。
 */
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

/** axios 实例 */
const request = axios.create({
  timeout: 30000,
});

// 请求拦截器：自动携带 token
request.interceptors.request.use((config) => {
  const token = localStorage.getItem('token');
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
      if (!isLoginRequest(response.config.url)) {
        clearAuthAndRedirect();
      }
      return Promise.reject(new Error('登录已过期，请重新登录'));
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
    // 登录接口的失败统一交给登录页提示，避免重复 toast 与误跳转
    if (isLoginRequest(error.config?.url)) {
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