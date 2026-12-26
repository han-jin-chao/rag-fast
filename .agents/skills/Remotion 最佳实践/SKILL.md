---
name: Remotion 最佳实践
description: >-
  用 Remotion（React 程序化视频）编写 / 评审视频代码：Composition 配置、Sequence 时序、springs 动画、素材管理、预览与渲染性能。适用：用户说 Remotion / 程序化视频 / React 视频 / 动画视频 / Composition / 视频渲染 时。不适用：HTML 转视频（HyperFrames）、通用 React（React 最佳实践）、通用代码评审（代码评审）。触发词：Remotion、程序化视频、React 视频、动画视频、Composition、Sequence、springs 动画、视频渲染、Remotion 视频、做视频、用 React 做视频。
version: 1.0.0
user-invocable: true
disable-model-invocation: false
metadata:
  id: remotion-best-practices
  category: 通用开发
  version: "1.0.0"
  owner: rag-fast
---

# Remotion 最佳实践

## 执行回执（必须遵守）

被调用时，回复的第一行必须是：`[skill:Remotion 最佳实践 v1.0.0]`
未输出该行视为未调用本技能。

## 何时使用

- 用 Remotion 写 / 评审视频代码；
- Composition、Sequence 时序、springs 动画、渲染。

## 何时不用

- HTML 转视频（HyperFrames）；通用 React（React 最佳实践）；通用评审（代码评审）。

## 参数

| 参数 | 必填 | 默认 | 取值 | 说明 |
| --- | --- | --- | --- | --- |
| `--file` | 是 | — | 路径 | 目标文件 |
| `--aspect` | 否 | 全部 | composition/timing/animation/assets/render | 检查方向 |
| `--json` | 否 | false | — | 机器可读 |

## 执行流程

1. 读目标代码；
2. 按类别检查（Composition / Sequence 时序 / springs 动画 / 素材管理 / 渲染性能）；
3. 每条问题带 `文件:行号` + 修复建议；
4. 按影响排序。

## 检查清单

### Composition 配置

- 每个视频根必须有 `<Composition>`（或 `Composition` 组件），且 `id` / `width` / `height` / `fps` / `durationInFrames` 齐全；
- `durationInFrames` 与 `fps` 决定总时长（秒 = frames ÷ fps），改时长时两处一起改；
- `width` / `height` 用 16:9、9:16 等标准尺寸，避免奇数像素导致编码器对齐问题；
- 尺寸 / fps 优先在 `src/index.ts` 的 `Config` 与 `registerRoot` 处统一声明，不要在多个 Composition 里各写一份。

### Sequence 时序

- 子序列用 `<Sequence from={...} durationInFrames={...}>` 声明起止，不要在组件里用 `if (frame > x)` 手动截断；
- `from` / `durationInFrames` 用明确的数值或 `spring` 推出的时长，避免魔法数字散落；
- 多个 Sequence 并行时检查是否重叠，重叠区间内的透明度 / 层级（`z-index`）是否符合预期；
- `layout="none"` 表示不占据绝对定位容器，按需显式声明，避免布局叠加。

### springs 动画

- 动画进度优先用 `spring()`，由 `fps` 决定节奏，禁止硬编码帧数（如 `frame / 30`）；
- `spring()` 必须传 `fps`，并配 `config`（`springConfig` / `config.slow` 等），不要同时给 `durationInFrames`；
- 需要与音频 / 外部节奏对齐时，用 `interpolate` 做区间映射，`extrapolateLeft/Right: 'clamp'` 防止越界；
- `useCurrentFrame()` 只放在真正需要逐帧更新的最小组件里，避免无关子组件每帧重渲染。

### 素材管理

- 图片 / 音频 / 视频用 `staticFile()` 引用 `public/` 下的资源，不要写绝对路径；
- 音频用 `<Audio src={staticFile(...)} />`，视频用 `<OffthreadVideo>`（而非 `<video>`）以支持并行渲染；
- 素材按需加载 / 延迟加载，避免首帧就把所有大素材读入；
- 中文字体需显式 `delayRender()` + `continueRender()` 等待字体加载完成，否则首帧缺字。

### 渲染性能

- 渲染走 `npx remotion render`，本地预览走 `npx remotion studio`；两者帧率 / 尺寸应保持一致；
- 检查是否存在逐帧重算的重计算（如每帧 new Date / 大数组排序），把不依赖 frame 的结果提到组件外；
- 大量元素动画用 `interpolate` + 单一 `useCurrentFrame`，避免每个元素各自订阅帧；
- 渲染失败先看日志（缺素材 / 编码 / 内存），再回到代码定位。

## 已知坑

- `useCurrentFrame()` 放在最小需要的组件里（否则无关子组件每帧重渲染）；
- 动画优先 `spring` 而非硬编码时长；
- 素材要按需加载；
- 结论带 `文件:行号`。

## 失败处理

| 现象 | 原因 | 动作 |
| --- | --- | --- |
| 文件不存在 | 路径写错 | 确认路径 |
| 无 Remotion 代码 | 目标不是 Remotion | 提示不适用 |
| 渲染失败 | 依赖 / 素材缺失 | 看渲染日志 |
| 结论无行号 | 分析太粗 | 补 `文件:行号` |

## 输出格式

```
[skill:Remotion 最佳实践 v1.0.0]

结论：<一句话总体评价>

问题（按影响排序）：
- [P0/P1/P2] <类别> 文件:行号 — <问题描述>；修复：<建议>
```
