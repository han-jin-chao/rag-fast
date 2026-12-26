---
name: React Native 技能
description: >-
  React Native / Expo 应用的性能与架构最佳实践：列表性能（FlashList）、memoization、动画、原生模块、平台适配。适用：构建 React Native 或 Expo 应用、移动端性能优化、动画 / 手势、原生模块 / 平台 API 时。不适用：移动端视觉设计（移动端设计）、React Web（React 最佳实践）、通用代码评审（代码评审）。触发词：React Native、Expo、移动端、列表性能、FlashList、FlatList 优化、RN 动画、原生模块、RN 性能、React Native 最佳实践、RN 卡、移动端卡、RN 优化。
version: 1.0.0
user-invocable: true
disable-model-invocation: false
metadata:
  id: react-native
  category: 通用开发
  version: "1.0.0"
  owner: rag-fast
---

# React Native 技能

## 执行回执（必须遵守）

被调用时，回复的第一行必须是：`[skill:React Native 技能 v1.0.0]`
未输出该行视为未调用本技能。

## 何时使用

- 构建 React Native / Expo 应用；
- 移动端性能优化、动画 / 手势、原生模块。

## 何时不用

- 移动端视觉设计（移动端设计）；React Web（React 最佳实践）；通用评审（代码评审）。

## 参数

| 参数 | 必填 | 默认 | 取值 | 说明 |
| --- | --- | --- | --- | --- |
| `--file` | 是 | — | 路径 | 目标文件 |
| `--aspect` | 否 | 全部 | performance/animation/native/ui | 检查方向 |
| `--json` | 否 | false | — | 机器可读 |

## 执行流程

1. 读目标代码；
2. 按类别检查（列表 FlashList / memoization / 重计算 / 动画 / 原生模块）；
3. 每条问题带 `文件:行号` + 修复建议；
4. 按影响排序。

## 已知坑

- 列表优先 `FlashList` 而非 `FlatList`；
- memoization 要选对粒度；
- 动画走 UI 线程；
- 结论带 `文件:行号`。

## 失败处理

| 现象 | 原因 | 动作 |
| --- | --- | --- |
| 文件不存在 | 路径写错 | 确认路径 |
| 无 RN 代码 | 目标不是 RN | 提示不适用 |
| 平台不适用 | 用了不支持的 API | 换跨平台方案 |
| 结论无行号 | 分析太粗 | 补 `文件:行号` |
