"""版面解析结果缓存：同一文件重复解析时不再重复渲染 / OCR / 调视觉模型。

背景：全量重建（`rebuild_with_version`）会重新读一遍所有文档；含扫描页的 PDF
每页要一次渲染 + 一次 OCR + 一次视觉模型调用，重复解析的代价很高。

缓存键 = `sha256(绝对路径 | 文件大小 | mtime_ns | 解析配置)`：
- 文件内容变了（size / mtime 变）→ 键变，自动失效
- 配置变了（阈值 / DPI / 开关）→ 键变，自动失效

只缓存**可 JSON 序列化的结果**（text / tables / meta / images 的引用信息），
图片字节不进缓存（体量大且用完即丢）。

任何异常（磁盘满 / 权限 / 损坏 JSON）都静默降级为「不缓存」，不影响入库。
"""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

log = logging.getLogger(__name__)

# 缓存文件上限：超过后按修改时间删最旧的，避免 data/cache 无限增长
_MAX_FILES = 2000
# 单条缓存正文上限：超大 PDF（如几百页扫描件）整篇 Markdown 可能几十 MB，
# 缓存它既占盘又没收益（这种文件很少重复解析），直接不缓存
_MAX_TEXT_CHARS = 4_000_000


def _cache_root() -> Path:
    try:
        from ..config import LAYOUT_CACHE_DIR

        return Path(LAYOUT_CACHE_DIR)
    except Exception:  # noqa: BLE001 config 不可用时用默认路径
        return Path(__file__).resolve().parent.parent.parent / "data" / "cache" / "layout"


def _cache_enabled() -> bool:
    try:
        from ..config import LAYOUT_SUMMARY

        return bool(LAYOUT_SUMMARY.get("cache_enabled", True))
    except Exception:  # noqa: BLE001
        return True


def _cache_key(file_path, options: dict | None) -> str:
    path = Path(file_path)
    stat = path.stat()
    raw = "|".join(
        [
            str(path.resolve()),
            str(stat.st_size),
            str(stat.st_mtime_ns),
            json.dumps(options or {}, sort_keys=True, ensure_ascii=False),
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def load(file_path, options: dict | None) -> dict | None:
    """读缓存；未命中 / 不可用 / 内容损坏都返回 None。"""
    if not _cache_enabled():
        return None
    try:
        path = _cache_root() / f"{_cache_key(file_path, options)}.json"
        if not path.is_file():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or "meta" not in data:
            return None
        return data
    except Exception as exc:  # noqa: BLE001 缓存读失败不影响解析
        log.debug("版面缓存读取失败 %s：%s", Path(file_path).name, exc)
        return None


def save(file_path, options: dict | None, result: dict) -> None:
    """写缓存；失败静默。正文超限时跳过（大文件不值得占盘）。"""
    if not _cache_enabled():
        return
    try:
        if len(result.get("text") or "") > _MAX_TEXT_CHARS:
            log.debug("版面缓存跳过（正文超限）%s", Path(file_path).name)
            return
        root = _cache_root()
        root.mkdir(parents=True, exist_ok=True)
        path = root / f"{_cache_key(file_path, options)}.json"
        path.write_text(
            json.dumps(result, ensure_ascii=False, default=str), encoding="utf-8"
        )
        _evict(root)
    except Exception as exc:  # noqa: BLE001 缓存写失败不影响解析
        log.debug("版面缓存写入失败 %s：%s", Path(file_path).name, exc)


def _evict(root: Path) -> None:
    """超过上限时删最旧的文件（按 mtime）。"""
    try:
        files = [p for p in root.glob("*.json") if p.is_file()]
        if len(files) <= _MAX_FILES:
            return
        files.sort(key=lambda p: p.stat().st_mtime)
        for old in files[: len(files) - _MAX_FILES]:
            try:
                old.unlink()
            except OSError:
                continue
    except Exception:  # noqa: BLE001 清理失败不影响主流程
        return


def clear() -> int:
    """清空缓存，返回删除的文件数（供运维/测试用）。"""
    try:
        root = _cache_root()
        files = list(root.glob("*.json"))
        for path in files:
            try:
                path.unlink()
            except OSError:
                continue
        return len(files)
    except Exception:  # noqa: BLE001
        return 0
