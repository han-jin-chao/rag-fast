"""ecom_kb.skills 测试（项目B ecommerce-ai）。

覆盖：schema 解析与校验（id 正则 / 语义化版本 / 描述长度）、registry 扫描与启停持久化、
运行记录聚合、access 角色与部门拒绝、过期判定、governance 高风险复核、runtime 执行链路。

全程离线：技能目录与落盘目录均注入 tmp_path，不触碰仓库 data/。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ecom_kb.skills import (
    SkillRegistry,
    SkillSpec,
    can_use,
    checksum,
    create_review,
    is_expired,
    needs_review,
    parse_skill,
    validate_skill,
)
from ecom_kb.skills import runtime as runtime_mod


def _skill_md(
    skill_id: str = "demo-skill",
    version: str = "1.0.0",
    description: str = "用于测试的技能描述文本",
    **extra: str,
) -> str:
    """构造一份合法的技能 markdown。"""
    lines = [
        "---",
        f"id: {skill_id}",
        "name: 测试技能",
        f"version: {version}",
        f"description: {description}",
    ]
    for key, value in extra.items():
        lines.append(f"{key}: {value}")
    lines += ["---", "", "你是测试技能，请按规范输出。", ""]
    return "\n".join(lines)


def _write_skill(dir_path: Path, filename: str = "demo.md", **kwargs: str) -> Path:
    path = dir_path / filename
    path.write_text(_skill_md(**kwargs), encoding="utf-8")
    return path


# ---------------------------- schema ---------------------------- #
def test_parse_skill_and_checksum():
    raw = _skill_md(
        skill_id="demo-skill",
        version="1.2.3",
        roles="[SALES, ADMIN]",
        high_risk="true",
        expires_at='"2027-01-01"',
    )
    spec = parse_skill(raw)
    assert spec.id == "demo-skill"
    assert spec.name == "测试技能"
    assert spec.version == "1.2.3"
    assert spec.roles == ["SALES", "ADMIN"]
    assert spec.high_risk is True
    assert spec.expires_at == "2027-01-01"
    assert "你是测试技能" in spec.prompt
    assert len(checksum(raw)) == 12
    assert checksum(raw) == checksum(raw)
    assert checksum(raw) != checksum(raw + "x")


def test_validate_skill_ok():
    spec = parse_skill(_skill_md())
    assert validate_skill(spec) == []


def test_validate_skill_rejects_bad_id():
    assert any("id" in e for e in validate_skill(parse_skill(_skill_md(skill_id="Bad_ID"))))
    assert any("id" in e for e in validate_skill(parse_skill(_skill_md(skill_id="ab"))))
    assert any("id" in e for e in validate_skill(parse_skill(_skill_md(skill_id="9start"))))


def test_validate_skill_rejects_bad_version():
    errors = validate_skill(parse_skill(_skill_md(version="1.0")))
    assert any("version" in e for e in errors)


def test_validate_skill_rejects_description_length():
    short = validate_skill(parse_skill(_skill_md(description="太短")))
    assert any("description" in e for e in short)
    long = validate_skill(parse_skill(_skill_md(description="长" * 1025)))
    assert any("description" in e for e in long)


# ---------------------------- registry ---------------------------- #
def test_registry_scan_get_and_list(tmp_path):
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir()
    _write_skill(skills_dir, "a.md", skill_id="alpha-skill")
    _write_skill(skills_dir, "b.md", skill_id="beta-skill")
    # 非法技能：id 大写，应被跳过并记入 errors
    _write_skill(skills_dir, "bad.md", skill_id="BadSkill")

    reg = SkillRegistry(skills_dir=skills_dir, data_dir=tmp_path / "data")
    assert reg.scan()["total"] == 2
    assert [s.id for s in reg.list()] == ["alpha-skill", "beta-skill"]
    assert reg.get("alpha-skill") is not None
    assert reg.get("missing") is None
    assert len(reg.errors) == 1
    assert reg.get("alpha-skill").checksum


def test_registry_set_status_persists(tmp_path):
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir()
    _write_skill(skills_dir, "a.md", skill_id="alpha-skill")
    data_dir = tmp_path / "data"

    reg = SkillRegistry(skills_dir=skills_dir, data_dir=data_dir)
    assert reg.get("alpha-skill").status == "active"
    reg.set_status("alpha-skill", "disabled")
    assert (data_dir / "skill_state.json").is_file()

    # 新实例：覆盖状态应从落盘恢复
    reloaded = SkillRegistry(skills_dir=skills_dir, data_dir=data_dir)
    assert reloaded.get("alpha-skill").status == "disabled"

    with pytest.raises(ValueError):
        reg.set_status("alpha-skill", "draft")
    with pytest.raises(KeyError):
        reg.set_status("missing-skill", "active")


def test_registry_record_run_and_stats(tmp_path):
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir()
    _write_skill(skills_dir, "a.md", skill_id="alpha-skill")
    reg = SkillRegistry(skills_dir=skills_dir, data_dir=tmp_path / "data")

    reg.record_run("alpha-skill", "alice", True, latency_ms=100, trigger="chat")
    reg.record_run("alpha-skill", "bob", True, latency_ms=200, trigger="api")
    reg.record_run("alpha-skill", "carol", False, latency_ms=300, trigger="chat")

    stats = reg.stats()
    assert stats["total"] == 3
    assert stats["ok"] == 2
    assert stats["failed"] == 1
    assert stats["success_rate"] == pytest.approx(0.6667, abs=1e-3)
    assert stats["avg_latency_ms"] == pytest.approx(200.0)
    assert stats["triggers"] == {"chat": 2, "api": 1}

    assert reg.stats("alpha-skill")["total"] == 3
    assert reg.stats("other-skill")["total"] == 0
    assert reg.stats("other-skill")["success_rate"] == 0.0
    assert len(reg.recent_runs(limit=2)) == 2


# ---------------------------- access / governance ---------------------------- #
def test_access_role_and_department_rules():
    spec = SkillSpec(
        id="demo-skill",
        name="测试技能",
        version="1.0.0",
        description="用于测试的技能描述文本",
        roles=["SALES"],
        departments=["销售部"],
    )
    assert can_use(spec, "sales", "销售部") == (True, "")
    ok, reason = can_use(spec, "ENGINEER", "销售部")
    assert ok is False and "无权" in reason
    ok, reason = can_use(spec, "SALES", "市场部")
    assert ok is False and "部门" in reason
    # ADMIN 一律放行
    assert can_use(spec, "ADMIN", "")[0] is True
    # 无角色 / 部门限制时全部放行
    open_spec = SkillSpec(id="open-skill", name="n", version="1.0.0", description="d" * 12)
    assert can_use(open_spec, "ANY", "") == (True, "")


def test_access_expired():
    expired = SkillSpec(
        id="old-skill",
        name="旧技能",
        version="1.0.0",
        description="用于测试的技能描述文本",
        expires_at="2000-01-01",
    )
    assert is_expired(expired) is True
    ok, reason = can_use(expired, "SALES")
    assert ok is False and "过期" in reason
    assert is_expired(SkillSpec(id="x-skill", name="n", version="1.0.0", description="d" * 12)) is False


def test_governance_high_risk_review(tmp_path):
    risky = SkillSpec(
        id="risky-skill",
        name="高风险技能",
        version="1.0.0",
        description="用于测试的技能描述文本",
        high_risk=True,
    )
    safe = SkillSpec(
        id="safe-skill",
        name="安全技能",
        version="1.0.0",
        description="用于测试的技能描述文本",
    )
    assert needs_review(risky) is True
    assert needs_review(safe) is False

    review_id = create_review("risky-skill", "alice", data_dir=tmp_path)
    assert review_id.startswith("RV-")
    records = (tmp_path / "reviews.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(records) == 1
    assert "risky-skill" in records[0]


# ---------------------------- runtime ---------------------------- #
def test_runtime_load_prompt_and_execute_chain(tmp_path, monkeypatch):
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir()
    _write_skill(skills_dir, "ok.md", skill_id="ok-skill")
    _write_skill(skills_dir, "risky.md", skill_id="risky-skill", high_risk="true")
    _write_skill(skills_dir, "locked.md", skill_id="locked-skill", roles="[MANAGER]")

    data_dir = tmp_path / "data"
    monkeypatch.setenv("ECOM_SKILLS_DATA_DIR", str(data_dir))
    reg = SkillRegistry(skills_dir=skills_dir, data_dir=data_dir)
    monkeypatch.setattr(runtime_mod, "registry", reg)

    assert "你是测试技能" in runtime_mod.load_skill_prompt("ok-skill")
    with pytest.raises(KeyError):
        runtime_mod.load_skill_prompt("missing-skill")

    ok_result = runtime_mod.execute(reg.get("ok-skill"), {"q": "x"}, actor="alice", role="SALES")
    assert ok_result["ok"] is True
    assert ok_result["reason"] == ""
    assert "你是测试技能" in ok_result["prompt"]

    denied = runtime_mod.execute(reg.get("locked-skill"), {}, actor="alice", role="SALES")
    assert denied["ok"] is False
    assert "无权" in denied["reason"]
    assert denied["prompt"] == ""

    risky = runtime_mod.execute(reg.get("risky-skill"), {}, actor="alice", role="SALES")
    assert risky["ok"] is False
    assert "复核" in risky["reason"]

    assert reg.stats("ok-skill")["success_rate"] == 1.0
    assert reg.stats("locked-skill")["failed"] == 1
    assert reg.stats("risky-skill")["failed"] == 1
