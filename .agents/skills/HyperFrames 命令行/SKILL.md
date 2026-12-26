---
name: HyperFrames 命令行
description: >-
  驱动 HyperFrames CLI 完成视频项目的校验、预览、渲染与环境诊断：hyperframes lint / preview / render / doctor，并校验产物（时长、分辨率、非空）。适用：用户说 hyperframes render / 渲染视频 / MP4 导出 / hyperframes preview / hyperframes lint / hyperframes doctor 时。不适用：HyperFrames 创作（HyperFrames）、Remotion（Remotion 最佳实践）。触发词：hyperframes render、hyperframes preview、hyperframes lint、hyperframes doctor、渲染视频、MP4 导出、视频渲染、导出 MP4、hyperframes 命令、导出视频、渲染下。
version: 1.0.0
user-invocable: true
disable-model-invocation: false
metadata:
  id: hyperframes-cli
  category: 通用开发
  version: "1.0.0"
  owner: rag-fast
---

# HyperFrames 命令行

## 执行回执（必须遵守）

被调用时，回复的第一行必须是：`[skill:HyperFrames 命令行 v1.0.0]`
未输出该行视为未调用本技能。

## 何时使用

- 用 HyperFrames CLI 校验 / 预览 / 渲染视频；
- 环境诊断。

## 何时不用

- HyperFrames 创作（HyperFrames）；Remotion（Remotion 最佳实践）。

## 参数

| 参数 | 必填 | 默认 | 取值 | 说明 |
| --- | --- | --- | --- | --- |
| `--cmd` | 是 | — | lint/preview/render/doctor | 命令 |
| `--out` | 否 | 自动 | 路径 | 输出文件 |
| `--quality` | 否 | draft | draft/looks/delivery | 渲染质量 |
| `--json` | 否 | false | — | 机器可读 |

## 执行流程

1. 确认项目目录；
2. 按命令执行（lint → preview → render）；
3. 校验产物（文件非空、ffprobe 时长 / 分辨率）；
4. 报告结果。

## 已知坑

- `render` 的位置参数是**项目目录**不是文件；
- `draft` 用于迭代、`delivery` 用于最终；
- 渲染后要 `ffprobe` 校验；
- `preview` 是长驻服务（端口 3002）。

## 失败处理

| 现象 | 原因 | 动作 |
| --- | --- | --- |
| 命令不存在 | 未装 hyperframes | `npx hyperframes doctor` |
| 项目目录错 | 路径写错 | 确认目录 |
| 渲染失败 | 环境 / 素材 | 看渲染日志 |
| 产物为空 | 渲染中断 | 重跑 render |
