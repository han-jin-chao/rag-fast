"""技能治理：高风险复核判定与复核单生成。"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from pathlib import Path

from .registry import default_data_dir
from .schema import SkillSpec


def needs_review(spec: SkillSpec) -> bool:
    """高风险技能必须人工复核。"""
    return bool(spec.high_risk)


def create_review(
    skill_id: str, actor: str, data_dir: str | Path | None = None
) -> str:
    """生成一张复核单（落 data/skills/reviews.jsonl），返回复核单号。"""
    review_id = f"RV-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}"
    record = {
        "review_id": review_id,
        "skill_id": str(skill_id),
        "actor": str(actor or "anonymous"),
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "status": "pending",
    }
    base = Path(data_dir) if data_dir else default_data_dir()
    try:
        base.mkdir(parents=True, exist_ok=True)
        with (base / "reviews.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        # 复核单落盘失败不阻断主流程，单号仍然返回
        pass
    return review_id
