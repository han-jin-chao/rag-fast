"""电商领域静态数据底座：商品 / 素材 / 销售对话样例。

骨架阶段用内存数据（不接数据库），让四个 Agent 与 MCP 工具有真实可调用的数据。
后续可平滑替换为 SQL Server 表 / 电商中台接口，调用方无需改动。

数据结构：
  Product   商品（型号 / 类别 / 参数 / 价格 / 库存 / 交期 / 资质）
  Material  素材（规格书 / 图片 / 宣传文案，绑定商品）
  SalesLog  销售对话记录（用于销售考核 Agent 质检）
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field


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
# 内置示例数据（工业品 / 电表行业，便于与项目A 知识库形成上下游呼应）
# --------------------------------------------------------------------------- #
PRODUCTS: dict[str, Product] = {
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

MATERIALS: dict[str, Material] = {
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

SALES_LOGS: dict[str, SalesLog] = {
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


def query_product(model: str) -> dict | None:
    """按型号查商品，不存在返回 None。"""
    p = PRODUCTS.get(model.upper())
    return p.to_dict() if p else None


def search_material(keyword: str) -> list[dict]:
    """按关键词模糊检索素材（标题/内容/型号），返回素材字典列表。"""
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
    return [s.to_dict() for s in SALES_LOGS.values()]


__all__ = [
    "Product",
    "Material",
    "SalesLog",
    "query_product",
    "search_material",
    "list_sales_logs",
]
