"""数据规模实测：语料统计 + 向量库行数（回应面经第 4 题「知识库数据规模多大」）。

统计口径必须说清楚，否则数字没有意义：
  · files        = 目录下参与入库的文件数（按 SUPPORTED_EXTS 过滤）
  · total_chars  = 按 UTF-8 解码后的字符数（中文 1 字 = 1 char，与切块/embedding 的计量一致）
  · total_bytes  = 磁盘字节数（中文 UTF-8 约 3 字节/字，所以 bytes 明显大于 chars）
  · vector rows  = Milvus 集合里实际写入的 chunk 数（不是文档数）

设计取舍：pymilvus 缺失或 Milvus 未启动时返回 rows=None 并说明原因，
不抛异常，保证面试机上一条命令也能跑完。
"""

from __future__ import annotations

from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]

try:  # 配置段纯标准库，可安全导入
    from ..config import DOCS_DIR, MILVUS_COLLECTION, MILVUS_TOKEN, MILVUS_URI, SUPPORTED_EXTS
except Exception:  # noqa: BLE001
    DOCS_DIR = "data/docs"
    MILVUS_COLLECTION = "meter_docs"
    MILVUS_URI = "http://localhost:19530"
    MILVUS_TOKEN = "root:Milvus"
    SUPPORTED_EXTS = [".txt", ".md", ".docx", ".pdf", ".xlsx", ".xls", ".pptx", ".csv"]


def _resolve_docs_dir(docs_dir: str | Path | None) -> Path:
    """解析文档目录：绝对路径直接用；相对路径依次尝试 cwd 与仓库根。"""
    raw = Path(docs_dir) if docs_dir else Path(DOCS_DIR)
    if raw.is_absolute():
        return raw
    for base in (Path.cwd(), _REPO_ROOT):
        candidate = base / raw
        if candidate.exists():
            return candidate
    return _REPO_ROOT / raw


def corpus_stats(docs_dir: str | Path | None = None) -> dict:
    """统计语料目录：文件数、字符数、字节数、按扩展名分组、平均/最大字符数。"""
    root = _resolve_docs_dir(docs_dir)
    allowed = {e.lower() for e in SUPPORTED_EXTS}
    files = 0
    total_chars = 0
    total_bytes = 0
    max_chars = 0
    max_file = ""
    by_ext: dict[str, dict] = {}

    if root.exists() and root.is_dir():
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in allowed:
                continue
            data = path.read_bytes()
            text = data.decode("utf-8", errors="replace")
            chars = len(text)
            files += 1
            total_chars += chars
            total_bytes += len(data)
            if chars > max_chars:
                max_chars, max_file = chars, path.name
            bucket = by_ext.setdefault(path.suffix.lower(), {"files": 0, "chars": 0, "bytes": 0})
            bucket["files"] += 1
            bucket["chars"] += chars
            bucket["bytes"] += len(data)

    return {
        "dir": str(root),
        "exists": root.exists(),
        "files": files,
        "total_chars": total_chars,
        "total_bytes": total_bytes,
        "avg_chars": round(total_chars / files, 1) if files else 0,
        "max_chars": max_chars,
        "max_file": max_file,
        "by_ext": by_ext,
        "supported_exts": sorted(allowed),
    }


def vector_stats(collection: str | None = None) -> dict:
    """查询 Milvus 集合行数（chunk 数）；不可用时 rows=None 并给出原因。"""
    name = collection or MILVUS_COLLECTION
    try:
        from pymilvus import MilvusClient
    except Exception as exc:  # noqa: BLE001 - 缺依赖是预期分支
        return {
            "collection": name,
            "rows": None,
            "available": False,
            "error": f"pymilvus 未安装（{type(exc).__name__}: {exc}）",
        }

    client = None
    try:
        client = MilvusClient(uri=MILVUS_URI, token=MILVUS_TOKEN)
        if not client.has_collection(collection_name=name):
            return {
                "collection": name,
                "rows": None,
                "available": False,
                "error": f"集合 {name} 不存在（Milvus 可连，但尚未建索引）",
            }
        rows = None
        try:
            result = client.query(
                collection_name=name, filter="", output_fields=["count(*)"], limit=1
            )
            if result:
                rows = int(result[0].get("count(*)", 0))
        except Exception:  # noqa: BLE001 - 旧版本不支持 count(*)，回退分页计数
            total = 0
            page = 16384
            offset = 0
            while True:
                batch = client.query(
                    collection_name=name, filter="", output_fields=["id"], limit=page, offset=offset
                )
                if not batch:
                    break
                total += len(batch)
                if len(batch) < page:
                    break
                offset += page
            rows = total
        return {
            "collection": name,
            "rows": rows,
            "available": True,
            "uri": MILVUS_URI,
            "error": None,
        }
    except Exception as exc:  # noqa: BLE001 - Milvus 未启动/网络不通
        return {
            "collection": name,
            "rows": None,
            "available": False,
            "uri": MILVUS_URI,
            "error": f"{type(exc).__name__}: {exc}",
        }
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:  # noqa: BLE001
                pass


def scale_report(docs_dir: str | Path | None = None) -> str:
    """输出 Markdown 数据规模报告（含统计口径与可复现命令）。"""
    cs = corpus_stats(docs_dir)
    vs = vector_stats()

    lines = [
        "## 数据规模实测",
        "",
        f"- 语料目录：`{cs['dir']}`（exists={cs['exists']}）",
        f"- 文档数：**{cs['files']}** 个（仅统计 SUPPORTED_EXTS：{', '.join(cs['supported_exts'])}）",
        f"- 总字符数：**{cs['total_chars']}** chars；总字节数：{cs['total_bytes']} bytes（中文 UTF-8 ≈3 字节/字）",
        f"- 平均每文件：{cs['avg_chars']} chars；最大：{cs['max_chars']} chars（{cs['max_file'] or '-'}）",
        "",
        "| 扩展名 | 文件数 | 字符数 | 字节数 |",
        "| --- | --- | --- | --- |",
    ]
    for ext, bucket in sorted(cs["by_ext"].items()):
        lines.append(f"| {ext} | {bucket['files']} | {bucket['chars']} | {bucket['bytes']} |")

    lines += ["", "### 向量库（Milvus）"]
    if vs["available"]:
        lines.append(f"- 集合 `{vs['collection']}`：**{vs['rows']}** 条 chunk（1 chunk = 1 条向量）")
        lines.append(f"- 连接：{vs.get('uri', '-')}")
    else:
        lines.append(f"- 集合 `{vs['collection']}`：rows=None（{vs['error']}）")
        lines.append("- 说明：向量行数需在 Milvus 启动且已建索引后查询；语料统计不受影响。")

    lines += [
        "",
        "### 统计口径与复现命令",
        "",
        "```bash",
        "# 语料字符数（按 UTF-8 解码，与切块/embedding 口径一致）",
        "python -c \"from meter_kb.interview_kit import corpus_stats; print(corpus_stats())\"",
        "",
        "# Milvus 行数（需 pymilvus + Milvus 已启动）",
        "python -c \"from meter_kb.interview_kit import vector_stats; print(vector_stats())\"",
        "```",
        "",
        "注意：文档数 ≠ 向量条目数。一个文档会被切成多个 chunk（子块 1024 字 / 母块 2048 字），"
        "向量条目数 = 子块数，通常远大于文档数。",
    ]
    return "\n".join(lines)


if __name__ == "__main__":  # pragma: no cover - 手动演示
    print(scale_report())
