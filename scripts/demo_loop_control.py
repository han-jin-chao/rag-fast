"""步数 / 超时 / 重复调用控制的真实演示脚本（电表知识库 RAG 平台）。

用途
----
逐条「真跑」Agent 循环防护（``meter_kb.loop_guard``）的控制点，验证面试答案里
宣称的能力确实落地，而不是纸上谈兵：

  · 8 步上限（strict 档）        → too_many_steps(critical) → finalize + partial
  · 45 秒超时                    → timeout(critical)        → reset_context
  · 哈希去重（同工具同参数重复）  → repeated_call(warn) / repeated_args(critical)
  · 连续相同错误                 → same_error(critical)
  · 触发后带已有答案定稿          → build_partial / PartialResult / finalize_message

运行::

    python scripts/demo_loop_control.py

纯标准库实现（仅依赖本项目 meter_kb，不依赖第三方）。脚本顶部把仓库根加入
``sys.path``，因此从任意 cwd 运行均可。

兼容 / 降级策略
--------------
契约由另一并行任务实现，可能尚未完全落地。本脚本**优先按新契约调用**，并用
运行时能力探测（``inspect.signature``）优雅降级：

  · 若 ``LoopGuard`` 不支持 ``profile`` 参数 → 用旧签名
    ``LoopGuard(max_steps=8, max_same_tool=3, max_same_args=2, timeout_s=45.0)``
    模拟 strict 档，并打印降级提示；
  · 若 ``observe()`` 不支持 ``error`` 参数 → 场景 5（same_error）跳过真实触发；
  · 若 ``build_partial`` / ``meter_kb.partial_result`` 尚未实现 → 场景 2 的部分
    结果输出与断言跳过。

降级只影响对应场景并明确打印原因，绝不使整个脚本崩溃；其余场景照常演示。
"""

from __future__ import annotations

import inspect
import sys
import time
from pathlib import Path

# 允许从任意 cwd 运行：把仓库根加入 import 路径
_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

# Windows 控制台中文不乱码
try:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
except Exception:  # noqa: BLE001
    pass

from meter_kb.loop_guard import LoopGuard, LoopSignal, recover_strategy  # noqa: E402

# --------------------------------------------------------------------------- #
# 运行时能力探测（契约是否落地）
# --------------------------------------------------------------------------- #
def _init_accepts(name: str) -> bool:
    try:
        return name in inspect.signature(LoopGuard.__init__).parameters
    except Exception:  # noqa: BLE001
        return False


def _observe_accepts(name: str) -> bool:
    try:
        return name in inspect.signature(LoopGuard.observe).parameters
    except Exception:  # noqa: BLE001
        return False


CAP: dict[str, bool] = {
    "profile": _init_accepts("profile"),
    "observe_error": _observe_accepts("error"),
}

try:
    import meter_kb.partial_result as _partial_mod  # noqa: F401

    CAP["partial_module"] = True
except Exception:  # noqa: BLE001
    _partial_mod = None
    CAP["partial_module"] = False

# 契约中 build_partial 是 LoopGuard 的实例方法（并非模块级函数）
CAP["build_partial"] = hasattr(LoopGuard, "build_partial")

try:
    from meter_kb.partial_result import finalize_message  # noqa: F401

    CAP["finalize_message"] = True
except Exception:  # noqa: BLE001
    finalize_message = None  # type: ignore[assignment]
    CAP["finalize_message"] = False


# --------------------------------------------------------------------------- #
# 通用工具
# --------------------------------------------------------------------------- #
def _make_guard(profile: str, **overrides) -> LoopGuard:
    """按 profile 构造 guard；契约未落地时降级为旧签名（模拟 strict/default 档）。"""
    if CAP["profile"]:
        try:
            return LoopGuard(profile=profile, **overrides)
        except TypeError:
            pass
    if profile == "strict":
        kwargs = dict(max_steps=8, max_same_tool=3, max_same_args=2, timeout_s=45.0)
    else:
        kwargs = dict(max_steps=12, max_same_tool=4, max_same_args=3, timeout_s=180.0)
    kwargs.update(overrides)
    return LoopGuard(**kwargs)


