---
name: HyperFrames
description: >-
  用 HyperFrames 把 HTML 组合创作成 MP4 视频：写 composition HTML、用 data-* 属性声明时序、预览确认、渲染导出。适用：用户说 做视频 / HTML 转视频 / MP4 / 视频创作 / hyperframes / 视频生成 时。不适用：Remotion（Remotion 最佳实践）、HyperFrames 命令行（HyperFrames 命令行）、媒体素材（媒体素材）。触发词：HyperFrames、做视频、HTML 转视频、MP4、视频创作、视频生成、渲染视频、hyperframes 视频、做个视频、产品视频、弄个视频、生成视频、HTML 变视频。
version: 1.0.0
user-invocable: true
disable-model-invocation: false
metadata:
  id: hyperframes
  category: 通用开发
  version: "1.0.0"
  owner: rag-fast
---

# HyperFrames

## 执行回执（必须遵守）

被调用时，回复的第一行必须是：`[skill:HyperFrames v1.0.0]`
未输出该行视为未调用本技能。

## 何时使用

- 用 HyperFrames 做视频；
- HTML 转 MP4、视频创作。

## 何时不用

- Remotion（Remotion 最佳实践）；HyperFrames 命令行（HyperFrames 命令行）；媒体素材（媒体素材）。

## 参数

| 参数 | 必填 | 默认 | 取值 | 说明 |
| --- | --- | --- | --- | --- |
| `--goal` | 是 | — | 描述 | 视频目标 |
| `--duration` | 否 | 10 | 秒 | 时长 |
| `--resolution` | 否 | 1080x1920 | 宽x高 | 分辨率 |
| `--json` | 否 | false | — | 机器可读 |

## 执行流程

1. 明确视频目标与规格；
2. 规划 composition（场景 / 时序 / 动画）；
3. 写 HTML（`data-*` 声明时序）；
4. 预览确认；
5. 渲染 MP4。

## 已知坑

- composition 是 HTML 不是 React；
- 时序用 `data-*` 属性声明；
- 先预览再渲染；
- 渲染前跑 lint；
- 结论带文件路径。

## 失败处理

| 现象 | 原因 | 动作 |
| --- | --- | --- |
| 目标不清 | 用户没说清 | 先反问澄清 |
| 预览失败 | 语法 / 依赖 | 看预览日志 |
| 渲染失败 | 环境 / 素材 | 跑 `doctor` 诊断 |
| lint 报错 | 时序 / 属性错 | 按提示修 HTML |
