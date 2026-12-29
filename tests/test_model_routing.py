"""Role-based model routing, escalation, OpenCode profile sync, and model evidence."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from support import DUMMY, ROOT

from factory import attempts, doctor
from factory import model_routing as mr
from factory.loop_common import LoopError

CONFIG = mr.ModelConfig(
    planner="zai/glm-4.6",
    coder="opencode/free-coder",
    coder_escalated="deepseek/deepseek-chat",
    reviewer="deepseek/deepseek-chat",
)


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in ("kanvas.json", "factory.policy.json", "opencode.json"):
        shutil.copy(DUMMY / name, tmp_path / name)
    shutil.copytree(DUMMY / ".agents" / "skills" / "kanvas", tmp_path / ".agents" / "skills" / "kanvas")
    monkeypatch.delenv("KANVAS_BOARD", raising=False)
    return tmp_path


def set_models(project: Path, models: dict[str, Any], file: str = "factory.policy.json") -> None:
    path = project / file
    data = json.loads(path.read_text(encoding="utf-8"))
    data["models"] = models
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def board(project: Path) -> list[str]:
    return ["--board", str(project / "kanvas.json")]


# --- selection -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("tier", "failures", "escalated", "reason"),
    [
        ("tier-1-auto", 0, False, "default coder"),
        ("tier-1-auto", None, False, "default coder"),
        ("tier-2-review", 0, True, "escalated: tier=tier-2-review"),
        ("tier-3-human", 0, True, "escalated: tier=tier-3-human"),
        ("tier-1-auto", 1, True, "escalated: 1 prior failed attempt"),
        ("tier-1-auto", 2, True, "escalated: 2 prior failed attempts"),
    ],
)
def test_coder_escalation(tier: str, failures: int | None, escalated: bool, reason: str) -> None:
    result = mr.select(CONFIG, "coder", "QA-02", tier, failures)
    assert result.escalated is escalated
    assert reason in result.reason
    assert result.model == (CONFIG.coder_escalated if escalated else CONFIG.coder)
    assert result.profile == ("factory-coder-escalated" if escalated else "factory-coder")


def test_planner_and_reviewer_use_their_own_models() -> None:
    assert mr.select(CONFIG, "planner", None, None, None).profile == "factory-planner"
    reviewer = mr.select(CONFIG, "reviewer", None, None, None)
    assert reviewer.model == "deepseek/deepseek-chat" and reviewer.profile == "factory-reviewer"
    with pytest.raises(LoopError):
        mr.select(CONFIG, "judge", None, None, None)


def test_unset_models_mean_the_opencode_default() -> None:
    result = mr.select(mr.ModelConfig(), "coder", "QA-02", "tier-1-auto", 0)
    assert result.model == "" and result.to_dict()["uses_opencode_default"] is True
    assert "OpenCode default" in result.reason
    escalated = mr.select(mr.ModelConfig(coder="a/b"), "coder", "QA-02", "tier-2-review", 0)
    assert escalated.model == "a/b" and "no coder_escalated configured" in escalated.reason
    bare = mr.select(mr.ModelConfig(), "coder", None, "tier-3-human", 0)
    assert "OpenCode default" in bare.reason
    assert "OpenCode default" in mr.select(mr.ModelConfig(), "planner", None, None, None).reason


def test_custom_escalation_rules() -> None:
    config = mr.ModelConfig(coder="a/b", coder_escalated="c/d", escalate_on_tiers=(), escalate_after_failures=2)
    assert not mr.select(config, "coder", None, "tier-3-human", 1).escalated
    assert mr.select(config, "coder", None, "tier-3-human", 2).escalated


# --- configuration -------------------------------------------------------------


def test_missing_section_gives_defaults(project: Path) -> None:
    policy = project / "factory.policy.json"
    data = json.loads(policy.read_text(encoding="utf-8"))
    data.pop("models", None)
    policy.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    config = mr.load_config(project)
    assert config == mr.ModelConfig()


def test_policy_and_opencode_override(project: Path) -> None:
    set_models(project, {"coder": "a/b", "escalate_after_failures": 3})
    assert mr.load_config(project).coder == "a/b"
    assert mr.load_config(project).escalate_after_failures == 3
    set_models(project, {"coder": "x/y", "planner": ""}, "opencode.json")
    config = mr.load_config(project)
    assert config.coder == "x/y" and config.planner == ""


@pytest.mark.parametrize(
    ("models", "fragment"),
    [
        ({"coder": 3}, "must be a string"),
        ({"escalate_on_tiers": ["gold"]}, "escalate_on_tiers"),
        ({"escalate_after_failures": 0}, "escalate_after_failures"),
        ({"escalate_after_failures": True}, "escalate_after_failures"),
    ],
)
def test_invalid_configuration_is_an_error(project: Path, models: dict[str, Any], fragment: str) -> None:
    set_models(project, models)
    with pytest.raises(LoopError, match=fragment):
        mr.load_config(project)
    assert mr.main([*board(project), "validate"]) == 1
    assert mr.main([*board(project), "select", "--role", "coder"]) == 2


def test_models_must_be_an_object(project: Path) -> None:
    set_models(project, ["a"])  # type: ignore[arg-type]
    with pytest.raises(LoopError, match="must be an object"):
        mr.load_config(project)
    (project / "factory.policy.json").write_text("{", encoding="utf-8")
    with pytest.raises(LoopError, match="cannot read"):
        mr.load_config(project)


def test_validate_warns(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    set_models(project, {"coder": "a/b", "reviewer": "a/b", "coder_escalated": "a/b", "planner": "nope", "extra": 1})
    capsys.readouterr()
    assert mr.main([*board(project), "validate"]) == 0
    out = capsys.readouterr().out
    assert "same model as coder" in out
    assert "escalation changes nothing" in out
    assert "provider/model" in out
    assert "unknown key" in out


# --- task context --------------------------------------------------------------


def test_select_reads_tier_and_failed_attempts(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    set_models(project, {"coder": "a/b", "coder_escalated": "c/d"})
    capsys.readouterr()
    assert mr.main([*board(project), "select", "--role", "coder", "--task", "FT-01"]) == 0
    out = capsys.readouterr().out
    assert "model: c/d" in out and "profile: factory-coder-escalated" in out and "tier=tier-2-review" in out

    for message in ("boom",):
        attempts.main([*board(project), "start", "QA-02"])
        attempts.main([*board(project), "record", "QA-02", "--status", "failed", "--message", message])
    capsys.readouterr()
    assert mr.main([*board(project), "select", "--role", "coder", "--task", "qa-02", "--format", "json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["escalated"] is True and data["failed_attempts"] == 1 and data["model"] == "c/d"


def test_human_unblock_starts_a_fresh_window_for_escalation(project: Path) -> None:
    attempts.main([*board(project), "start", "QA-02"])
    attempts.main([*board(project), "record", "QA-02", "--status", "failed", "--message", "boom"])
    assert mr.failed_attempts(project, "QA-02") == 1
    path = project / ".factory/state/attempts/QA-02.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["window_start"] = len(data["attempts"])
    path.write_text(json.dumps(data), encoding="utf-8")
    assert mr.failed_attempts(project, "QA-02") == 0


def test_unknown_task_and_missing_contract(project: Path) -> None:
    assert mr.main([*board(project), "select", "--role", "coder", "--task", "ZZ-99"]) == 2
    assert mr.task_tier(None, "QA-02") is None
    kanvas = json.loads((project / "kanvas.json").read_text(encoding="utf-8"))
    for task in kanvas["tasks"]:
        if task["id"] == "QA-02":
            task["desc"] = "no contract"
    (project / "kanvas.json").write_text(json.dumps(kanvas), encoding="utf-8")
    assert mr.task_tier(project / "kanvas.json", "QA-02") is None


# --- sync-opencode -------------------------------------------------------------


def test_sync_writes_models_and_keeps_permissions(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    before = json.loads((project / "opencode.json").read_text(encoding="utf-8"))
    set_models(project, {"planner": "zai/glm", "coder": "a/b", "coder_escalated": "c/d", "reviewer": "e/f"})
    assert mr.main([*board(project), "sync-opencode", "--check"]) == 1
    assert mr.main([*board(project), "sync-opencode"]) == 0
    after = json.loads((project / "opencode.json").read_text(encoding="utf-8"))
    assert after["permissions"] == before["permissions"]
    assert {"action": "shell", "resource": "*", "effect": "allow"} in after["permissions"]
    models = {name: agent.get("model") for name, agent in after["agents"].items()}
    assert models == {
        "factory-reviewer": "e/f",
        "factory-planner": "zai/glm",
        "factory-coder": "a/b",
        "factory-coder-escalated": "c/d",
    }
    assert after["agents"]["factory-reviewer"]["permissions"] == before["agents"]["factory-reviewer"]["permissions"]
    assert mr.main([*board(project), "sync-opencode", "--check"]) == 0
    capsys.readouterr()
    mr.main([*board(project), "sync-opencode"])
    assert "matches" in capsys.readouterr().out

    # Clearing a model removes it from the profile, back to the OpenCode default.
    set_models(project, {"coder": "a/b"})
    mr.main([*board(project), "sync-opencode"])
    after = json.loads((project / "opencode.json").read_text(encoding="utf-8"))
    assert "model" not in after["agents"]["factory-planner"]


def test_sync_creates_missing_profiles_and_reports_missing_file(project: Path) -> None:
    data = json.loads((project / "opencode.json").read_text(encoding="utf-8"))
    data["agents"] = {}
    (project / "opencode.json").write_text(json.dumps(data), encoding="utf-8")
    _, changes = mr.sync_opencode(project, project / "opencode.json", None, check=True)
    assert sum(c.startswith("add agent") for c in changes) == 4
    with pytest.raises(LoopError):
        mr.sync_opencode(project, project / "missing.json", None, check=False)
    (project / "opencode.json").unlink()
    assert mr.main([*board(project), "sync-opencode"]) == 2


def test_builtin_profiles_when_no_template(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Path, "is_file", lambda self: False)
    agents = mr._template_agents()
    assert set(agents) == set(mr.PROFILES.values())


def test_template_defines_profiles_and_allows_shell_in_v2_format() -> None:
    data = json.loads((ROOT / "templates/opencode/opencode.json").read_text(encoding="utf-8"))
    assert mr.opencode_config_format(data) == "v2"
    assert data["update"] == "disable"
    assert "permission" not in data and "agent" not in data and "autoupdate" not in data
    assert set(mr.PROFILES.values()) <= set(data["agents"])
    assert {"action": "shell", "resource": "*", "effect": "allow"} in data["permissions"]
    assert {"action": "shell", "resource": "git push * master*", "effect": "deny"} in data["permissions"]
    assert {"action": "edit", "resource": "*", "effect": "deny"} in data["agents"]["factory-reviewer"]["permissions"]


def test_sync_opencode_supports_legacy_v1_files(project: Path) -> None:
    legacy = {"permission": {"bash": {"*": "allow"}}, "agent": {}}
    (project / "opencode.json").write_text(json.dumps(legacy), encoding="utf-8")
    assert mr.opencode_config_format(legacy) == "v1"
    set_models(project, {"coder": "a/b"})
    assert mr.main([*board(project), "sync-opencode"]) == 0
    after = json.loads((project / "opencode.json").read_text(encoding="utf-8"))
    assert after["agent"]["factory-coder"]["model"] == "a/b"
    assert "agents" not in after


def test_doctor_checks_opencode_version_against_config_format(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from factory import doctor

    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/opencode" if name == "opencode" else None)
    monkeypatch.setattr(doctor, "_opencode_version", lambda _bin: "2.3.1")
    chk = doctor._check_opencode(project)
    assert chk.status == "ok" and "2.3.1" in chk.detail and "v2" in chk.detail

    monkeypatch.setattr(doctor, "_opencode_version", lambda _bin: "1.19.6")
    chk = doctor._check_opencode(project)
    assert chk.status == "warn" and "does not match" in chk.detail

    (project / "opencode.json").write_text(json.dumps({"permission": {}, "agent": {}}), encoding="utf-8")
    monkeypatch.setattr(doctor, "_opencode_version", lambda _bin: "2.0.18")
    chk = doctor._check_opencode(project)
    assert chk.status == "warn" and "v1" in chk.detail

    monkeypatch.setattr("shutil.which", lambda _name: None)
    chk = doctor._check_opencode(project)
    assert chk.status == "ok" and "not installed" in chk.detail


# --- evidence and doctor -------------------------------------------------------


def test_attempts_record_the_model(project: Path) -> None:
    b = board(project)
    attempts.main([*b, "start", "QA-02", "--model", "a/b"])
    folder = next((project / ".factory/runs/QA-02").iterdir())
    assert json.loads((folder / "run.json").read_text(encoding="utf-8"))["model"] == "a/b"
    assert "- Model: a/b" in (folder / "SUMMARY.md").read_text(encoding="utf-8")
    attempts.main([*b, "start", "QA-02", "--model", "c/d"])  # resumed attempt
    assert json.loads((project / ".factory/state/attempts/QA-02.json").read_text())["attempts"][0]["model"] == "c/d"
    attempts.main([*b, "record", "QA-02", "--status", "passed", "--model", "e/f"])
    assert "- Model: e/f" in (folder / "SUMMARY.md").read_text(encoding="utf-8")
    attempts.main([*b, "start", "QA-03"])
    other = next((project / ".factory/runs/QA-03").iterdir())
    assert "- Model: OpenCode default" in (other / "SUMMARY.md").read_text(encoding="utf-8")


def test_doctor_reports_models(project: Path) -> None:
    checks = {c.name: c for c in doctor.run_checks(project, project / "kanvas.json")}
    assert checks["models"].status == "ok" and "coder=opencode/flint-v1.1-free" in checks["models"].detail
    set_models(project, {"coder": "a/b"})
    checks = {c.name: c for c in doctor.run_checks(project, project / "kanvas.json")}
    assert checks["models"].status == "warn" and "out of sync" in checks["models"].detail
    set_models(project, {"coder": 5})
    checks = {c.name: c for c in doctor.run_checks(project, project / "kanvas.json")}
    assert checks["models"].status == "fail"


def test_bootstrap_update_syncs_profiles(tmp_path: Path) -> None:
    from factory import bootstrap

    project = tmp_path / "p"
    project.mkdir()
    bootstrap.main([str(project)])
    set_models(project, {"coder": "a/b"})
    bootstrap.main([str(project), "--update"])
    data = json.loads((project / "opencode.json").read_text(encoding="utf-8"))
    assert data["agents"]["factory-coder"]["model"] == "a/b"
