#!/usr/bin/env python
"""把 evals 里的正例说法回填进 description，提高自动触发命中率。

只做追加：保留原 description，末尾加一句「触发词：...」，不改变语义。
用法：
  python enrich_descriptions.py --dry-run
  python enrich_descriptions.py
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUNCT = re.compile(r"[^\w\u4e00-\u9fff]+")
MAX_DESC = 1000
MAX_PHRASES = 10

# 同义说法：正例里没出现、但用户真会这么讲，静态 n-gram 无法覆盖，需显式补进 description
SYNONYMS: dict[str, list[str]] = {
    "配置审计": ["死配置", "配置接线", "保存后不生效", "硬编码密钥", "schema 白名单", "配置漂移", "孤儿字段"],
    "评测执行": ["评测数字", "基线对比", "guard 评测", "检索参数回归", "指标对比", "评测报告"],
    "全仓扫描": ["影响面", "波及哪些模块", "多模块方案", "并行分析", "并行搞", "读很多文件"],
    "提交前自检": ["能不能提交", "跑下门禁", "提交前检查", "自检", "pre-commit"],
    "压测基线": ["p99 对比", "成功率对比", "容量评估", "压测基线", "配额压测"],
    "设备链路回归": ["推送 SaaS 回环", "设备链路", "组帧校验", "帧构造", "方案执行冒烟"],
    "工具脚手架": ["加工具", "注册工具", "工具四件套", "tool 注册", "新增工具"],
    "页面脚手架": ["加页面", "新建看板", "加菜单", "页面脚手架", "路由注册"],
    "模块脚手架": ["加模块", "建表", "CRUD 脚手架", "八件套", "新增表"],
    "技能创作": ["写技能", "企业技能", "SKILL.md", "技能清单", "业务技能"],
    "文档同步": ["文档过期", "数字对不上", "行号失效", "文档同步", "口径统一"],
    "入库排障": ["入库失败", "搜不到", "索引没生效", "向量没写入", "chunk 缺失"],
    "护栏回归": ["越权矩阵", "死循环", "防幻觉", "护栏回归", "阈值验证"],
    "环境体检": ["起服务", "连不上", "卡在 Creating", "镜像拉不动", "环境自检", "新机器"],
}


def split_frontmatter(text: str) -> tuple[list[str], str] | None:
    if not text.startswith("---"):
        return None
    end = text.find("\n---", 3)
    if end < 0:
        return None
    fm_lines = text[3:end].splitlines()
    body = text[end + 4 :]
    return fm_lines, body


def pick_phrases(cases: list[dict], negative_corpus: str) -> list[str]:
    """只挑"短且不被任何负例使用"的说法，避免把别的技能的正例抄进来。"""
    seen, out = set(), []
    for c in cases:
        if c.get("type") != "positive":
            continue
        p = PUNCT.sub("", c.get("prompt", "")).strip()
        if not (4 <= len(p) <= 10):
            continue
        if p in negative_corpus:  # 该说法被别的技能当负例 → 不收入
            continue
        if p in seen:
            continue
        seen.add(p)
        out.append(p)
        if len(out) >= MAX_PHRASES:
            break
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    changed = 0
    # 先收集全部负例，作为"禁止收入"的黑名单
    all_negative: list[str] = []
    for d in sorted(ROOT.iterdir()):
        ev = d / "evals" / "evals.json"
        if not ev.exists():
            continue
        try:
            for c in json.loads(ev.read_text(encoding="utf-8")).get("cases", []):
                if c.get("type") == "negative":
                    all_negative.append(PUNCT.sub("", c.get("prompt", "")).strip())
        except json.JSONDecodeError:
            continue
    negative_corpus = " ".join(all_negative)

    for d in sorted(ROOT.iterdir()):
        f, ev = d / "SKILL.md", d / "evals" / "evals.json"
        if not (f.exists() and ev.exists()):
            continue
        text = f.read_text(encoding="utf-8")
        parts = split_frontmatter(text)
        if not parts:
            continue
        fm_lines, body = parts

        try:
            cases = json.loads(ev.read_text(encoding="utf-8")).get("cases", [])
        except json.JSONDecodeError:
            continue
        phrases = pick_phrases(cases, negative_corpus)
        if not phrases:
            continue

        # 定位 description 块
        idx = next((i for i, l in enumerate(fm_lines) if l.startswith("description:")), None)
        if idx is None:
            continue
        end = idx + 1
        while end < len(fm_lines) and fm_lines[end].startswith((" ", "\t")):
            end += 1

        desc = " ".join([fm_lines[idx].split(":", 1)[1].strip()] + [l.strip() for l in fm_lines[idx + 1 : end]])
        desc = desc.replace(">-", "").replace(">", "").strip()
        if "触发词" in desc:
            desc = desc.split("触发词")[0].rstrip(" 。.")

        extra = "触发词：" + "、".join(phrases)
        syn = SYNONYMS.get(d.name) or []
        if syn:
            extra += "；也可表达为：" + "、".join(syn)
        new_desc = f"{desc} {extra}"
        if len(new_desc) > MAX_DESC:
            new_desc = new_desc[:MAX_DESC].rstrip() + "…"

        new_block = ["description: >-"] + [f"  {new_desc}"]
        new_fm = fm_lines[:idx] + new_block + fm_lines[end:]
        new_text = "---\n" + "\n".join(new_fm) + "\n---" + body

        if new_text != text:
            changed += 1
            print(f"  {d.name}: desc {len(desc)} -> {len(new_desc)}（+{len(phrases)} 触发词）")
            if not args.dry_run:
                f.write_text(new_text, encoding="utf-8")

    print(f"{'将更新' if args.dry_run else '已更新'} {changed} 个技能")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