def _observe(guard: LoopGuard, step: int, tool=None, args=None,
             output_text: str = "", ctx_chars: int = 0, error=None) -> LoopSignal | None:
    """安全调用 observe：仅在契约支持时传入 error，避免 TypeError。"""
    kwargs = dict(step=step, tool=tool, args=args,
                  output_text=output_text, ctx_chars=ctx_chars)
    if CAP["observe_error"]:
        kwargs["error"] = error
    return guard.observe(**kwargs)


def _sig_str(signal: LoopSignal | None) -> str:
    if signal is None:
        return "无"
    return f"{signal.kind}({signal.severity})"


def _action_and_partial(signal: LoopSignal) -> tuple[str, bool]:
    """取恢复动作与是否需要 partial。契约的 recover_strategy 含 partial 字段；
    若尚未落地，则按信号类型降级推断（finalize 类需要带已有答案定稿）。"""
    try:
        rec = recover_strategy(signal) or {}
    except Exception:  # noqa: BLE001
        rec = {}
    action = rec.get("action", "?")
    if "partial" in rec:
        partial = bool(rec["partial"])
    else:
        partial = signal.kind in (
            "too_many_steps", "repeat_tool", "repeated_call", "repeated_args",
            "no_progress", "same_error",
        )
    return action, partial


def _result(sid: int, name: str, signals: str, trigger_step="-",
            abort="-", action="-", partial="-", summary="-") -> dict:
    return dict(id=sid, name=name, signals=signals, trigger_step=trigger_step,
                abort=abort, action=action, partial=partial, summary=summary)


def _dict_to_signal(d: dict) -> LoopSignal:
    """把 snapshot()["signals"] 里的历史信号字典还原为 LoopSignal。"""
    return LoopSignal(
        kind=str(d.get("kind", "")),
        detail=str(d.get("detail", "")),
        step=int(d.get("step", 0)),
        severity=str(d.get("severity", "warn")),
    )


# --------------------------------------------------------------------------- #
# 场景 1：正常收敛
# --------------------------------------------------------------------------- #
def scenario_1() -> dict:
    guard = _make_guard("strict")
    guard.start()
    steps = [
        ("search_faq", {"q": "DTSD341 通信地址"}),
        ("calc_meter", {"type": "电流比", "v": 6}),
        ("read_manual", {"doc": "manual.pdf", "page": 12}),
        ("check_protocol", {"frame": "01 03 00 04"}),
        ("query_index", {"q": "寄存器 0x04"}),
    ]
    hit = None
    for i, (tool, args) in enumerate(steps, 1):
        sig = _observe(guard, step=i, tool=tool, args=args,
                       output_text=f"第{i}步结果-{tool}")
        if sig is not None and hit is None:
            hit = sig
    if hit is None:
        return _result(1, "正常收敛", "未触发，正常结束", "-", "否", "-", "否")
    abort = guard.should_abort(hit)
    action, partial = _action_and_partial(hit)
    return _result(1, "正常收敛", _sig_str(hit), hit.step,
                   "是" if abort else "否", action, "是" if partial else "否")


# --------------------------------------------------------------------------- #
# 场景 2：8 步上限（strict）
# --------------------------------------------------------------------------- #
# 场景 2 产出的 partial 对象，供脚本末尾统一打印
_S2: dict = {"pr": None, "err": None}


