"""把修正后的评测集标注同步到 SQL Server `eval_case` 表（生成幂等 SQL，不直接连库）。

背景：`meter-kb-platform` 的评测中心读 `eval_case` 表；harness 用 JSON。
2026-12-26 修复标注后（`scripts/fix_eval_labels.py` → `meter_golden_v2_clean`），
库里仍是旧的单文档标注，需要同步，否则两边口径不一致。

生成内容：
  · 备份表 `eval_case_bak_<日期>`（仅当不存在时）；
  · 幂等新增 `label_audit` 列；
  · 按 `case_code` 逐条 UPDATE `expected_docs` + `label_audit`；
  · 末尾输出校验 SQL（总条数 / 多文档条数 / 不可判定条数）。

用法：
  python scripts/export_eval_cases_sql.py                 # 生成 SQL 到 data/eval/sync_eval_case_labels.sql
  python scripts/export_eval_cases_sql.py --print-count   # 只打印将更新的条数

退出码：0 成功；1 输入异常。
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if not (ROOT / "meter_kb").exists():
    ROOT = Path("/app")

DEFAULT_DATASET = ROOT / "data/eval/datasets/meter_golden_v2_clean.v1.0.json"
DEFAULT_OUT = ROOT / "data/eval/sync_eval_case_labels.sql"


def sql_str(value: str) -> str:
    """转成 SQL Server 的 N'...' 字面量（单引号双写转义）。"""
    return "N'" + (value or "").replace("'", "''") + "'"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成 eval_case 标注同步 SQL")
    parser.add_argument("--dataset", default=str(DEFAULT_DATASET))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--print-count", action="store_true", help="只打印将更新的条数，不落盘")
    args = parser.parse_args(argv)

    src = Path(args.dataset)
    if not src.exists():
        print(f"数据集不存在：{src}", file=sys.stderr)
        return 1
    cases = json.loads(src.read_text(encoding="utf-8")).get("cases") or []
    if not cases:
        print("数据集为空", file=sys.stderr)
        return 1

    rows = []
    for case in cases:
        docs = case.get("expectedDocs") or []
        audit = case.get("labelAudit") or {}
        rows.append(
            (
                str(case.get("id") or ""),
                ";".join(str(d) for d in docs),
                json.dumps(
                    {
                        "flag": audit.get("flag", "ok"),
                        "method": audit.get("method", ""),
                        "docCoverage": audit.get("docCoverage"),
                        "sourceCoverage": audit.get("sourceCoverage"),
                        "keyCoverage": audit.get("keyCoverage"),
                    },
                    ensure_ascii=False,
                ),
            )
        )

    changed = sum(1 for _, docs, _ in rows if ";" in docs)
    if args.print_count:
        print(f"cases={len(rows)} 多文档标注={changed}")
        return 0

    stamp = datetime.now().strftime("%Y%m%d")
    bak = f"eval_case_bak_{stamp}"
    lines = [
        f"-- 由 scripts/export_eval_cases_sql.py 生成（{src.name}）",
        f"-- 幂等：备份表已存在则跳过；label_audit 列已存在则跳过",
        f"IF OBJECT_ID('{bak}', 'U') IS NULL SELECT * INTO {bak} FROM eval_case;",
        "GO",
        "IF COL_LENGTH('eval_case','label_audit') IS NULL ALTER TABLE eval_case ADD label_audit NVARCHAR(500) NULL;",
        "GO",
        "SET NOCOUNT ON;",
        "DECLARE @updated INT = 0;",
    ]
    for code, docs, audit in rows:
        lines.append(
            "UPDATE eval_case SET expected_docs = "
            f"{sql_str(docs)}, label_audit = {sql_str(audit)}, update_time = GETDATE() "
            f"WHERE case_code = {sql_str(code)} AND (ISNULL(expected_docs,'') <> {sql_str(docs)} "
            f"OR ISNULL(label_audit,'') <> {sql_str(audit)});"
            "\nSET @updated = @updated + @@ROWCOUNT;"
        )
    lines += [
        "",
        "SELECT @updated AS updated_rows;",
        "SELECT COUNT(*) AS total, SUM(CASE WHEN expected_docs LIKE '%;%' THEN 1 ELSE 0 END) AS multi_doc, "
        "SUM(CASE WHEN label_audit LIKE '%answer_not_covered%' THEN 1 ELSE 0 END) AS not_covered FROM eval_case;",
        "SET NOCOUNT OFF;",
    ]

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"cases={len(rows)} 多文档={changed} sql={out}")
    print(out.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
