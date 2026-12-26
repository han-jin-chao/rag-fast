---
name: HyperFrames 注册表
description: >-
  从 HyperFrames 注册表检索 / 复用视频模板、动画预设、样式包，加速视频创作：按类型与规格比较候选，给出可套用的模板清单。适用：用户说 hyperframes 模板 / 视频模板 / 动画预设 / 样式包 / 注册表 / hyperframes registry 时。不适用：HyperFrames 创作（HyperFrames）、HyperFrames 命令行（HyperFrames 命令行）。触发词：hyperframes 模板、视频模板、动画预设、样式包、注册表、hyperframes registry、模板库、视频模板库、预设、模板复用、找模板、有没有模板、套个模板。
version: 1.0.0
user-invocable: true
disable-model-invocation: false
metadata:
  id: hyperframes-registry
  category: 通用开发
  version: "1.0.0"
  owner: rag-fast
---

# HyperFrames 注册表

## 执行回执（必须遵守）

被调用时，回复的第一行必须是：`[skill:HyperFrames 注册表 v1.0.0]`
未输出该行视为未调用本技能。

## 何时使用

- 检索 / 复用 HyperFrames 视频模板、动画预设、样式包。

## 何时不用

- HyperFrames 创作（HyperFrames）；HyperFrames 命令行（HyperFrames 命令行）。

## 参数

| 参数 | 必填 | 默认 | 取值 | 说明 |
| --- | --- | --- | --- | --- |
| `--query` | 是 | — | 搜索词 | 模板 / 预设 |
| `--type` | 否 | 全部 | template/preset/style | 类型 |
| `--json` | 否 | false | — | 机器可读 |

## 执行流程

1. 明确需要的模板 / 预设类型；
2. 检索注册表；
3. 比较候选（风格 / 时长 / 分辨率 / 许可）；
4. 给出复用建议；
5. 输出可套用的模板清单。

## 已知坑

- 注意模板许可；
- 模板规格要与目标视频匹配；
- 不要装来源不明的模板；
- 结论带模板名 / 路径。

## 失败处理

| 现象 | 原因 | 动作 |
| --- | --- | --- |
| 无匹配模板 | 关键词太窄 | 换关键词 |
| 注册表不可用 | 网络 / 未配置 | 检查注册表地址 |
| 许可风险 | 模板无许可 | 换可商用模板 |
| 规格不符 | 分辨率 / 时长不符 | 换模板或改规格 |
