// 索引版本管理 API：走 Vite/nginx 的 /ai 代理到 AI 服务（8001，路由无 /api 前缀）
import axios from 'axios';

/** AI 服务 axios 实例：baseURL=/ai，由 Vite/nginx 代理到后端 */
const versionClient = axios.create({ baseURL: '/ai', timeout: 30000 });

// 携带登录态（便于网关统一校验）
versionClient.interceptors.request.use((config) => {
  const token = localStorage.getItem('token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

/** 版本状态：构建中 / 活跃 / 已归档 */
export type VersionState = 'building' | 'active' | 'retired';

/** 单个索引版本 */
export interface VersionItem {
  version: string;
  status: VersionState;
  chunks?: number | null;
  createdAt?: string | null;
  activatedAt?: string | null;
}

/** GET /version/status 返回结构 */
export interface VersionStatus {
  activeVersion?: string | null;
  total?: number;
  building?: number;
  versions: VersionItem[];
}

/** GET /version/rebuild/status 返回结构（重建进度） */
export interface RebuildStatus {
  running?: boolean;
  stage?: string;
  stageText?: string;
  parsed?: number;
  total?: number;
  currentFile?: string | null;
  version?: string | null;
  message?: string;
}

/** 获取版本总览状态 */
export function getStatus(): Promise<VersionStatus> {
  return versionClient.get<VersionStatus>('/version/status').then((r) => r.data);
}

/** 触发重建索引（可选指定版本号，留空由后端自动生成） */
export function rebuild(version?: string): Promise<unknown> {
  return versionClient.post('/version/rebuild', version ? { version } : {}).then((r) => r.data);
}

/** 查询重建进度（供前端轮询） */
export function getRebuildStatus(): Promise<RebuildStatus> {
  return versionClient.get<RebuildStatus>('/version/rebuild/status').then((r) => r.data);
}

/** 激活指定版本 */
export function activate(version: string): Promise<unknown> {
  return versionClient.post('/version/activate', { version }).then((r) => r.data);
}

/** 回滚到上一版本 */
export function rollback(): Promise<unknown> {
  return versionClient.post('/version/rollback').then((r) => r.data);
}

/** 清理（删除）指定版本 */
export function cleanup(version: string): Promise<unknown> {
  return versionClient.delete(`/version/${encodeURIComponent(version)}`).then((r) => r.data);
}

export default { getStatus, rebuild, getRebuildStatus, activate, rollback, cleanup };