"""问答附件接口：把前端上传的文档 / 图片转成纯文本，随本轮问题一起参与检索与回答。

为什么要单独一步：聊天主流程需要 SSE 流式，而附件解析（尤其图片走视觉模型）耗时较长，
拆成独立接口后前端可以先「上传并解析」，再带着解析结果发起流式问答。
"""

import sys
from pathlib import Path

from fastapi import APIRouter, File, UploadFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from meter_kb.readers.attachment import (  # noqa: E402
    extract_text,
    is_image,
    is_supported,
)
from meter_kb.readers.vision import describe_image  # noqa: E402

router = APIRouter()

# 单附件大小上限：图片走 base64 会膨胀约 1/3，给足余量
MAX_FILE_BYTES = 15 * 1024 * 1024


def _extract_one(upload: UploadFile) -> dict:
    name = upload.filename or "未命名"
    suffix = Path(name).suffix.lower()
    if not is_supported(name):
        return {
            "fileName": name,
            "kind": "unsupported",
            "text": f"（不支持的格式：{suffix or '无后缀'}）",
        }

    data = upload.file.read()
    if len(data) > MAX_FILE_BYTES:
        return {
            "fileName": name,
            "kind": "too_large",
            "text": "（文件超过 15MB，未解析）",
        }

    try:
        if is_image(name):
            return {
                "fileName": name,
                "kind": "image",
                "text": describe_image(name, data),
            }
        text = extract_text(name, data)
        if not text:
            return {
                "fileName": name,
                "kind": "document",
                "text": "（文档中未解析出文字）",
            }
        return {"fileName": name, "kind": "document", "text": text}
    except Exception as exc:  # 解析失败不阻断问答，把原因作为文本交给模型
        return {"fileName": name, "kind": "error", "text": f"（解析失败：{exc}）"}


@router.post("/attachments")
def extract_attachments(files: list[UploadFile] = File(default=[])):
    """批量解析附件，返回 [{fileName, kind, text}]；无文件时返回空数组。"""
    return [_extract_one(f) for f in files]
