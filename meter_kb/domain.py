"""电表专业域判断：判定问题是否属于电表知识库范畴。

域标记由 chat.py 通过 config.configurable["domain"] 注入，
web_search 工具执行前读取该标记，域内问题禁止联网（强制走知识库）。
本模块只做判定，不持有状态。
"""

import re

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

# 电表型号代号：DDZY608 / DTZ1352 / DTSD341 等（d 开头 + 1~5 位字母 + 3 位以上数字）。
# 用户常直接问「DTZ1352 的额定电压」，不含任何 DOMAIN_KEYWORDS 字样，
# 实测被判为域外并转联网检索（SearXNG），本条规则用于把型号提问拉回知识库。
MODEL_PATTERN = re.compile(r"d[a-z]{1,5}[-_]?\d{3,}", re.IGNORECASE)

# 电表参数词：与型号一起出现时同样属于专业域。
DOMAIN_PARAM_KEYWORDS = [
    "额定电压",
    "额定电流",
    "参比电压",
    "参比电流",
    "启动电流",
    "基本电流",
    "最大电流",
    "准确度等级",
    "脉冲常数",
    "电压规格",
    "电流规格",
    "接线方式",
    "通信地址",
    "波特率",
]


def is_meter_domain(question: str) -> bool:
    """粗判问题是否属于电表专业域：命中专业词 / 参数词 / 型号即域内，通用前缀即域外。"""
    q = (question or "").strip().lower()
    if not q:
        return False
    if any(q.startswith(p) for p in GENERIC_PREFIXES):
        return False
    if any(k in q for k in DOMAIN_KEYWORDS):
        return True
    if any(k in q for k in DOMAIN_PARAM_KEYWORDS):
        return True
    return MODEL_PATTERN.search(q) is not None
