import type { ReactNode } from 'react';

/**
 * 智能问答共享逻辑：类型、文件名别名识别、常量。
 *
 * 从旧 Chat.tsx 原样迁移，桌面页与移动页共用，保证「回答正文里的来源文件」
 * 识别口径一致（含空格 / 括号 / 反引号 / 短名都能命中）。
 */

/** 文件名在文本中的命中区间 */
export interface NameHit {
  start: number;
  end: number;
  /** 规范文件名（用于预览请求） */
  name: string;
  /** 文本中实际出现的形式（可能是短名，用于展示） */
  display: string;
}

/** 工具调用轨迹（实时事件与历史 trace 共用） */
export interface ToolTrace {
  step?: number;
  name?: string;
  args?: string;
  preview?: string;
  result?: string;
  mode?: string;
  reason?: string;
  warn?: string;
  valid?: boolean;
  /** 多 Agent 协作：角色名（调度/检索/撰写/评审） */
  agent?: string;
  /** 多 Agent 协作：事件类型（dispatch / agent_start / agent_end / tool） */
  kind?: string;
  /** 多 Agent 协作：事件文本 */
  text?: string;
  /** 多 Agent 协作：调度决策的下一跳 */
  next?: string;
  /** 命中的企业技能名称 / 版本（历史消息回显用） */
  skillName?: string;
  skillVersion?: string;
}

/** 页面本地消息结构（历史消息 + 流式消息统一渲染） */
export interface LocalMessage {
  key: string;
  role: 'user' | 'assistant';
  content: string;
  tools: ToolTrace[];
  /** 用户本轮附带的附件名（仅本地展示） */
  attachments?: string[];
  streaming?: boolean;
  /** 评测轨迹 id（评测模式开启时由后端回传/回填） */
  traceId?: number;
  /** 该轨迹是否已沉淀为用例 */
  promoted?: boolean;
  /** 该轮用户问题（仅 assistant 消息，用于沉淀用例时展示） */
  question?: string;
  /** 本轮命中的企业技能（用于在回答上方显示「已加载技能」标签） */
  skill?: { name: string; version: string };
}

/** 文件预览返回体 */
export interface DocumentPreview {
  fileName: string;
  content: string;
  format: string;
  truncated: boolean;
  source: string;
}

/** 允许作为问答附件的类型：图片 + 文档 */
export const ATTACH_ACCEPT =
  '.png,.jpg,.jpeg,.gif,.webp,.bmp,.txt,.md,.csv,.docx,.pdf,.xlsx,.xls,.pptx';
/** 单附件上限，与后端 /attachments 保持一致 */
export const MAX_ATTACH_BYTES = 15 * 1024 * 1024;
export const MAX_ATTACH_COUNT = 5;

/** 多 Agent 事件类型 → 中文说明 */
export const MA_KIND_LABELS: Record<string, string> = {
  dispatch: '任务分发',
  agent_start: '角色开始',
  agent_end: '角色完成',
  tool: '取证/工具',
  warn: '告警',
};

/** 工具名 → 中文说明（未收录的工具按原名展示） */
export const TOOL_LABELS: Record<string, string> = {
  search_meter_kb: '检索知识库',
  list_related_files: '查找相关资料文件',
  search_fault_cases: '检索故障案例',
  check_protocol_frame: '校验 DL/T 报文',
  compare_documents: '对比文档内容',
};

let msgSeq = 0;
export const nextKey = () => `msg-${Date.now()}-${msgSeq++}`;

/** 由完整文件名派生短名别名：如 国网DK93改动说明V207250.docx → V207250.docx */
export function aliasesOf(name: string): string[] {
  const m = /^(.*?)(\.[A-Za-z0-9]+)$/.exec(name);
  if (!m) return [];
  const stem = m[1];
  const ext = m[2];
  return stem
    .split(/[^A-Za-z0-9]+/)
    .filter((t) => t.length >= 4)
    .map((t) => t + ext);
}

/** 别名/完整名 → 规范文件名，供回答正文精确匹配（含空格、括号、反引号也能命中） */
export function buildAliasMap(names: string[]): Map<string, string> {
  const map = new Map<string, string>();
  for (const name of names) {
    if (!map.has(name)) map.set(name, name);
    for (const a of aliasesOf(name)) {
      if (!map.has(a)) map.set(a, name);
    }
  }
  return map;
}

/** 短名需要独立边界，避免把 V207250.docx 命中到更长文件名的中间 */
function hasAliasBoundary(text: string, start: number, len: number): boolean {
  const before = start > 0 ? text[start - 1] : '';
  const after = text[start + len] || '';
  return !/[A-Za-z0-9\u4e00-\u9fa5]/.test(before) && !/[A-Za-z0-9]/.test(after);
}

export function findFileNames(text: string, dict: Map<string, string>): NameHit[] {
  if (!text || !dict.size) return [];
  const aliases = [...dict.keys()].sort((a, b) => b.length - a.length);
  const hits: NameHit[] = [];
  for (const alias of aliases) {
    const canonical = dict.get(alias) ?? alias;
    let idx = text.indexOf(alias);
    while (idx !== -1) {
      if (alias === canonical || hasAliasBoundary(text, idx, alias.length)) {
        hits.push({ start: idx, end: idx + alias.length, name: canonical, display: alias });
      }
      idx = text.indexOf(alias, idx + alias.length);
    }
  }
  hits.sort((a, b) => a.start - b.start || b.end - a.end);
  const out: NameHit[] = [];
  let last = -1;
  for (const h of hits) {
    if (h.start >= last) {
      out.push(h);
      last = h.end;
    }
  }
  return out;
}

/** 把命中到的文件名替换为可点击链接；同时吃掉包围的反引号，避免落进行内代码块 */
export function linkifySources(text: string, dict: Map<string, string>): string {
  const hits = findFileNames(text, dict);
  if (!hits.length) return text;
  let out = '';
  let cursor = 0;
  for (const h of hits) {
    let start = h.start;
    let end = h.end;
    while (start > cursor && '`*_~'.includes(text[start - 1])) start -= 1;
    if (end < text.length && '`*_~'.includes(text[end])) end += 1;
    out += text.slice(cursor, start);
    out += `[${h.display}](preview:${encodeURIComponent(h.name)})`;
    cursor = end;
  }
  out += text.slice(cursor);
  return out;
}

/** 取 code 组件 children 的纯文本 */
export function childrenToText(children: ReactNode): string {
  if (typeof children === 'string') return children;
  if (Array.isArray(children)) return children.map(childrenToText).join('');
  return '';
}
