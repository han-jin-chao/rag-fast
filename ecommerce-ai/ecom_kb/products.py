"""电商领域数据底座：商品 / 素材 / 销售对话样例（SQLite 持久化）。

骨架阶段用内存数据；本模块在保留内存兜底的前提下，把领域数据落库到
`data/products.db`（表 products / materials / sales_logs）：

  · 启动时 init_db()：建表；库为空则用内置示例数据播种；随后载入内存缓存；
  · query_product / search_material / list_sales_logs 从内存缓存读（缓存由 DB 载入）；
  · DB 不可用时自动回退到内置内存数据，保证服务可运行；
  · reload() 从 DB 重新载入缓存（供 /api/catalog/reload 调用）。

数据结构：
  Product   商品（型号 / 类别 / 参数 / 价格 / 库存 / 交期 / 资质）
  Material  素材（规格书 / 图片 / 宣传文案，绑定商品）
  SalesLog  销售对话记录（用于销售考核 Agent 质检）
"""

from __future__ import annotations

import copy
import json
import re
import sqlite3
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class Product:
    model: str            # 型号
    category: str         # 类别
    specs: dict           # 关键参数
    price: float          # 单价（元）
    stock: int            # 库存
    lead_time: str        # 交期
    certs: list[str] = field(default_factory=list)  # 资质/认证

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Material:
    mid: str              # 素材 id
    model: str            # 绑定商品型号
    kind: str             # 类型：datasheet / image / copy
    title: str
    content: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class SalesLog:
    sid: str              # 会话 id
    customer: str         # 客户
    sales: str            # 销售
    turns: list[dict]     # 对话轮次 [{role, content}]

    def to_dict(self) -> dict:
        return asdict(self)


# --------------------------------------------------------------------------- #
# 内置示例数据（工业品 / 电表行业）：DB 为空时播种；DB 不可用时作为内存兜底
# --------------------------------------------------------------------------- #
_SEED_PRODUCTS: dict[str, Product] = {
    "DTZ1352": Product(
        model="DTZ1352",
        category="三相智能电能表",
        specs={"准确度": "0.2S级", "电压": "3×220/380V", "电流": "3×1.5(6)A",
               "通信": "DL/T 645-2007 + 4G", "费率": "4费率8时段"},
        price=1280.0,
        stock=320,
        lead_time="7 个工作日",
        certs=["CMC", "CPA", "国网计量中心检测报告"],
    ),
    "DTZY1352": Product(
        model="DTZY1352",
        category="三相智能电能表（载波）",
        specs={"准确度": "0.5S级", "电压": "3×220/380V", "电流": "3×10(100)A",
               "通信": "HPLC 载波 + RS485", "费率": "4费率8时段"},
        price=960.0,
        stock=150,
        lead_time="10 个工作日",
        certs=["CMC", "CPA"],
    ),
    "DDZY1352": Product(
        model="DDZY1352",
        category="单相智能电能表",
        specs={"准确度": "1.0级", "电压": "220V", "电流": "5(60)A",
               "通信": "DL/T 645-2007 + 红外", "费率": "2费率"},
        price=210.0,
        stock=2000,
        lead_time="3 个工作日",
        certs=["CMC", "CPA"],
    ),
}

_SEED_MATERIALS: dict[str, Material] = {
    "m-datasheet-dtz1352": Material(
        mid="m-datasheet-dtz1352",
        model="DTZ1352",
        kind="datasheet",
        title="DTZ1352 三相智能电能表 规格书",
        content="0.2S 级高精度，支持 DL/T 645-2007 与 4G 远传，4 费率 8 时段，"
                "内置负荷曲线与事件记录，适用于专变台区计量。",
    ),
    "m-copy-dtz1352": Material(
        mid="m-copy-dtz1352",
        model="DTZ1352",
        kind="copy",
        title="DTZ1352 产品宣传文案",
        content="0.2S 级关口表精度，4G 直采直传，通电即上线；国网计量中心检测通过，"
                "台区线损考核首选。",
    ),
    "m-datasheet-ddz-y1352": Material(
        mid="m-datasheet-ddz-y1352",
        model="DDZY1352",
        kind="datasheet",
        title="DDZY1352 单相智能电能表 规格书",
        content="1.0 级居民用表，5(60)A，DL/T 645-2007 + 红外抄表，2 费率，"
                "支持国网集中器抄读。",
    ),
}

