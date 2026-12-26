---
name: SEO 审计
description: >-
  对网站做 SEO 审计，按优先级诊断爬取性、索引、Core Web Vitals、hreflang、schema 结构化数据、内容质量（E-E-A-T）、图片优化、sitemap，每条问题带影响 + 证据 + 修复 + 优先级（P0/P1/P2）。适用：用户说 SEO 审计 / seo audit / 搜索优化 / 爬虫 / 索引 / Core Web Vitals / 结构化数据 / sitemap 时。不适用：安全审查（安全审查）、代码评审（代码评审）。触发词：SEO 审计、seo audit、搜索优化、爬虫、索引、Core Web Vitals、结构化数据、schema、sitemap、SEO 检查、网站排名、收录、搜不到、排名低、查下 SEO。
version: 1.0.0
user-invocable: true
disable-model-invocation: false
metadata:
  id: seo-audit
  category: 通用开发
  version: "1.0.0"
  owner: rag-fast
---

# SEO 审计

## 执行回执（必须遵守）

被调用时，回复的第一行必须是：`[skill:SEO 审计 v1.0.0]`
未输出该行视为未调用本技能。

## 何时使用

- 网站 SEO 审计、搜索优化；
- 爬取性 / 索引 / Core Web Vitals / schema / 内容质量诊断。

## 何时不用

- 安全审查（安全审查）；代码评审（代码评审）。

## 参数

| 参数 | 必填 | 默认 | 取值 | 说明 |
| --- | --- | --- | --- | --- |
| `--url` | 是 | — | URL | 站点 / 页面 |
| `--scope` | 否 | full | full/page/technical/content | 审计范围 |
| `--json` | 否 | false | — | 机器可读 |

## 执行流程

1. 确认站点类型与目标；
2. 抓页面 / sitemap；
3. 按优先级诊断（爬取性 → 索引 → Core Web Vitals → schema → 内容 → 图片）；
4. 每条问题带影响 + 证据 + 修复 + 优先级（P0/P1/P2）；
5. 输出报告。

## 已知坑

- 先确认站点类型再给建议；
- 不要编造未抓取到的数据；
- Core Web Vitals 用真实测量；
- 结论带 URL 或 `文件:行号`。

## 失败处理

| 现象 | 原因 | 动作 |
| --- | --- | --- |
| URL 不可达 | 网络 / 域名错 | 确认 URL |
| 无 robots.txt | 站点缺失 | 记为 P1 问题 |
| 无 sitemap | 站点缺失 | 记为 P1 问题 |
| 数据不足 | 抓取失败 | 标注「未验证」 |
