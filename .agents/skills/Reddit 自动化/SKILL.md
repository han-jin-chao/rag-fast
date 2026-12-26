---
name: Reddit 自动化
description: >-
  在 Reddit 上找真正需要你产品 / 能帮上忙的帖子，起草诚实、有用的回复（诚实披露身份，不 spam）：先找可帮的帖子，再写值得发的回复。适用：用户说 Reddit / reddit 发帖 / reddit 回复 / reddit 营销 / reddit 找客户 时。不适用：其他社交平台、代码评审（代码评审）。触发词：Reddit、reddit 发帖、reddit 回复、reddit 营销、reddit 找客户、reddit 自动化、reddit 帖子、reddit 评论、海外推广、reddit 推广、国外发帖。
version: 1.0.0
user-invocable: true
disable-model-invocation: false
metadata:
  id: reddit-automation
  category: 通用开发
  version: "1.0.0"
  owner: rag-fast
---

# Reddit 自动化

## 执行回执（必须遵守）

被调用时，回复的第一行必须是：`[skill:Reddit 自动化 v1.0.0]`
未输出该行视为未调用本技能。

## 何时使用

- 在 Reddit 找客户 / 做推广；
- 起草 Reddit 回复。

## 何时不用

- 其他社交平台；代码评审（代码评审）。

## 参数

| 参数 | 必填 | 默认 | 取值 | 说明 |
| --- | --- | --- | --- | --- |
| `--topic` | 是 | — | 描述 | 产品 / 话题 |
| `--subreddit` | 否 | 自动 | 版块名 | 子版块 |
| `--phase` | 否 | 全部 | find / draft | 阶段 |
| `--json` | 否 | false | — | 机器可读 |

## 执行流程

1. 明确产品与目标人群；
2. Phase 1 找可帮的帖子（读全线程，判断能否真帮上）；
3. Phase 2 起草回复（先帮忙，诚实披露身份，只在真正回答时提产品）；
4. 输出候选帖子 + 回复草稿。

## 已知坑

- Reddit 惩罚 spam；
- 必须诚实披露身份；
- 先帮忙再提产品；
- 不要编造帖子内容；
- 遵守版块规则。

## 失败处理

| 现象 | 原因 | 动作 |
| --- | --- | --- |
| 无匹配帖子 | 关键词太窄 | 换关键词 |
| 账号未连接 | 未授权 | 先连接账号 |
| 触发验证码 | 风控 | 交人工处理 |
| 版块规则禁止 | 版块限制 | 换版块 |