_SEED_SALES_LOGS: dict[str, SalesLog] = {
    "s-001": SalesLog(
        sid="s-001",
        customer="某电力物资公司·张工",
        sales="小李",
        turns=[
            {"role": "customer", "content": "DTZ1352 有 0.5S 级的吗？批量 500 只交期多久？"},
            {"role": "sales", "content": "0.5S 级的对应型号是 DTZY1352，交期 10 个工作日左右。"},
            {"role": "customer", "content": "有 CPA 证书吗？"},
            {"role": "sales", "content": "有的，DTZ 系列都有 CMC 和 CPA。"},
        ],
    ),
    "s-002": SalesLog(
        sid="s-002",
        customer="某售电公司·王工",
        sales="小陈",
        turns=[
            {"role": "customer", "content": "单相表能接 HPLC 吗？"},
            {"role": "sales", "content": "可以的，DDZY1352 支持载波。"},
            {"role": "customer", "content": "那价格多少？"},
            {"role": "sales", "content": "大概 210 元一只。"},
        ],
    ),
}

# 运行时内存缓存：启动 / reload 时由 DB 载入；DB 不可用时即内置数据（兜底）。
# 用 deepcopy 隔离种子与工作副本，避免 sync_product_spec 等写回污染播种源。
PRODUCTS: dict[str, Product] = copy.deepcopy(_SEED_PRODUCTS)
MATERIALS: dict[str, Material] = copy.deepcopy(_SEED_MATERIALS)
SALES_LOGS: dict[str, SalesLog] = copy.deepcopy(_SEED_SALES_LOGS)


