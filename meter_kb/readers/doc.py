"""提供已入库文件的全文纯文本，供检索结果的「全文预览 / 全文下载」使用。

为什么不直接读 data/docs 下的物理文件：
容器通过 Docker Desktop 的 virtiofs 挂载读取「子目录 + 长中文文件名」的
文件时，读到的内容会与宿主不一致（MD5 对不上、文件头错乱），导致
python-docx / pypdf 等解析失败或得到乱码。Milvus 中保存的是入库时
正确解析出的切块文本，因此改为按 file_name 查出该文件的全部切块，
按 block_idx 升序拼接还原全文，完全不依赖容器读物理文件。
"""

from ..config import MILVUS_COLLECTION
from ..index import make_milvus_client

# 文本超长时的软上限：超过则截断并标记，避免超大文件把接口 / 前端拖垮
MAX_PREVIEW_CHARS = 2_000_000  # 约 200 万字符（中文约 4MB 文本）

# 单文件切块查询上限：一个文件的切块数远低于此，留足余量
_CHUNK_QUERY_LIMIT = 16384

# block_idx 缺失时的兜底排序值（排到末尾）
_MAX_BLOCK_IDX = 1 << 30


def read_document_text(file_name: str) -> dict:
    """从向量索引读取已入库文件的全文纯文本（切块拼接还原）。

    返回 {"content": str, "format": str, "truncated": bool, "source": str}。
    file_name 不在索引中 → 抛 FileNotFoundError。
    """
    client = make_milvus_client()
    try:
        # filter 用双引号包裹字符串字面量；文件名内的双引号做转义兜底
        # （Windows 文件名不允许双引号，此处仅为防御性编程）
        safe = file_name.replace('"', '\\"')
        rows = client.query(
            collection_name=MILVUS_COLLECTION,
            filter=f'file_name == "{safe}"',
            output_fields=["text", "block_idx"],
            limit=_CHUNK_QUERY_LIMIT,
        )
    finally:
        client.close()

    if not rows:
        raise FileNotFoundError(file_name)

    # 按切块序号升序还原文档顺序；缺序号的块排到末尾
    rows.sort(
        key=lambda r: (
            r.get("block_idx") if r.get("block_idx") is not None else _MAX_BLOCK_IDX
        )
    )
    content = "\n".join((r.get("text") or "") for r in rows)

    truncated = len(content) > MAX_PREVIEW_CHARS
    if truncated:
        content = content[:MAX_PREVIEW_CHARS]

    # 格式取自文件名后缀，仅供前端展示（不再用于选择解析器）
    ext = ""
    dot = file_name.rfind(".")
    if dot != -1:
        ext = file_name[dot + 1 :].lower()

    return {
        "content": content,
        "format": ext,
        "truncated": truncated,
        "source": "index",
    }
