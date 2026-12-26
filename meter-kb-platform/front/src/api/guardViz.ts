// 可视化防护 API：越权防护 / 循环防护 / RAG 质检
// 走 Vite/nginx 的 /ai 代理到 AI 服务（8001，路由无 /api 前缀）
import axios from 'axios';

/** AI 服务 axios 实例：baseURL=/ai，由 Vite/nginx 代理到后端 */
const guardClient = axios.create({ baseURL: '/ai', timeout: 30000 });

// 携带登录态 + 内部令牌（写/重端点要求 X-Internal-Token，与 harnessViz 保持一致）
guardClient.interceptors.request.use((config) => {
  const token = localStorage.getItem('token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  const internalToken =
    localStorage.getItem('aiInternalToken') || localStorage.getItem('internalToken');
  if (internalToken) {
    config.headers['X-Internal-Token'] = internalToken;
  }
  return config;
});

/* ============================ 越权防护 guardrails ============================ */

/** 风险等级 */
export type GuardLevel = 'read' | 'write' | 'dangerous' | string;

/** 单个工具的策略条目 */
export interface GuardPolicy {
  level?: GuardLevel;
  min_role?: string;
  requires_confirmation?: boolean;
  departments?: string[];
  [key: string]: unknown;
}

/** GET /guardrails/policies 返回结构 */
export interface GuardPoliciesResponse {
  policies?: Record<string, GuardPolicy>;
  total?: number;
}

/** POST /guardrails/check 请求体 */
export interface GuardCheckRequest {
  tool: string;
  args?: Record<string, unknown>;
  role?: string;
  department?: string;
  isAdmin?: boolean;
  confirmed?: boolean;
}

/** 决策结果（GuardDecision.to_dict） */
export interface GuardDecision {
  allowed?: boolean;
  reason?: string;
  level?: GuardLevel;
  requires_confirmation?: boolean;
  ticket_id?: string | null;
  scope_applied?: Record<string, unknown>;
  [key: string]: unknown;
}

/** 审批单（ApprovalTicket.to_dict） */
export interface ApprovalTicket {
  ticket_id?: string;
  tool_name?: string;
  args_hash?: string;
  actor?: string;
  reason?: string;
  created_at?: string;
  expires_at?: string;
  status?: string;
  [key: string]: unknown;
}

/** POST /guardrails/approvals 请求体 */
export interface ApprovalCreateRequest {
  tool: string;
  args?: Record<string, unknown>;
  role?: string;
  department?: string;
  isAdmin?: boolean;
  reason?: string;
}

/** POST /guardrails/approvals/{ticket_id}/approve 请求体 */
export interface ApprovalApproveRequest {
  role?: string;
  department?: string;
  isAdmin?: boolean;
}

/** 单条审计记录 */
export interface GuardAuditItem {
  time?: string;
  actor?: string;
  role?: string;
  tool?: string;
  allowed?: boolean;
  level?: GuardLevel;
  reason?: string;
  scope?: Record<string, unknown>;
  ticket_id?: string | null;
  latency_ms?: number;
  detail?: string;
  [key: string]: unknown;
}

/** GET /guardrails/audit 返回结构 */
export interface GuardAuditResponse {
  items?: GuardAuditItem[];
}

/** 获取策略矩阵 */
export function getPolicies(): Promise<GuardPoliciesResponse> {
  return guardClient.get<GuardPoliciesResponse>('/guardrails/policies').then((r) => r.data);
}

/** 在线校验：按给定身份对一次工具调用做决策 */
export function checkTool(payload: GuardCheckRequest): Promise<GuardDecision> {
  return guardClient.post<GuardDecision>('/guardrails/check', payload).then((r) => r.data);
}

/** 创建审批单 */
export function createApproval(payload: ApprovalCreateRequest): Promise<ApprovalTicket> {
  return guardClient.post<ApprovalTicket>('/guardrails/approvals', payload).then((r) => r.data);
}

/** 审批指定审批单 */
export function approveApproval(
  ticketId: string,
  payload: ApprovalApproveRequest,
): Promise<ApprovalTicket> {
  return guardClient
    .post<ApprovalTicket>(`/guardrails/approvals/${encodeURIComponent(ticketId)}/approve`, payload)
    .then((r) => r.data);
}

/** 查询审计日志 */
export function getAudit(limit = 100): Promise<GuardAuditResponse> {
  return guardClient
    .get<GuardAuditResponse>('/guardrails/audit', { params: { limit } })
    .then((r) => r.data);
}

/* ============================ 循环防护 loop-guard ============================ */

/** 死循环防护配置（config 透传后端 dict） */
export interface LoopGuardConfig {
  enabled?: boolean;
  max_steps?: number;
  max_same_tool?: number;
  max_same_args?: number;
  timeout_s?: number;
  max_output_chars?: number;
  [key: string]: unknown;
}

/** 单条告警记录 */
export interface LoopAlert {
  ts?: number;
  kind?: string;
  severity?: string;
  step?: number;
  detail?: string;
  ctx?: Record<string, unknown>;
  [key: string]: unknown;
}

/** GET /loop-guard/status 返回结构 */
export interface LoopStatusResponse {
  enabled?: boolean;
  config?: LoopGuardConfig;
  alertsPath?: string;
  recentAlerts?: LoopAlert[];
  [key: string]: unknown;
}

/** 单步模拟输入 */
export interface LoopSimStep {
  tool?: string | null;
  args?: Record<string, unknown> | string | null;
  output?: string;
}

/** POST /loop-guard/simulate 请求体 */
export interface LoopSimulateRequest {
  steps?: LoopSimStep[];
}

/** 检测信号（LoopSignal.to_dict） */
export interface LoopSignalInfo {
  kind?: string;
  detail?: string;
  step?: number;
  severity?: string;
  ts?: number;
  [key: string]: unknown;
}

/** 恢复策略 */
export interface LoopRecovery {
  action?: string;
  message?: string;
  [key: string]: unknown;
}

/** 单条模拟信号结果 */
export interface LoopSignalResult {
  step?: number;
  signal?: LoopSignalInfo;
  recovery?: LoopRecovery;
  abort?: boolean;
  [key: string]: unknown;
}

/** POST /loop-guard/simulate 返回结构 */
export interface LoopSimulateResponse {
  enabled?: boolean;
  signals?: LoopSignalResult[];
  snapshot?: Record<string, unknown>;
  [key: string]: unknown;
}

/** 获取循环防护状态 + 最近告警 */
export function getLoopStatus(): Promise<LoopStatusResponse> {
  return guardClient.get<LoopStatusResponse>('/loop-guard/status').then((r) => r.data);
}

/** 回放步骤，模拟死循环检测 */
export function simulateLoop(payload: LoopSimulateRequest): Promise<LoopSimulateResponse> {
  return guardClient.post<LoopSimulateResponse>('/loop-guard/simulate', payload).then((r) => r.data);
}

/* ============================ RAG 质检 rag-guard ============================ */

/** 意图识别结果 */
export interface IntentResult {
  intent?: string;
  confidence?: number;
  signals?: string[];
  source?: string;
  rewritten_query?: string;
  [key: string]: unknown;
}

/** 单个术语 */
export interface TermItem {
  term?: string;
  kind?: string;
  matched?: string;
  confidence?: number;
  source?: string;
  status?: string;
  [key: string]: unknown;
}

/** 术语识别结果 */
export interface TermsResult {
  terms?: TermItem[];
  needs_review?: boolean;
  review_prompt?: string;
  [key: string]: unknown;
}

/** POST /rag-guard/terms/confirm 请求体 */
export interface TermsConfirmRequest {
  terms?: TermItem[];
  decisions?: Record<string, unknown>;
}

/** 术语确认结果 */
export interface TermsConfirmResult {
  terms?: TermItem[];
  [key: string]: unknown;
}

/** 四层校验明细 */
export interface VerifyChecks {
  citation?: {
    ok?: boolean;
    citations?: string[];
    bad?: string[];
    [key: string]: unknown;
  };
  sentence?: {
    supported?: number;
    total?: number;
    score?: number;
    details?: { sentence?: string; overlap?: number }[];
    [key: string]: unknown;
  };
  number?: {
    total?: number;
    unsupported?: (string | number)[];
    score?: number;
    [key: string]: unknown;
  };
  refusal?: {
    context_irrelevant?: boolean;
    violation?: boolean;
    question_context_overlap?: number;
    [key: string]: unknown;
  };
  [key: string]: unknown;
}

/** 防幻觉校验结果（verify_answer） */
export interface VerifyResult {
  faithful?: boolean;
  score?: number;
  unsupported_sentences?: string[];
  citations_ok?: boolean;
  checks?: VerifyChecks;
  [key: string]: unknown;
}

/** POST /rag-guard/verify 请求体 */
export interface VerifyRequest {
  answer?: string;
  contexts?: unknown[];
  question?: string;
}

/** 语料审核单文件结果 */
export interface CorpusReviewItem {
  file_name?: string;
  score?: number;
  issues?: { level?: string; type?: string; detail?: string; [key: string]: unknown }[];
  verdict?: string;
  [key: string]: unknown;
}

/** 语料审核汇总 */
export interface CorpusReviewSummary {
  total?: number;
  passed?: number;
  warned?: number;
  rejected?: number;
  items?: CorpusReviewItem[];
  [key: string]: unknown;
}

/** GET /rag-guard/corpus-review 返回结构 */
export interface CorpusReviewResult {
  summary?: CorpusReviewSummary;
  report?: string;
  [key: string]: unknown;
}

/** POST /rag-guard/parse 请求体 */
export interface ParseRequest {
  file?: string;
}

/** 意图识别 */
export function classifyIntent(question: string): Promise<IntentResult> {
  return guardClient.post<IntentResult>('/rag-guard/intent', { question }).then((r) => r.data);
}

/** 术语识别 */
export function extractTerms(text: string): Promise<TermsResult> {
  return guardClient.post<TermsResult>('/rag-guard/terms', { text }).then((r) => r.data);
}

/** 术语人工确认（确认/纠正/删除） */
export function confirmTerms(payload: TermsConfirmRequest): Promise<TermsConfirmResult> {
  return guardClient.post<TermsConfirmResult>('/rag-guard/terms/confirm', payload).then((r) => r.data);
}

/** 防幻觉校验 */
export function verifyAnswer(payload: VerifyRequest): Promise<VerifyResult> {
  return guardClient.post<VerifyResult>('/rag-guard/verify', payload).then((r) => r.data);
}

/** 降级答案（校验不通过时返回拒答话术） */
export interface GuardAnswerResult {
  blocked: boolean;
  reason?: string;
  answer?: string;
}

/** POST /rag-guard/guard：校验并给出可直接展示的最终答案（blocked 时为拒答话术） */
export function guardAnswer(payload: VerifyRequest): Promise<GuardAnswerResult> {
  return guardClient.post<GuardAnswerResult>('/rag-guard/guard', payload).then((r) => r.data);
}

/** 知识库语料审核 */
export function getCorpusReview(): Promise<CorpusReviewResult> {
  return guardClient.get<CorpusReviewResult>('/rag-guard/corpus-review').then((r) => r.data);
}

/** 结构化解析（文本 + 表格 + 图片 + 元信息） */
export function parseFile(payload: ParseRequest): Promise<Record<string, unknown>> {
  return guardClient.post<Record<string, unknown>>('/rag-guard/parse', payload).then((r) => r.data);
}

/* ============================ RAG 质检 · 上下文压缩 ============================ */

/** POST /rag-guard/compress 请求体 */
export interface CompressRequest {
  text: string;
  tool?: string;
  kind?: string;
  budget?: number;
  allowCache?: boolean;
  allowSubagent?: boolean;
  [key: string]: unknown;
}

/** 上下文压缩结果 */
export interface CompressResult {
  level?: string;
  original_chars?: number;
  compressed_chars?: number;
  ratio?: number;
  cache_id?: string | null;
  notes?: string[];
  text?: string;
  [key: string]: unknown;
}

/** POST /rag-guard/compress-context 请求体 */
export interface CompressContextRequest {
  retrieval?: string;
  tool?: string;
  history?: string;
  totalBudget?: number;
  [key: string]: unknown;
}

/** 整体装配压缩结果 */
export interface CompressContextResult {
  budget?: number;
  texts?: Record<string, string>;
  stats?: Record<string, unknown>;
  total_chars?: number;
  within_budget?: boolean;
  [key: string]: unknown;
}

/** 上下文压缩：单段文本 */
export function compressText(payload: CompressRequest): Promise<CompressResult> {
  return guardClient.post<CompressResult>('/rag-guard/compress', payload).then((r) => r.data);
}

/** 上下文压缩：整体装配 */
export function compressContext(payload: CompressContextRequest): Promise<CompressContextResult> {
  return guardClient.post<CompressContextResult>('/rag-guard/compress-context', payload).then((r) => r.data);
}

/* ============================ RAG 质检 · 查询改写 ============================ */

/** POST /rag-guard/rewrite 请求体 */
export interface RewriteRequest {
  question: string;
  paths?: string[];
  [key: string]: unknown;
}

/** 单路改写结果 */
export interface RewriteVariant {
  path?: string;
  query?: string;
  [key: string]: unknown;
}

/** 查询改写结果 */
export interface RewriteResult {
  original?: string;
  variants?: RewriteVariant[];
  changed?: boolean;
  reason?: string;
  [key: string]: unknown;
}

/** POST /rag-guard/rewrite-retrieve 请求体 */
export interface RewriteRetrieveRequest {
  question: string;
  k?: number;
  topN?: number;
  paths?: string[];
  [key: string]: unknown;
}

/** 多路检索结果（含降级） */
export interface RewriteRetrieveResult {
  degraded?: boolean;
  reason?: string;
  original?: string;
  variants?: RewriteVariant[];
  per_path?: Record<string, unknown>;
  ranked?: { file_name?: string; score?: number; [key: string]: unknown }[];
  fusion?: unknown;
  k?: number;
  [key: string]: unknown;
}

/** 查询改写 */
export function rewriteQuery(payload: RewriteRequest): Promise<RewriteResult> {
  return guardClient.post<RewriteResult>('/rag-guard/rewrite', payload).then((r) => r.data);
}

/** 多路改写 + 融合检索 */
export function rewriteRetrieve(payload: RewriteRetrieveRequest): Promise<RewriteRetrieveResult> {
  return guardClient.post<RewriteRetrieveResult>('/rag-guard/rewrite-retrieve', payload).then((r) => r.data);
}

/* ============================ RAG 质检 · 意图体系 V2 ============================ */

/** 单类意图规格 */
export interface IntentSpec {
  key?: string;
  name?: string;
  definition?: string;
  triggers?: string[];
  counter_examples?: string[];
  action?: string;
  needs_retrieval?: boolean;
  priority?: number;
  [key: string]: unknown;
}

/** 意图分类表 */
export interface IntentTaxonomyResult {
  specs?: IntentSpec[];
  table?: string;
  keys?: string[];
  validation?: { ok?: boolean; issues?: string[]; [key: string]: unknown };
  [key: string]: unknown;
}

/** 意图 V2 判定结果 */
export interface IntentV2Result {
  key?: string;
  name?: string;
  confidence?: number;
  signals?: string[];
  matched_rules?: string[];
  source?: string;
  explain?: string;
  [key: string]: unknown;
}

/** 获取意图分类表 */
export function getIntentTaxonomy(): Promise<IntentTaxonomyResult> {
  return guardClient.get<IntentTaxonomyResult>('/rag-guard/intent-taxonomy').then((r) => r.data);
}

/** 意图体系 V2 判定 */
export function classifyIntentV2(question: string): Promise<IntentV2Result> {
  return guardClient.post<IntentV2Result>('/rag-guard/intent-v2', { question }).then((r) => r.data);
}

export default {
  getPolicies,
  checkTool,
  createApproval,
  approveApproval,
  getAudit,
  getLoopStatus,
  simulateLoop,
  classifyIntent,
  extractTerms,
  confirmTerms,
  verifyAnswer,
  getCorpusReview,
  parseFile,
  compressText,
  compressContext,
  rewriteQuery,
  rewriteRetrieve,
  getIntentTaxonomy,
  classifyIntentV2,
};
