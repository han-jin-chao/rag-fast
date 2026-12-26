"""压缩引擎实测脚本：构造 4 类输入，打印压缩数据并做 5 项验证。

用法：
    cd e:\\韩锦超\\工作任务\\rag-fast && python scripts/eval_compression.py

验证项：
    1. 4 类输入（HTML / Markdown / 5 万长文 / 300 短文）的层级、字符数、压缩比、cache_id；
    2. compress_context 三部分总字符 ≤ 预算且 within_budget=True；
    3. read_cache 能读回缓存全文（与原文逐字节一致）；
    4. second_pass_compress 输出 ≤ SUBAGENT_RETURN_LIMIT(800) 字符；
    5. compression_report 输出 Markdown 报告。
"""

from __future__ import annotations

import sys
from pathlib import Path

# 允许从任意 cwd 运行：把仓库根加入 import 路径
_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from meter_kb.context_compressor import (  # noqa: E402
    SUBAGENT_RETURN_LIMIT,
    compress_context,
    compress_tool_output,
    compression_report,
    read_cache,
    second_pass_compress,
)

# --------------------------------------------------------------------------- #
# 构造 4 类测试输入
# --------------------------------------------------------------------------- #
_HTML_PARA = (
    "第{n}段：DL/T 645 规约规定数据帧由帧起始符、地址域、控制码、数据长度域、"
    "数据域、校验码和帧结束符组成。地址域采用 6 字节 BCD 码表示，控制码 0x11 "
    "表示读数据，校验采用累加和。这是电表通信的基础内容，需重点掌握。"
)


def build_html(target: int = 12000) -> str:
    """构造约 1.2 万字符 HTML：含 <nav>/<script>/<style>/广告容器/注释。"""
    parts: list[str] = [
        "<!DOCTYPE html><html><head><meta charset='utf-8'>",
        "<title>电表知识库 - 通信协议</title>",
        "<style>body{font-size:14px}.ad-banner{color:red;display:block}</style>",
        "<script>window._hmt=[];(function(){var hm=window._hmt;hm.push(['_setAccount','x']);})();</script>",
        "</head><body>",
        "<!-- 顶部导航 -->",
        "<nav class='site-nav'>"
        + "".join(f"<a href='/p{i}'>栏目{i}</a>" for i in range(40))
        + "</nav>",
        "<div class='ad-banner' id='ad-top'>广告：电表选型优惠活动，点击领取优惠券</div>",
        "<header><h1>DL/T 645 通信协议详解</h1></header>",
    ]
    i = 1
    while len("".join(parts)) < target:
        parts.append(f"<p>{_HTML_PARA.format(n=i)}</p>")
        if i % 7 == 0:
            parts.append(f"<div class='advert-widget' id='ad-{i}'>广告位 {i}：限时优惠</div>")
        i += 1
    parts.append("<footer>Copyright 2026 电表知识库 版权所有</footer>")
    parts.append("<aside class='side-ad'>侧边广告 猜你喜欢</aside>")
    parts.append("</body></html>")
    return "".join(parts)


_MD_ROW = "| {n} | ≤0.5% | 合格 |\n"


def build_markdown(target: int = 8000) -> str:
    """构造约 8000 字符 Markdown：含 # 标题、|...| 表格、空行分段。"""
    parts: list[str] = ["# 电表检定规程 JJG 596 摘要\n\n"]
    parts.append("| 序号 | 误差要求 | 判定 |\n| --- | --- | --- |\n")
    for n in range(1, 11):
        parts.append(_MD_ROW.format(n=n))
    parts.append("\n")
    sec = 1
    while len("".join(parts)) < target:
        parts.append(f"## 第{sec}节 检定条件\n\n")
        for p in range(1, 4):
            parts.append(
                f"第{sec}-{p}段：检定装置应满足规程要求，环境条件为温度 23±2℃、"
                "相对湿度 45%~75%；标准表准确度等级应高于被检表；预热时间不少于 15 分钟。\n\n"
            )
        sec += 1
    return "".join(parts)


_LONG_PARA = (
    "第{n}节：当电表出现 Err-{e} 故障时，应先检查接线是否松动，再用掌机读取 "
    "DL/T 645 报文确认通信是否正常；若电流回路异常，需排查分流器与采样电阻；"
    "若显示黑屏，多为背光或电源模块故障。排查顺序为：电源→通信→采样→显示。"
)


def build_long_text(target: int = 50000) -> str:
    """构造约 5 万字符纯文本长文（触发子 Agent 建议）。"""
    parts: list[str] = ["电表故障诊断与排查手册\n\n"]
    n = 1
    while len("".join(parts)) < target:
        parts.append(f"{n}、{_LONG_PARA.format(n=n, e=n % 40)}\n\n")
        n += 1
    return "".join(parts)


