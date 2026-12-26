"""配额预扣账本：reserve（占住）→ settle（按实际结算、退还差额）。

面试题「如何设计大模型应用的限流和配额？」中，配额（总量 / 成本）与限流（瞬时速率）
是两件事：限流关心「此刻有多快」，配额关心「这个周期一共能用多少」。

LLM 调用的用量只有在调用结束后才知道，但请求进来时必须先判断「还剩多少额度」。
因此这里采用「预扣 + 后结算」：
  · 预扣：按请求声明的 max_tokens 先把配额占住（reserve），避免并发下超卖；
  · 结算：调用结束按真实用量结算（settle），实际少于预扣的部分退还（refund），
    实际超过预扣的部分记为超额（overrun），供后续分析或补扣；
  · 失败 / 超时：直接 release，全额退还。

设计要点：
  · 线程安全：内部用 threading.Lock 保护所有状态；
  · 幂等：同一 reservation 重复 settle 直接复用第一次的结果，不会重复退款或重复计超额；
  · 过期：预扣带 ttl，过期未结算视为全额退还（计入 expired），由 sweep / held 惰性清理。

纯标准库实现，不依赖任何第三方库。
"""

from __future__ import annotations

import threading
import time
import uuid

__all__ = ["ReservationLedger"]


class ReservationLedger:
    """配额预扣账本：reserve（占住）→ settle（按实际结算、退还差额）。"""

    def __init__(self, ttl_s: float = 600.0):
        """初始化账本。

        :param ttl_s: 预扣有效期（秒）；到期仍未结算的预扣视为全额退还。
        """
        self.ttl_s = float(ttl_s)
        self._lock = threading.Lock()
        # reservation_id -> 预扣记录（含 status：held / settled / released / expired）
        self._reservations: dict[str, dict] = {}
        # 计数与累计量，供 stats() 汇总
        self._settled = 0
        self._released = 0
        self._expired = 0
        self._refunded_tokens = 0
        self._overrun_tokens = 0

    # ------------------------------------------------------------------ #
    # 内部工具（调用方需自行持锁）
    # ------------------------------------------------------------------ #
    def _sweep_locked(self, now: float) -> int:
        """清理过期未结算的预扣（视为全额退还），返回清理条数。"""
        expired_ids = [
            rid
            for rid, rec in self._reservations.items()
            if rec["status"] == "held" and now >= rec["expiresAt"]
        ]
        for rid in expired_ids:
            rec = self._reservations[rid]
            rec["status"] = "expired"
            self._expired += 1
            self._refunded_tokens += int(rec["reserved"])
        return len(expired_ids)

    def _get_locked(self, reservation_id: str) -> dict | None:
        """取出预扣记录；不存在或已过期清理后不可见时返回 None。"""
        rec = self._reservations.get(reservation_id)
        if rec is None:
            return None
        # 已过期的 held 记录对调用方不可见（等同未预扣成功）
        if rec["status"] == "held" and time.time() >= rec["expiresAt"]:
            return None
        return rec

    # ------------------------------------------------------------------ #
    # 公开 API
    # ------------------------------------------------------------------ #
    def reserve(
        self,
        user_id: str,
        tokens: int,
        *,
        model: str = "",
        scene: str = "",
    ) -> dict:
        """预扣 tokens，返回预扣凭证。

        :param user_id: 用户标识（用于按用户汇总 held）。
        :param tokens: 预扣 token 数；tokens <= 0 也允许（等价于「占 0」，用于无输出的请求）。
        :param model: 模型名（仅记录，便于按模型分析）。
        :param scene: 场景（如 chat / rag / summarize，仅记录）。
        :return: {"id","userId","reserved","model","scene","createdAt","expiresAt","status":"held"}
        """
        reserved = max(int(tokens), 0)
        now = time.time()
        rec = {
            "id": uuid.uuid4().hex,
            "userId": str(user_id),
            "reserved": reserved,
            "model": model or "",
            "scene": scene or "",
            "createdAt": now,
            "expiresAt": now + self.ttl_s,
            "status": "held",
        }
        with self._lock:
            self._reservations[rec["id"]] = rec
            self._sweep_locked(now)
        return dict(rec)

    def settle(self, reservation_id: str, actual_tokens: int) -> dict:
        """按实际用量结算预扣。

        :param reservation_id: reserve 返回的 id。
        :param actual_tokens: 真实消耗的 token 数。
        :return: {"id","reserved","actual","refund","overrun","status":"settled"}
          · actual < reserved → refund = reserved - actual（退还给配额）
          · actual >= reserved → refund = 0，overrun = actual - reserved（记超额）
          · 重复 settle 幂等：第二次直接返回第一次的结果（status 仍为 settled）
          · 不存在的 id → {"status":"missing"}
        """
        actual = max(int(actual_tokens), 0)
        with self._lock:
            rec = self._get_locked(reservation_id)
            if rec is None:
                return {"status": "missing"}

            # 幂等：已结算过的直接复用第一次的结果
            if rec["status"] == "settled":
                return {
                    "id": rec["id"],
                    "reserved": rec["reserved"],
                    "actual": rec["actual"],
                    "refund": rec["refund"],
                    "overrun": rec["overrun"],
                    "status": "settled",
                }
            # 已释放 / 已过期的预扣不能再结算
            if rec["status"] != "held":
                return {"status": "missing"}

            reserved = int(rec["reserved"])
            if actual < reserved:
                refund = reserved - actual
                overrun = 0
            else:
                refund = 0
                overrun = actual - reserved

            rec.update(
                {
                    "status": "settled",
                    "actual": actual,
                    "refund": refund,
                    "overrun": overrun,
                }
            )
            self._settled += 1
            self._refunded_tokens += refund
            self._overrun_tokens += overrun
            return {
                "id": rec["id"],
                "reserved": reserved,
                "actual": actual,
                "refund": refund,
                "overrun": overrun,
                "status": "settled",
            }

    def release(self, reservation_id: str) -> dict:
        """取消预扣（请求失败 / 超时），全额退还。

        :return: {"id","refund","status":"released"}；不存在返回 {"status":"missing"}。
        """
        with self._lock:
            rec = self._get_locked(reservation_id)
            if rec is None:
                return {"status": "missing"}
            if rec["status"] == "released":
                # 幂等：重复释放直接返回首次结果
                return {"id": rec["id"], "refund": rec["reserved"], "status": "released"}
            if rec["status"] != "held":
                return {"status": "missing"}

            rec["status"] = "released"
            refund = int(rec["reserved"])
            self._released += 1
            self._refunded_tokens += refund
            return {"id": rec["id"], "refund": refund, "status": "released"}

    def held(self, user_id: str) -> int:
        """该用户当前被预扣但未结算的 token 总量（自动剔除过期）。"""
        now = time.time()
        with self._lock:
            self._sweep_locked(now)
            total = 0
            for rec in self._reservations.values():
                if rec["status"] == "held" and rec["userId"] == str(user_id):
                    total += int(rec["reserved"])
            return total

    def held_tokens(self, user_id: str, since: float) -> int:
        """该用户 held 且创建时间不早于 since 的预扣 token 总量（自动剔除过期）。

        :param user_id: 用户标识。
        :param since: 只统计 createdAt >= since 的预扣（用于「本窗口内预扣」口径）。
        :return: 预扣 token 总和；无匹配返回 0。
        """
        now = time.time()
        with self._lock:
            self._sweep_locked(now)
            total = 0
            for rec in self._reservations.values():
                if (
                    rec["status"] == "held"
                    and rec["userId"] == str(user_id)
                    and rec["createdAt"] >= since
                ):
                    total += int(rec["reserved"])
            return total

    def sweep(self) -> int:
        """清理过期未结算的预扣（视为全额退还），返回清理条数。"""
        with self._lock:
            return self._sweep_locked(time.time())

    def stats(self) -> dict:
        """汇总账本计数。

        :return: {"held": int, "heldTokens": int, "settled": int, "released": int,
                  "expired": int, "refundedTokens": int, "overrunTokens": int}
        """
        now = time.time()
        with self._lock:
            self._sweep_locked(now)
            held_count = 0
            held_tokens = 0
            for rec in self._reservations.values():
                if rec["status"] == "held":
                    held_count += 1
                    held_tokens += int(rec["reserved"])
            return {
                "held": held_count,
                "heldTokens": held_tokens,
                "settled": self._settled,
                "released": self._released,
                "expired": self._expired,
                "refundedTokens": self._refunded_tokens,
                "overrunTokens": self._overrun_tokens,
            }
