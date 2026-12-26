"""回归：语义缓存 TTL（TOKEN_METER.cache_ttl）必须真实生效。

历史问题：`cache_ttl` 只在 config.py 定义，AnswerCache.get 从不按 created_at 过期，
导致「配置了 TTL 但缓存永不失效」——属于典型的「有配置、未使用」。

覆盖：
  · TTL>0 时，超过有效期的记录不再命中（精确匹配与相似匹配都过期）；
  · TTL<=0 时保持旧行为（永不过期）；
  · 未过期记录仍可精确命中。
"""

from __future__ import annotations

import sys
import types

import pytest


def _ensure_langchain_core() -> None:
    """token_meter 包 __init__ 会导入 record（依赖 langchain_core），测试环境未安装时注入最小替身。"""
    try:
        import langchain_core.callbacks  # noqa: F401

        return
    except ImportError:
        pass

    langchain_core = types.ModuleType("langchain_core")
    langchain_core.__path__ = []
    callbacks = types.ModuleType("langchain_core.callbacks")
    callbacks.BaseCallbackHandler = type("BaseCallbackHandler", (), {})
    langchain_core.callbacks = callbacks
    sys.modules["langchain_core"] = langchain_core
    sys.modules["langchain_core.callbacks"] = callbacks


@pytest.fixture()
def cache_env(tmp_path):
    _ensure_langchain_core()
    from meter_kb.config import TOKEN_METER
    from meter_kb.token_meter.cache import AnswerCache

    saved = dict(TOKEN_METER)
    TOKEN_METER["cache_enabled"] = True
    TOKEN_METER["cache_similarity"] = 0.97
    db = str(tmp_path / "answer_cache.db")
    try:
        yield TOKEN_METER, AnswerCache, db
    finally:
        TOKEN_METER.clear()
        TOKEN_METER.update(saved)


def _embed(q: str):
    # 简单确定性向量：相同问题同向量，不同问题可区分
    return [1.0, float(len(q))]


def test_ttl_expires_exact_match(cache_env):
    token_meter, answer_cache, db = cache_env
    token_meter["cache_ttl"] = 1
    c = answer_cache(db, _embed)
    c.put("电表误差怎么算", "按相对误差公式计算")
    assert c.get("电表误差怎么算")[0] == "按相对误差公式计算"

    # 模拟记录已过期：把 created_at 改到很久以前
    c.conn.execute("UPDATE answer_cache SET created_at=0")
    c.conn.commit()
    assert c.get("电表误差怎么算") is None, "TTL 生效后过期记录不应命中"


def test_ttl_expires_similarity_match(cache_env):
    token_meter, answer_cache, db = cache_env
    token_meter["cache_ttl"] = 1
    c = answer_cache(db, _embed)
    c.put("电表误差怎么算", "按相对误差公式计算")
    c.conn.execute("UPDATE answer_cache SET created_at=0")
    c.conn.commit()
    # 相似问法同样应因过期而不命中
    assert c.get("电表误差如何计算") is None


def test_ttl_zero_keeps_old_behavior(cache_env):
    token_meter, answer_cache, db = cache_env
    token_meter["cache_ttl"] = 0  # 0 = 永不过期
    c = answer_cache(db, _embed)
    c.put("电表误差怎么算", "按相对误差公式计算")
    c.conn.execute("UPDATE answer_cache SET created_at=0")
    c.conn.commit()
    hit = c.get("电表误差怎么算")
    assert hit is not None and hit[0] == "按相对误差公式计算"


def test_fresh_record_still_hits(cache_env):
    token_meter, answer_cache, db = cache_env
    token_meter["cache_ttl"] = 3600
    c = answer_cache(db, _embed)
    c.put("规约号是什么", "DL/T 645")
    assert c.get("规约号是什么")[0] == "DL/T 645"
