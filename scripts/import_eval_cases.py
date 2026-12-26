"""把黄金评测集映射为 eval_case 表结构，可选批量导入到平台后端。

用法：
  python scripts/import_eval_cases.py --limit 5            # 只生成映射 JSON（不导入）
  python scripts/import_eval_cases.py --import             # 生成并分批导入（admin 登录）
  python scripts/import_eval_cases.py --token <jwt> --import

默认只生成映射 JSON，不触网；--import 时才登录并 POST /api/eval/cases/import。
仅用标准库 urllib.request，不引入 requests。
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from collections import Counter, OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 分组 → case_code 前缀
GROUP_CODE = {
    "准确度等级": "ACC",
    "误差检定": "ERR",
    "通信规约": "COM",
    "故障码": "FLT",
    "选型参数": "SEL",
    "招投标": "BID",
    "接线安装": "INS",
    "运维检修": "OPM",
    "防窃电": "ANT",
    "网络安全": "SEC",
    "质量体系": "QMS",
    "项目管理": "PJM",
    "标准法规": "REG",
    "出口合规": "EXP",
    "其它": "GEN",
}

# 分组 → category
GROUP_CATEGORY = {
    "准确度等级": "功能",
    "误差检定": "功能",
    "通信规约": "功能",
    "故障码": "功能",
    "选型参数": "功能",
    "接线安装": "功能",
    "运维检修": "回归",
    "防窃电": "安全",
    "网络安全": "安全",
    "招投标": "合规",
    "质量体系": "合规",
    "项目管理": "合规",
    "标准法规": "合规",
    "出口合规": "合规",
    "其它": "功能",
}

# difficulty → priority
PRIORITY_MAP = {"hard": "P0", "medium": "P1", "easy": "P2"}
DEFAULT_PRIORITY = "P1"

PRECONDITION = "电表知识库已索引，检索服务可用"
OWNER = "评测组"
TEST_TYPE = "评测"
VERSION = "1.0"
STATUS = "active"
SOURCE = "manual"


def map_case(raw: dict, code: str, seq: int) -> dict:
    """单条原始评测用例 → eval_case 字段（camelCase，匹配导入接口）。"""
    group = str(raw.get("group", "其它"))
    difficulty = str(raw.get("difficulty") or "medium")
    expected_answer = str(raw.get("expectedAnswer") or "")
    tags = raw.get("tags") or []
    docs = raw.get("expectedDocs") or []
    return OrderedDict(
        [
            ("caseCode", f"EVT-{code}-{seq:04d}"),
            ("groupName", group),
            ("category", GROUP_CATEGORY.get(group, "功能")),
            ("priority", PRIORITY_MAP.get(difficulty, DEFAULT_PRIORITY)),
            ("question", str(raw.get("question") or "")),
            ("expectedAnswer", expected_answer),
            ("expectedDocs", ",".join(str(d) for d in docs)),
            ("precondition", PRECONDITION),
            ("acceptanceCriteria", f"回答需覆盖：{expected_answer[:60]}..."),
            ("owner", OWNER),
            ("tags", ",".join(str(t) for t in tags)),
            ("difficulty", difficulty),
            ("testType", TEST_TYPE),
            ("version", VERSION),
            ("status", STATUS),
            ("enabled", 1),
            ("source", SOURCE),
        ]
    )


def build_cases(source: dict, limit: int | None) -> list[dict]:
    raw_cases = source.get("cases") or []
    if limit is not None:
        raw_cases = raw_cases[:limit]
    seq_by_group: Counter = Counter()
    out: list[dict] = []
    for raw in raw_cases:
        group = str(raw.get("group", "其它"))
        seq_by_group[group] += 1
        code = GROUP_CODE.get(group, "GEN")
        out.append(map_case(raw, code, seq_by_group[group]))
    return out


def http_post_json(url: str, payload: dict, token: str | None = None) -> dict:
    """POST JSON，返回解析后的响应体；HTTP 错误抛出 urllib.error.HTTPError。"""
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=60) as resp:
        body = resp.read().decode("utf-8")
    return json.loads(body) if body else {}


def login(api: str, username: str, password: str) -> str:
    body = http_post_json(f"{api.rstrip('/')}/api/auth/login", {"username": username, "password": password})
    token = (body.get("data") or {}).get("token")
    if not token:
        raise SystemExit(f"登录失败：{body}")
    return token


def do_import(api: str, token: str, cases: list[dict], batch_size: int) -> int:
    """分批导入；返回退出码（有错误 1，否则 0）。"""
    url = f"{api.rstrip('/')}/api/eval/cases/import"
    total_imported = total_skipped = 0
    errors: list = []
    batches = [cases[i : i + batch_size] for i in range(0, len(cases), batch_size)]
    for idx, batch in enumerate(batches, 1):
        try:
            body = http_post_json(url, {"cases": batch}, token)
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", errors="replace")
            print(f"批次 {idx}/{len(batches)} HTTP {e.code}: {detail[:200]}")
            errors.append(f"batch {idx}: HTTP {e.code} {detail[:200]}")
            continue
        except urllib.error.URLError as e:
            print(f"批次 {idx}/{len(batches)} 网络错误: {e.reason}")
            errors.append(f"batch {idx}: {e.reason}")
            continue
        if body.get("code") != 0:
            msg = body.get("message")
            print(f"批次 {idx}/{len(batches)} 业务失败: {msg}")
            errors.append(f"batch {idx}: {msg}")
            continue
        data = body.get("data") or {}
        imported = data.get("imported", 0)
        skipped = data.get("skipped", 0)
        total_imported += imported
        total_skipped += skipped
        errors.extend(data.get("errors") or [])
        print(f"批次 {idx}/{len(batches)} imported={imported} skipped={skipped}")

    print(f"汇总 imported={total_imported} skipped={total_skipped} errors={len(errors)}")
    if errors:
        print("errors 前 10 条：")
        for e in errors[:10]:
            print(f"  - {e}")
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="黄金评测集 → eval_case 映射 / 批量导入")
    parser.add_argument("--source", default="data/eval/datasets/meter_golden_v2_base.json", help="源数据集路径")
    parser.add_argument("--out", default="data/eval/eval_cases_enterprise.json", help="映射结果输出路径")
    parser.add_argument("--api", default="http://localhost:8080", help="平台后端地址")
    parser.add_argument("--token", default=None, help="admin JWT；不给则用用户名密码登录")
    parser.add_argument("--username", default="admin", help="登录用户名（--token 缺省时）")
    parser.add_argument("--password", default="admin123", help="登录密码（--token 缺省时）")
    parser.add_argument("--import", dest="do_import", action="store_true", help="生成后分批导入（默认只生成）")
    parser.add_argument("--dry-run", dest="dry_run", action="store_true", help="等价于不加 --import")
    parser.add_argument("--batch-size", type=int, default=100, help="每批导入条数")
    parser.add_argument("--limit", type=int, default=None, help="限制条数（调试用）")
    args = parser.parse_args()

    source_path = Path(args.source)
    if not source_path.is_absolute():
        source_path = ROOT / source_path
    source = json.loads(source_path.read_text(encoding="utf-8"))

    cases = build_cases(source, args.limit)
    out_path = Path(args.out)
    if not out_path.is_absolute():
        out_path = ROOT / out_path
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(cases, ensure_ascii=False, indent=2), encoding="utf-8")

    groups = Counter(c["groupName"] for c in cases)
    priorities = Counter(c["priority"] for c in cases)
    print(f"总条数 {len(cases)}")
    print("分组分布 " + json.dumps(dict(groups), ensure_ascii=False))
    print("优先级分布 " + json.dumps(dict(priorities), ensure_ascii=False))
    print(f"已生成 {out_path}")

    if args.do_import and not args.dry_run:
        token = args.token or login(args.api, args.username, args.password)
        return do_import(args.api, token, cases, args.batch_size)
    return 0


if __name__ == "__main__":
    sys.exit(main())
