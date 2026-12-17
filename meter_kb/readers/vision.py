"""图片理解：调用多模态大模型识别截图 / 照片中的文字与关键信息。

用途：问答框上传图片后，先由这里把图片转成文字描述，再走正常的检索与回答流程。
模型与文本对话共用 config.py 里的配置（LongCat-2.5 支持图片输入）。
"""

from __future__ import annotations

import base64
import mimetypes

from langchain_core.messages import HumanMessage

from ..llm import make_chat_llm

_PROMPT = (
    "你是电表企业知识库的识别助手。请识别并提取这张图片中的文字与关键信息，"
    "包括但不限于：故障码、标准编号（如 DL/T 645、DL/T 698）、报文内容、"
    "校准参数、误差数据、电压电流范围、铭牌参数、仪表状态。"
    "先用一句话说明图片类型（手册截图 / 故障码照片 / 报文截图 / 校表装置界面 / 电表铭牌 / 图纸局部等），"
    "再列出识别出的文字与参数。若确实没有可识别文字，请简述图片内容。"
)


def describe_image(file_name: str, data: bytes) -> str:
    """把图片交给视觉模型识别，返回中文描述文本。"""
    mime = mimetypes.guess_type(file_name)[0] or "image/png"
    b64 = base64.b64encode(data).decode("ascii")
    llm = make_chat_llm(temperature=0.1, streaming=False)
    message = HumanMessage(
        content=[
            {"type": "text", "text": _PROMPT},
            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
        ]
    )
    result = llm.invoke([message])
    return (result.content or "").strip() or "（图片识别无结果）"
