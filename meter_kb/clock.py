"""系统时间类问题的本地直答：不调用模型、不联网，毫秒级返回。

解决两个问题：
1. 「今天星期几」这类问题走 Agent+联网又慢又搜不准（搜索结果不含当天日期）；
2. 给 Agent / RAG 提供统一的当前时间上下文，避免模型对日期判断失误。
"""

import re
from datetime import datetime, timedelta

from .domain import is_meter_domain

_WEEKDAYS = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")
_OFFSET_WORDS = {
    "前天": -2,
    "昨天": -1,
    "昨日": -1,
    "今天": 0,
    "今日": 0,
    "明天": 1,
    "明日": 1,
    "后天": 2,
}
_ASK_WORDS = (
    "几号",
    "几月几号",
    "几月几日",
    "日期",
    "星期",
    "周几",
    "礼拜",
    "几点",
    "什么时间",
)
_TIME_ASK_WORDS = ("几点", "什么时间", "现在时间", "当前时间")


def is_time_question(question: str) -> bool:
    """判断是否为可本地直答的日期/时间问题（不拦截电表专业问题）。"""
    q = (question or "").strip()
    if not q or len(q) > 30:
        return False
    if not any(w in q for w in _ASK_WORDS):
        return False
    if re.search(r"\d{4}\s*年", q):  # 用户指定了具体年份，交给模型理解
        return False
    return not is_meter_domain(q)


def answer_time_question(question: str) -> str | None:
    """本地直接生成中文时间答复；不是时间问题返回 None。"""
    if not is_time_question(question):
        return None
    q = question.strip()
    offset = 0
    label = ""
    for word, delta in _OFFSET_WORDS.items():
        if word in q:
            offset = delta
            label = word
            break
    now = datetime.now()
    target = now + timedelta(days=offset)
    date_text = f"{target.year}年{target.month}月{target.day}日"
    week = _WEEKDAYS[target.weekday()]
    if any(w in q for w in _TIME_ASK_WORDS):
        return f"现在是 {date_text} {now:%H:%M}，{week}。"
    if label and label not in ("今天", "今日"):
        return f"{label}是 {date_text}，{week}。"
    return f"今天是 {date_text}，{week}。"


def now_context() -> str:
    """给模型注入的当前时间上下文（一行文本）。"""
    now = datetime.now()
    return f"当前系统时间：{now:%Y-%m-%d %H:%M}，{_WEEKDAYS[now.weekday()]}"