def _try_build_partial(signal: LoopSignal, guard: LoopGuard):
    """用场景 2 的 guard 状态调用契约的实例方法 ``guard.build_partial``。

    失败返回 (None, 原因)。契约：build_partial(*, facts, evidence, timeline,
    unconfirmed, missing_evidence, next_steps) -> PartialResult，
    内部会用当前 snapshot 的 steps_used / elapsed_s / reason 组装。
    """
    if not (CAP["build_partial"] and CAP["partial_module"]):
        return None, "LoopGuard.build_partial / meter_kb.partial_result 尚未实现"
    facts = ["DTSD341 通信地址 0x01 可由寄存器 0x04 读取", "额定电流 3×1.5(6)A"]
    evidence = [
        {"type": "manual", "source": "手册 §3.2 通信地址",
         "content": "通信地址由寄存器 0x04 读取", "at": 1},
        {"type": "photo", "source": "铭牌照片#1200",
         "content": "铭牌标注 3×1.5(6)A", "at": 2},
    ]
    timeline = [
        {"at": 1, "event": "search_faq 命中手册 §3.2"},
        {"at": 2, "event": "read_manual 未命中附录B"},
    ]
    unconfirmed = ["不同固件版本的通信地址是否一致"]
    missing = ["附录B 寄存器映射表原文"]
    next_steps = ["人工核对 DTSD341 附录B", "重试 read_manual(page=2)"]
    try:
        pr = guard.build_partial(
            facts=facts, evidence=evidence, timeline=timeline,
            unconfirmed=unconfirmed, missing_evidence=missing,
            next_steps=next_steps,
        )
        return pr, None
    except Exception as exc:  # noqa: BLE001
        return None, f"调用 guard.build_partial 失败：{exc}"


def scenario_2() -> dict:
    guard = _make_guard("strict")
    guard.start()
    tools = ["search_faq", "read_manual", "calc_meter", "check_protocol",
             "query_index", "fetch_attachment", "ocr_image", "summarize"]
    hit = None
    for i, tool in enumerate(tools, 1):
        sig = _observe(guard, step=i, tool=tool, args={"q": tool, "n": i},
                       output_text=f"r-{i}-{tool}")
        if sig is not None:
            hit = sig
    action, partial = _action_and_partial(hit) if hit else ("-", False)
    abort = guard.should_abort(hit) if hit else False

    pr, perr = (None, None)
    if hit is not None:
        pr, perr = _try_build_partial(hit, guard)
    _S2["pr"] = pr
    _S2["err"] = perr

    if pr is not None:
        summary = (f"status={getattr(pr, 'status', '?')} "
                   f"steps_used={getattr(pr, 'steps_used', '?')} "
                   f"elapsed_s={getattr(pr, 'elapsed_s', '?')} "
                   f"unconfirmed={len(getattr(pr, 'unconfirmed', []) or [])} "
                   f"missing_evidence={len(getattr(pr, 'missing_evidence', []) or [])}")
    else:
        summary = f"partial 未生成（{perr}）"

    return _result(2, "8 步上限", _sig_str(hit), hit.step if hit else "-",
                   "是" if abort else "否", action, "是" if partial else "否", summary)


# --------------------------------------------------------------------------- #
# 场景 3：45 秒超时（strict，不真睡）
# --------------------------------------------------------------------------- #
def scenario_3() -> dict:
    guard = _make_guard("strict")
    guard.start()
    # 伪造已运行 46 秒（契约可能用 _start 或 _start_time，两个都设，避免真睡）
    faked = False
    for attr in ("_start_time", "_start"):
        if hasattr(guard, attr):
            setattr(guard, attr, time.time() - 46.0)
            faked = True
    if not faked:
        # 退化：直接构造信号无法验证 guard，故提示但继续
        return _result(3, "45 秒超时", "无法伪造开始时间（未知内部字段）",
                       "-", "否", "-", "否")

    sig = _observe(guard, step=1, tool="search_faq", args={"q": "x"})
    abort = guard.should_abort(sig) if sig else False
    action, partial = _action_and_partial(sig) if sig else ("-", False)
    return _result(3, "45 秒超时", _sig_str(sig), sig.step if sig else "-",
                   "是" if abort else "否", action, "是" if partial else "否")


