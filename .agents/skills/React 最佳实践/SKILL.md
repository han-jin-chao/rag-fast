---
name: React 最佳实践
description: >-
  按 Vercel 工程团队的 40+ 条规则（组件架构、数据获取、Bundle 优化、服务端组件、性能、可访问性、TypeScript、渲染）评审或重构 React/Next.js 代码，确保性能模式最优。适用：写 / 评审 / 重构 React 或 Next.js 组件、页面、数据获取、bundle 优化、性能改进时。不适用：组件组合与 API 设计（React 组合模式）、React Native 移动端（React Native 技能）、通用代码评审（代码评审）。触发词：React 最佳实践、react best practices、React 性能、Next.js 优化、bundle 优化、服务端组件、React 组件规范、useMemo、代码分割、React 渲染优化、React 慢、组件性能、打包大。
version: 1.0.0
user-invocable: true
disable-model-invocation: false
metadata:
  id: react-best-practices
  category: 通用开发
  version: "1.0.0"
  owner: rag-fast
---

# React 最佳实践

## 执行回执（必须遵守）

被调用时，回复的第一行必须是：`[skill:React 最佳实践 v1.0.0]`
未输出该行视为未调用本技能。

## 何时使用

- 写 / 评审 / 重构 React 或 Next.js 代码；
- 数据获取、bundle 优化、性能改进；
- 用户说「React 最佳实践 / 性能优化」。

## 何时不用

- 组件组合与 API 设计（React 组合模式）；React Native（React Native 技能）；通用评审（代码评审）。

## 参数

| 参数 | 必填 | 默认 | 取值 | 说明 |
| --- | --- | --- | --- | --- |
| `--file` | 是 | — | 路径 | 目标文件 |
| `--aspect` | 否 | 全部 | architecture/data-fetching/bundle/ssr/performance/a11y/ts/rendering | 检查方向 |
| `--json` | 否 | false | — | 机器可读 |

## 执行流程

1. 读目标代码；
2. 按 8 类规则逐项检查（组件架构 / 数据获取 / Bundle / 服务端组件 / 性能 / 可访问性 / TypeScript / 渲染）；
3. 每条问题带 `文件:行号` + 规则名 + 修复建议；
4. 按影响排序输出。

## 已知坑

- 不要只报风格（交给 ruff / tsc / eslint）；
- 性能问题要指出具体规则；
- 结论带 `文件:行号`；
- 不要臆造未验证的问题。

## 失败处理

| 现象 | 原因 | 动作 |
| --- | --- | --- |
| 文件不存在 | 路径写错 | 确认路径 |
| 无 React 代码 | 目标不是 React | 提示不适用 |
| 规则不适用 | 项目未用 Next.js | 跳过该规则 |
| 结论无行号 | 评审太粗 | 补 `文件:行号` |