# --------------------------------------------------------------------------- #
# SQLite 持久化（data/products.db）
# --------------------------------------------------------------------------- #
DB_PATH = Path(__file__).resolve().parent.parent / "data" / "products.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    model      TEXT PRIMARY KEY,
    category   TEXT NOT NULL,
    specs      TEXT NOT NULL,
    price      REAL NOT NULL,
    stock      INTEGER NOT NULL,
    lead_time  TEXT NOT NULL,
    certs      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS materials (
    mid      TEXT PRIMARY KEY,
    model    TEXT NOT NULL,
    kind     TEXT NOT NULL,
    title    TEXT NOT NULL,
    content  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sales_logs (
    sid       TEXT PRIMARY KEY,
    customer  TEXT NOT NULL,
    sales     TEXT NOT NULL,
    turns     TEXT NOT NULL
);
"""

_db_lock = threading.RLock()
_db_state = "init"        # init | ready | failed
_db_error: str | None = None


def _connect() -> sqlite3.Connection:
    """打开 SQLite 连接（自动建目录），行以 sqlite3.Row 返回。"""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=5)
    conn.row_factory = sqlite3.Row
    return conn


def _seed_if_empty(conn: sqlite3.Connection) -> dict:
    """逐表判断：表为空则用内置示例数据播种（幂等）。返回各表播种条数。"""
    seeded = {"products": 0, "materials": 0, "salesLogs": 0}
    if conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0:
        for p in _SEED_PRODUCTS.values():
            conn.execute(
                "INSERT INTO products(model, category, specs, price, stock, lead_time, certs)"
                " VALUES(?,?,?,?,?,?,?)",
                (p.model, p.category, json.dumps(p.specs, ensure_ascii=False),
                 float(p.price), int(p.stock), p.lead_time,
                 json.dumps(p.certs, ensure_ascii=False)),
            )
        seeded["products"] = len(_SEED_PRODUCTS)
    if conn.execute("SELECT COUNT(*) FROM materials").fetchone()[0] == 0:
        for m in _SEED_MATERIALS.values():
            conn.execute(
                "INSERT INTO materials(mid, model, kind, title, content) VALUES(?,?,?,?,?)",
                (m.mid, m.model, m.kind, m.title, m.content),
            )
        seeded["materials"] = len(_SEED_MATERIALS)
    if conn.execute("SELECT COUNT(*) FROM sales_logs").fetchone()[0] == 0:
        for s in _SEED_SALES_LOGS.values():
            conn.execute(
                "INSERT INTO sales_logs(sid, customer, sales, turns) VALUES(?,?,?,?)",
                (s.sid, s.customer, s.sales, json.dumps(s.turns, ensure_ascii=False)),
            )
        seeded["salesLogs"] = len(_SEED_SALES_LOGS)
    conn.commit()
    return seeded


def _load_into_cache(conn: sqlite3.Connection) -> dict:
    """从 DB 载入到内存缓存（原地替换，保持外部已持有的 dict 引用有效）。"""
    products: dict[str, Product] = {}
    for row in conn.execute("SELECT * FROM products"):
        products[row["model"]] = Product(
            model=row["model"], category=row["category"],
            specs=json.loads(row["specs"]), price=float(row["price"]),
            stock=int(row["stock"]), lead_time=row["lead_time"],
            certs=json.loads(row["certs"]),
        )
    materials: dict[str, Material] = {}
    for row in conn.execute("SELECT * FROM materials"):
        materials[row["mid"]] = Material(
            mid=row["mid"], model=row["model"], kind=row["kind"],
            title=row["title"], content=row["content"],
        )
    sales_logs: dict[str, SalesLog] = {}
    for row in conn.execute("SELECT * FROM sales_logs"):
        sales_logs[row["sid"]] = SalesLog(
            sid=row["sid"], customer=row["customer"], sales=row["sales"],
            turns=json.loads(row["turns"]),
        )
    PRODUCTS.clear()
    PRODUCTS.update(products)
    MATERIALS.clear()
    MATERIALS.update(materials)
    SALES_LOGS.clear()
    SALES_LOGS.update(sales_logs)
    return {"products": len(products), "materials": len(materials),
            "salesLogs": len(sales_logs)}


def init_db() -> dict:
    """建表 + 空库播种 + 载入内存缓存。DB 不可用时返回 ok=False 并保留内存兜底。"""
    global _db_state, _db_error
    try:
        conn = _connect()
    except Exception as exc:  # noqa: BLE001 连不上 DB → 内存兜底
        _db_state = "failed"
        _db_error = str(exc)
        return {"ok": False, "db": str(DB_PATH), "error": str(exc),
                "counts": {"products": len(PRODUCTS), "materials": len(MATERIALS),
                           "salesLogs": len(SALES_LOGS)}}
    try:
        conn.executescript(_SCHEMA)
        conn.commit()
        seeded = _seed_if_empty(conn)
        counts = _load_into_cache(conn)
        _db_state = "ready"
        _db_error = None
        return {"ok": True, "db": str(DB_PATH), "seeded": seeded, "counts": counts}
    except Exception as exc:  # noqa: BLE001 DB 不可用 → 保留内存兜底
        _db_state = "failed"
        _db_error = str(exc)
        return {"ok": False, "db": str(DB_PATH), "error": str(exc),
                "counts": {"products": len(PRODUCTS), "materials": len(MATERIALS),
                           "salesLogs": len(SALES_LOGS)}}
    finally:
        conn.close()


def _ensure_ready() -> None:
    """首次访问时惰性初始化（线程安全，仅一次）；DB 失败则保持内存兜底。"""
    global _db_state
    if _db_state != "init":
        return
    with _db_lock:
        if _db_state == "init":
            try:
                init_db()
            except Exception as exc:  # noqa: BLE001 任何异常都不影响查询
                _db_state = "failed"
                _db_error = str(exc)


def reload() -> dict:
    """从 DB 重新载入领域数据到内存缓存（供 /api/catalog/reload 调用）。"""
    global _db_state
    with _db_lock:
        try:
            conn = _connect()
        except Exception as exc:  # noqa: BLE001
            _db_state = "failed"
            return {"ok": False, "db": str(DB_PATH), "error": str(exc)}
        try:
            conn.executescript(_SCHEMA)
            conn.commit()
            counts = _load_into_cache(conn)
            _db_state = "ready"
            return {"ok": True, "db": str(DB_PATH), **counts}
        except Exception as exc:  # noqa: BLE001
            _db_state = "failed"
            return {"ok": False, "db": str(DB_PATH), "error": str(exc)}
        finally:
            conn.close()


def db_status() -> dict:
    """返回落库状态（供运维 / 排查）。"""
    return {"db": str(DB_PATH), "state": _db_state, "error": _db_error,
            "products": len(PRODUCTS), "materials": len(MATERIALS),
            "salesLogs": len(SALES_LOGS)}


# --------------------------------------------------------------------------- #
# 查询接口（读内存缓存；缓存由 DB 载入，DB 不可用时回退内置数据）
# --------------------------------------------------------------------------- #
def query_product(model: str) -> dict | None:
    """按型号查商品，不存在返回 None。"""
    _ensure_ready()
    p = PRODUCTS.get((model or "").upper())
    return p.to_dict() if p else None


def search_material(keyword: str) -> list[dict]:
    """按关键词模糊检索素材（标题/内容/型号），返回素材字典列表。"""
    _ensure_ready()
    kw = (keyword or "").lower()
    if not kw:
        return [m.to_dict() for m in MATERIALS.values()]
    out = []
    for m in MATERIALS.values():
        hay = f"{m.title} {m.content} {m.model}".lower()
        if kw in hay:
            out.append(m.to_dict())
    return out


def list_sales_logs() -> list[dict]:
    """列出全部销售对话记录（供销售考核 Agent 使用）。"""
    _ensure_ready()
    return [s.to_dict() for s in SALES_LOGS.values()]


# --------------------------------------------------------------------------- #
# 结构化检索：硬约束先过滤、软意图再排序（filter-then-score）
# --------------------------------------------------------------------------- #
# 结构化字段（价格 / 库存 / 资质 / 参数）是确定性的，绝不该交给向量相似度去猜；
# 语义只负责「客户到底想找什么」这一层，两者叠加顺序是「先过滤后打分」。
_SPEC_TOKEN_SPLIT = re.compile(r"[\s，,、/;；]+")


def _normalize(text: str) -> str:
    """统一大小写与全角空格，便于包含匹配。"""
    return str(text or "").replace("\u3000", " ").strip().lower()


def _spec_hits(specs: dict, filters: dict | None) -> tuple[bool, list[str]]:
    """按 {参数名: 关键词} 校验商品参数：每项都要在对应参数值里出现。

    参数名大小写不敏感；关键词支持多词（用空格/逗号分隔）全部命中。
    """
    if not filters:
        return True, []
    reasons: list[str] = []
    for key, want in filters.items():
        value = ""
        for name, raw in (specs or {}).items():
            if _normalize(name) == _normalize(key):
                value = _normalize(raw)
                break
        if not value:
            return False, []
        for token in _SPEC_TOKEN_SPLIT.split(_normalize(want)):
            if token and token not in value:
                return False, []
        reasons.append(f"{key}={want}")
    return True, reasons


def search_products(
    query: str = "",
    *,
    category: str | None = None,
    price_min: float | None = None,
    price_max: float | None = None,
    min_stock: int = 0,
    certs: list[str] | None = None,
    specs: dict | None = None,
    limit: int = 5,
) -> list[dict]:
    """按「硬约束 + 关键词」检索商品，返回按相关度降序的字典列表。

    与向量检索的区别：价格 / 库存 / 资质 / 参数是确定性条件，先过滤再打分，
    不会出现「语义相近但超预算 / 没资质」的推荐；关键词只影响同一批候选的排序。

    :param query: 自然语言或型号关键词（可空，空则按约束列出候选）
    :param category: 类目包含匹配（如「三相」）
    :param price_min / price_max: 价格区间（含端点）
    :param min_stock: 最小库存
    :param certs: 必须具备的资质（全部满足才算命中）
    :param specs: 参数约束，如 {"准确度": "0.5S", "通信": "4G"}
    :param limit: 返回条数上限
    """
    _ensure_ready()
    size = max(0, int(limit or 0))
    if size == 0:
        return []

    must_certs = [_normalize(c) for c in (certs or []) if _normalize(c)]
    tokens = [t for t in _SPEC_TOKEN_SPLIT.split(_normalize(query)) if t]

    candidates: list[tuple[float, list[str], Product]] = []
    for product in PRODUCTS.values():
        if category and _normalize(category) not in _normalize(product.category):
            continue
        if price_min is not None and product.price < float(price_min):
            continue
        if price_max is not None and product.price > float(price_max):
            continue
        if product.stock < int(min_stock or 0):
            continue
        product_certs = [_normalize(c) for c in product.certs]
        missing = [c for c in must_certs if not any(c in pc for pc in product_certs)]
        if missing:
            continue
        spec_ok, spec_reasons = _spec_hits(product.specs, specs)
        if not spec_ok:
            continue

        # 软意图排序：型号精确命中权重最高，其次类目 / 参数 / 资质
        score = 0.0
        reasons = list(spec_reasons)
        model = _normalize(product.model)
        if tokens and tokens[0] == model:
            score += 10.0
            reasons.append(f"型号精确命中 {product.model}")
        elif tokens and any(t in model for t in tokens):
            score += 5.0
            reasons.append(f"型号匹配 {product.model}")
        haystack = " ".join(
            [
                _normalize(product.category),
                _normalize(" ".join(str(v) for v in (product.specs or {}).values())),
                " ".join(product_certs),
            ]
        )
        for token in tokens:
            if token in haystack and token not in model:
                score += 2.0
                reasons.append(f"关键词 {token}")
        candidates.append((score, reasons, product))

    # 同分按价格升序：预算敏感场景里「便宜且满足」优先
    candidates.sort(key=lambda item: (-item[0], item[2].price))
    return [
        {**product.to_dict(), "score": round(score, 2), "match_reasons": reasons}
        for score, reasons, product in candidates[:size]
    ]


__all__ = [
    "Product",
    "Material",
    "SalesLog",
    "PRODUCTS",
    "MATERIALS",
    "SALES_LOGS",
    "DB_PATH",
    "init_db",
    "reload",
    "db_status",
    "query_product",
    "search_material",
    "list_sales_logs",
    "search_products",
]