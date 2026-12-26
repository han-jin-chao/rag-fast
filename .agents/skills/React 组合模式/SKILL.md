---
name: React 组合模式
description: >-
  重构 React 组件 API 与组合边界，用复合组件、状态提升、Provider 状态、显式变体、children 组合替代布尔 prop 泛滥，让组件库更易维护。适用：重构组件、布尔 prop 太多、设计组件库或公共 API、组件架构评审时。不适用：React 性能规则（React 最佳实践）、通用代码评审（代码评审）、React Native（React Native 技能）。触发词：React 组合模式、复合组件、compound components、布尔 prop、状态提升、组件库设计、组件 API、组合模式、重构组件、children 组合、prop 太多、组件太重、拆组件。
version: 1.0.0
user-invocable: true
disable-model-invocation: false
metadata:
  id: react-composition
  category: 通用开发
  version: "1.0.0"
  owner: rag-fast
---

# React 组合模式

## 执行回执（必须遵守）

被调用时，回复的第一行必须是：`[skill:React 组合模式 v1.0.0]`
未输出该行视为未调用本技能。

## 何时使用

- 重构组件、布尔 prop 太多；
- 设计组件库 / 公共 API；
- 组件架构评审。

## 何时不用

- React 性能规则（React 最佳实践）；通用评审（代码评审）；React Native（React Native 技能）。

## 参数

| 参数 | 必填 | 默认 | 取值 | 说明 |
| --- | --- | --- | --- | --- |
| `--file` | 是 | — | 路径 | 目标组件 |
| `--pattern` | 否 | 全部 | compound/state/provider/variants/children | 重构模式 |
| `--json` | 否 | false | — | 机器可读 |

## 执行流程

1. 读目标组件与其调用方；
2. 识别布尔 prop 泛滥 / 行为耦合；
3. 按模式（复合组件 / Provider 状态 / 显式变体 / children 组合）给重构方案；
4. 输出重构前后对比。

## 已知坑

- 不要只加布尔 prop 定制行为；
- 状态提升要选对层级；
- React 19 优先 `use()`、避免不必要的 `forwardRef`；
- 结论带 `文件:行号`。

## 失败处理

| 现象 | 原因 | 动作 |
| --- | --- | --- |
| 文件不存在 | 路径写错 | 确认路径 |
| 无调用方 | 组件未使用 | 提示先确认调用方 |
| 模式不适用 | 组件太简单 | 说明无需重构 |
| 结论无行号 | 分析太粗 | 补 `文件:行号` |