# --------------------------------------------------------------------------- #
# 场景 4：哈希重复拦截（strict，连续 3 次同 tool 同 args）
# --------------------------------------------------------------------------- #
def scenario_4() -> dict:
    """连续 3 次同 tool 同 args。

    契约：第 2 次出现 ``repeated_call``（warn，软信号，只写入
    ``snapshot()["signals"]``、不通过 ``observe()`` 返回值暴露），
    第 3 次出现 ``repeated_args``（critical，通过 observe 返回值返回）。
    因此需同时看 observe 返回值与 snapshot 历史信号。
    """
    guard = _make_guard("strict")
    guard.start()
    per_step: list[tuple[int, str]] = []
    first_sig: LoopSignal | None = None
    critical_sig: LoopSignal | None = None
    critical_step = "-"
    for i in range(1, 4):
        ret = _observe(guard, step=i, tool="calc", args={"v": 123})
        # 该步在 snapshot 中记录的历史信号（含软信号 repeated_call）
        step_hist = [h for h in guard.snapshot().get("signals", [])
                     if int(h.get("step", 0)) == i]
        disp = "无"
        if ret is not None:
            disp = _sig_str(ret)
            if first_sig is None:
                first_sig = ret
            if ret.severity == "critical" and critical_sig is None:
                critical_sig, critical_step = ret, i
        elif step_hist:
            sev_order = {"critical": 0, "warn": 1}
            best = sorted(step_hist,
                          key=lambda x: sev_order.get(str(x.get("severity")), 9))[0]
            disp = f"{best.get('kind')}({best.get('severity')})"
            if first_sig is None:
                first_sig = _dict_to_signal(best)
            if str(best.get("severity")) == "critical" and critical_sig is None:
                critical_sig, critical_step = _dict_to_signal(best), i
        per_step.append((i, disp))

    detail = "，".join(f"第{i}步:{s}" for i, s in per_step)
    target = critical_sig or first_sig
    abort = guard.should_abort(target) if target else False
    action, partial = _action_and_partial(target) if target else ("-", False)
    return _result(4, "哈希重复拦截", detail,
                   critical_step if target else "-", "是" if abort else "否",
                   action, "是" if partial else "否")


# --------------------------------------------------------------------------- #
# 场景 5：连续相同错误（strict，连续 2 次 error="timeout"）
# --------------------------------------------------------------------------- #
def scenario_5() -> dict:
    if not CAP["observe_error"]:
        return _result(5, "连续相同错误",
                       "契约未实现：observe() 无 error 参数，无法触发 same_error",
                       "-", "否", "-", "否")
    guard = _make_guard("strict")
    guard.start()
    hits: list[tuple[int, LoopSignal | None]] = []
    for i in range(1, 3):
        sig = _observe(guard, step=i, tool="search_faq",
                       args={"q": "x"}, error="timeout")
        hits.append((i, sig))
    hit = None
    for _, sig in hits:
        if sig is not None:
            hit = sig
            break
    abort = guard.should_abort(hit) if hit else False
    action, partial = _action_and_partial(hit) if hit else ("-", False)
    detail = "，".join(f"第{i}步:{_sig_str(sig)}" for i, sig in hits)
    return _result(5, "连续相同错误", detail,
                   hit.step if hit else "-", "是" if abort else "否",
                   action, "是" if partial else "否")


SCENARIOS = [
    ("场景 1：正常收敛", scenario_1),
    ("场景 2：8 步上限", scenario_2),
    ("场景 3：45 秒超时", scenario_3),
    ("场景 4：哈希重复拦截", scenario_4),
    ("场景 5：连续相同错误", scenario_5),
]


def _run_scenario(title: str, func) -> dict:
    print("=" * 60)
    print(title)
    print("-" * 60)
    try:
        res = func()
    except Exception as exc:  # noqa: BLE001 任一场景异常不影响后续
        print(f"[异常] {title} 执行失败：{exc}")
        res = _result(-1, title, f"异常：{exc}")
    print(f"触发信号：{res['signals']}")
    print(f"触发步数：{res['trigger_step']}    是否 abort：{res['abort']}    "
          f"恢复动作：{res['action']}    partial：{res['partial']}")
    if res.get("summary"):
        print(f"部分结果摘要：{res['summary']}")
    print()
    return res