def build_short_text() -> str:
    """构造 300 字符短文。"""
    return (
        "电表误差计算：误差 =（被检表值 - 标准表值）/ 标准表值 × 100%。"
        "例：标准表读数为 100.00 kWh，被检表读数为 100.20 kWh，"
        "则相对误差 =（100.20-100.00）/100.00×100% = 0.20%。"
        "按 JJG 596 规程，0.5S 级表在参比条件下误差限为 ±0.5%，"
        "上述结果合格。计算时需注意标准表与被检表的读数应同一时刻采样，"
        "且应在预热稳定后进行，避免因温度漂移引入附加误差。"
        "若被检表误差超过限值，应判定为不合格并复查接线与误差调整装置。"
        "检定环境应洁净、无腐蚀性气体与强电磁干扰，检定周期一般不超过 12 个月；"
        "证书应包含检定日期、有效期与检定员签章。"
    )


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def main() -> int:
    print("=" * 78)
    print("电表知识库 RAG 平台 · 上下文压缩引擎实测")
    print("=" * 78)

    cases = [
        ("① 1.2万字符 HTML", build_html(), "html"),
        ("② 8000字符 Markdown", build_markdown(), "md"),
        ("③ 5万字符长文", build_long_text(), "text"),
        ("④ 300字符短文", build_short_text(), "text"),
    ]

    # 1) 逐类压缩
    print("\n【1】逐类工具输出压缩（budget 默认 SINGLE_TOOL_BUDGET=6000）\n")
    print(f"{'输入':<22}{'层级':<16}{'原始字符':>10}{'压缩后':>10}{'压缩比':>10}  cache_id")
    print("-" * 78)
    results = []
    for name, raw, kind in cases:
        res = compress_tool_output(raw, tool=name[:2], kind=kind)
        results.append((name, raw, res))
        print(
            f"{name:<22}{res.level.value:<16}{res.original_chars:>10}"
            f"{res.compressed_chars:>10}{res.ratio:>10.4f}  {res.cache_id or '-'}"
        )
        if res.notes:
            print(f"{'':22}notes: {', '.join(res.notes)}")

    # 2) compress_context
    print("\n【2】compress_context 整体上下文压缩\n")
    ctx = compress_context(
        {
            "retrieval": cases[2][1],  # 5 万长文当检索片段
            "tool": cases[0][1],  # HTML 当工具输出
            "history": cases[3][1],  # 短文当历史
        }
    )
    b = ctx["budget"]
    print(f"预算分配：total={b['total']} retrieval={b['retrieval']} "
          f"tool={b['tool']} history={b['history']} per_tool={b['per_tool']}")
    for part in ("retrieval", "tool", "history"):
        s = ctx["stats"][part]
        print(f"  {part:<10} 层级={s['level']:<14} {s['original_chars']:>7} → "
              f"{s['compressed_chars']:>6}  压缩比={s['ratio']:.4f}")
    print(f"  三部分总字符 = {ctx['total_chars']}  ≤  预算 {b['total']} ? "
          f"{ctx['total_chars'] <= b['total']}")
    print(f"  within_budget = {ctx['within_budget']}")
    assert ctx["within_budget"], "compress_context 超出总预算！"
    assert ctx["total_chars"] <= b["total"], "总字符数超过预算！"

    # 3) read_cache 读回全文
    print("\n【3】read_cache 读回缓存全文\n")
    cached = next(((n, r, res) for n, r, res in results if res.cache_id), None)
    if cached is None:
        print("  [跳过] 本轮无输入命中缓存（无压缩比 < 0.5 的样本）")
    else:
        name, raw, res = cached
        full = read_cache(res.cache_id, 0, len(raw) + 10)
        head = read_cache(res.cache_id, 0, 60)
        tail = read_cache(res.cache_id, max(0, len(raw) - 60), 60)
        ok = full == raw
        print(f"  样本：{name}  cache_id={res.cache_id}  原文 {len(raw)} 字符")
        print(f"  read_cache(0, {len(raw) + 10}) 读回 {len(full)} 字符，与原文一致 ? {ok}")
        print(f"  头 60 字：{head!r}")
        print(f"  尾 60 字：{tail!r}")
        assert ok, "read_cache 读回的全文与原文不一致！"

    # 4) second_pass_compress
    print("\n【4】second_pass_compress 子 Agent 返回体二次压缩\n")
    long_text = cases[2][1]
    sp = second_pass_compress(long_text, SUBAGENT_RETURN_LIMIT)
    print(f"  输入 {len(long_text)} 字符 → 输出 {len(sp)} 字符 "
          f"(上限 {SUBAGENT_RETURN_LIMIT})，≤ 上限 ? {len(sp) <= SUBAGENT_RETURN_LIMIT}")
    assert len(sp) <= SUBAGENT_RETURN_LIMIT, "second_pass_compress 超过上限！"
    print(f"  预览：{sp[:80]!r} ... {sp[-40:]!r}")

    # 5) compression_report
    print("\n【5】compression_report（HTML 样本）\n")
    report = compression_report(cases[0][1], tool="web_fetch", kind="html")
    print(report)

    print("\n" + "=" * 78)
    print("全部验证通过 ✅")
    print("=" * 78)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
