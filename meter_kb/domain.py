"""电表专业域判断：判定问题是否属于电表知识库范畴。

域标记由 chat.py 通过 config.configurable["domain"] 注入，
web_search 工具执行前读取该标记，域内问题禁止联网（强制走知识库）。
本模块只做判定，不持有状态。
"""

DOMAIN_KEYWORDS = [
    "电表",
    "电能表",
    "表计",
    "智能表",
    "单相",
    "三相",
    "关口表",
    "dl/t 645",
    "dl/t698",
    "698",
    "645",
    "报文",
    "帧",
    "校验和",
    "校准",
    "检定",
    "误差",
    "精度",
    "需量",
    "费率",
    "时钟",
    "err-",
    "故障码",
    "报警",
    "黑屏",
    "抄表",
    "采集",
    "通信",
    "rs485",
    "载波",
    "规约",
    "说明书",
    "规程",
    "参数",
    "型号",
    "铭牌",
    "电池",
    "继电器",
    "费控",
    "预付费",
    "端子",
    "接线",
    # 投标/技术规范类也属电表专业域，走知识库而不是联网
    "投标",
    "招标",
    "技术规范书",
    "规范书",
    "标书",
    "偏离表",
    "选型",
]
GENERIC_PREFIXES = (
    "今天",
    "明天",
    "昨天",
    "现在",
    "几号",
    "星期",
    "天气",
    "新闻",
    "翻译",
    "写一篇",
    "帮我写",
    "代码",
    "python",
    "java",
    "历史",
    "股票",
    "汇率",
    "你是谁",
    "你能做什么",
)


def is_meter_domain(question: str) -> bool:
    """粗判问题是否属于电表专业域：命中专业词即域内，命中通用前缀即域外。"""
    q = (question or "").strip().lower()
    if not q:
        return False
    if any(q.startswith(p) for p in GENERIC_PREFIXES):
        return False
    return any(k in q for k in DOMAIN_KEYWORDS)