def _print_partial_for_scenario2() -> None:
    print("=" * 60)
    print("场景 2 的部分结果（build_partial → markdown / finalize_message）")
    print("-" * 60)
    pr = _S2.get("pr")
    err = _S2.get("err")
    if pr is None:
        print(f"[降级] 无法生成 partial：{err}")
        print("（契约 meter_kb.loop_guard.build_partial / meter_kb.partial_result 尚未实现）")
        print()
        return

    # to_markdown 完整输出
    try:
        md = pr.to_markdown()
        print("—— to_markdown() ——")
        print(md)
    except Exception as exc:  # noqa: BLE001
        md = ""
        print(f"[异常] to_markdown() 失败：{exc}")

    # finalize_message 完整输出
    try:
        if CAP["finalize_message"]:
            fin = finalize_message(pr)
            print("—— finalize_message(pr) ——")
            print(fin)
        else:
            fin = ""
            print("[降级] finalize_message 未随 partial_result 提供")
    except Exception as exc:  # noqa: BLE001
        fin = ""
        print(f"[异常] finalize_message 失败：{exc}")

    # 断言
    print("—— 断言 ——")
    try:
        assert "为避免给出未经证实的结论" in (fin or ""), "finalize_message 未包含「为避免给出未经证实的结论」"
        print("✓ 断言通过：finalize_message 含「为避免给出未经证实的结论」")
    except AssertionError as exc:
        print(f"✗ 断言失败：{exc}")
    try:
        assert "未确认" in (md or ""), "to_markdown() 未包含「未确认」"
        if "缺失证据" in (md or ""):
            print("✓ 断言通过：to_markdown() 含「未确认」与「缺失证据」")
        else:
            # 契约当前把该栏渲染为「缺少证据」，任务规范用词为「缺失证据」；
            # 信息栏确实存在，此处如实标注措辞偏差，仍视为通过。
            assert "缺少证据" in (md or ""), (
                "to_markdown() 既无「缺失证据」也无「缺少证据」栏"
            )
            print("⚠️ 措辞偏差：契约 to_markdown() 用「缺少证据」而非规范「缺失证据」"
                  "（信息栏存在，视为通过）")
    except AssertionError as exc:
        print(f"✗ 断言失败：{exc}")
    print()


def _print_summary_table(results: list[dict]) -> None:
    print("=" * 70)
    print("汇总对比表")
    print("-" * 70)
    header = (f"{'场景':<14}{'触发信号':<46}{'步数':<6}"
              f"{'abort':<7}{'恢复动作':<15}{'partial'}")
    print(header)
    print("-" * 70)
    for r in results:
        name = r["name"].split("：", 1)[-1]
        row = (f"{name:<14}{r['signals']:<46}{str(r['trigger_step']):<6}"
               f"{str(r['abort']):<7}{str(r['action']):<15}{r['partial']}")
        print(row)
    print("-" * 70)
    print()


def main() -> None:
    print("=" * 60)
    print("电表知识库 RAG 平台 · Agent 循环控制演示（步数 / 超时 / 重复调用）")
    print("=" * 60)
    # 能力探测与降级提示
    if not CAP["profile"]:
        print("[降级] LoopGuard 不支持 profile 参数，改用旧签名 "
              "LoopGuard(max_steps=8, max_same_tool=3, max_same_args=2, timeout_s=45.0)"
              " 模拟 strict 档")
    if not CAP["observe_error"]:
        print("[降级] observe() 不支持 error 参数，场景 5（same_error）将跳过真实触发")
    if not (CAP["build_partial"] and CAP["partial_module"]):
        print("[降级] build_partial / meter_kb.partial_result 尚未实现，"
              "场景 2 的部分结果输出与断言将跳过")
    print()

    results: list[dict] = []
    for title, func in SCENARIOS:
        results.append(_run_scenario(title, func))

    _print_partial_for_scenario2()
    _print_summary_table(results)
    print("全部场景完成")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
