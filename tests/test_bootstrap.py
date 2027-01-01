from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from support import DUMMY, KANVAS_PY

from factory import bootstrap
from factory.bootstrap import FACTORY_LINE, KANVAS_LINE, main


def test_fresh_project_gets_everything(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([str(tmp_path), "--name", "Demo"]) == 0
    expected = [p.target for p in bootstrap.plan_files("Demo")]
    assert all((tmp_path / t).is_file() for t in expected)
    assert json.loads((tmp_path / "kanvas.json").read_text(encoding="utf-8"))["title"] == "Demo"
    agents = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    assert agents.startswith("# Demo") and KANVAS_LINE in agents and FACTORY_LINE in agents
    for name in ("PRODUCT.md", "DESIGN.md", "SECURITY.md"):
        doc = tmp_path / "docs" / name
        assert doc.is_file()
        assert f"docs/{name}" in agents
        assert "Not applicable" in doc.read_text(encoding="utf-8")
    verify = tmp_path / "docs" / "VERIFY.md"
    assert verify.is_file()
    assert "## Check your work" in agents and "docs/VERIFY.md" in agents
    assert ".agents/skills/correct/" in agents
    assert (tmp_path / ".agents" / "skills" / "correct" / "SKILL.md").is_file()
    verify_text = verify.read_text(encoding="utf-8")
    assert "Fill this for this project" in verify_text
    assert "## Fast inner loop" in verify_text and "## Browser QA" in verify_text
    assert os.access(tmp_path / ".factory" / "run", os.X_OK)
    json.loads((tmp_path / "opencode.json").read_text(encoding="utf-8"))
    assert main([str(tmp_path), "--check"]) == 0


def test_vendored_engine_runs_without_the_factory(tmp_path: Path) -> None:
    main([str(tmp_path)])
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    result = subprocess.run(
        [str(tmp_path / ".factory" / "run"), "risk_gate", "--files", "docs/a.md"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("tier-1-auto")
    no_args = subprocess.run([str(tmp_path / ".factory" / "run")], capture_output=True, text=True, check=False)
    assert no_args.returncode == 2


def test_existing_files_are_kept_and_updates_are_explicit(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "AGENTS.md").write_text("# Mine\n", encoding="utf-8")
    main([str(tmp_path)])
    out = capsys.readouterr().out
    assert "kept      AGENTS.md" in out
    assert KANVAS_LINE in out and FACTORY_LINE in out
    assert (tmp_path / "AGENTS.md").read_text(encoding="utf-8") == "# Mine\n"

    engine = tmp_path / ".factory" / "factory" / "risk_gate.py"
    engine.write_text("# old\n", encoding="utf-8")
    (tmp_path / "factory.policy.json").write_text("{}\n", encoding="utf-8")
    assert main([str(tmp_path), "--check"]) == 1
    assert "outdated  .factory/factory/risk_gate.py" in capsys.readouterr().out
    assert main([str(tmp_path), "--update", "--dry-run"]) == 0
    assert engine.read_text(encoding="utf-8") == "# old\n"
    assert main([str(tmp_path), "--update"]) == 0
    assert main([str(tmp_path), "--check"]) == 0
    assert (tmp_path / "factory.policy.json").read_text(encoding="utf-8") == "{}\n"  # seed: not overwritten
    assert main([str(tmp_path), "--force"]) == 0
    assert (tmp_path / "AGENTS.md").read_text(encoding="utf-8").startswith("# " + tmp_path.name)


def test_docs_seeds_keep_edits_on_update_and_are_not_flagged(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([str(tmp_path)]) == 0
    for name in ("PRODUCT.md", "DESIGN.md", "SECURITY.md"):
        (tmp_path / "docs" / name).write_text(f"# {name} local edit\n", encoding="utf-8")
    capsys.readouterr()
    assert main([str(tmp_path), "--check"]) == 0
    assert "outdated  docs/" not in capsys.readouterr().out
    assert main([str(tmp_path), "--update"]) == 0
    out = capsys.readouterr().out
    assert "kept      docs/PRODUCT.md" in out
    for name in ("PRODUCT.md", "DESIGN.md", "SECURITY.md"):
        assert (tmp_path / "docs" / name).read_text(encoding="utf-8") == f"# {name} local edit\n"


def test_verify_guide_keeps_edits_on_update_and_is_not_flagged(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([str(tmp_path)]) == 0
    verify = tmp_path / "docs" / "VERIFY.md"
    verify.write_text("# Local verification guide\n", encoding="utf-8")
    capsys.readouterr()
    assert main([str(tmp_path), "--check"]) == 0
    assert "outdated  docs/VERIFY.md" not in capsys.readouterr().out
    assert main([str(tmp_path), "--update"]) == 0
    out = capsys.readouterr().out
    assert "kept      docs/VERIFY.md" in out
    assert verify.read_text(encoding="utf-8") == "# Local verification guide\n"


def test_update_propagates_workflow_fixes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Regression: CI and gate fixes in the factory must reach projects that are already connected."""
    main([str(tmp_path)])
    gate = tmp_path / ".github" / "workflows" / "factory-gate.yml"
    template = bootstrap.FACTORY_ROOT / "templates" / "github-workflows" / "factory-gate.yml"
    gate.write_text("name: factory-gate\n# an older copy\n", encoding="utf-8")
    capsys.readouterr()
    assert main([str(tmp_path), "--check"]) == 1
    assert "outdated  .github/workflows/factory-gate.yml" in capsys.readouterr().out
    assert main([str(tmp_path), "--update"]) == 0
    assert "update    .github/workflows/factory-gate.yml" in capsys.readouterr().out
    assert gate.read_bytes() == template.read_bytes()
    assert main([str(tmp_path), "--check"]) == 0


def test_agents_md_hint_is_silent_when_already_linked(tmp_path: Path) -> None:
    assert bootstrap.agents_md_hint(tmp_path) is None
    (tmp_path / "AGENTS.md").write_text(f"{KANVAS_LINE}\n{FACTORY_LINE}\n", encoding="utf-8")
    assert bootstrap.agents_md_hint(tmp_path) is None


def test_kanvas_init(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("KANVAS_CMD", f"python3 {KANVAS_PY}")
    assert main([str(tmp_path), "--kanvas"]) == 0
    assert (tmp_path / ".agents" / "skills" / "kanvas" / "kanvas.py").is_file()
    assert "kept      kanvas.json" in capsys.readouterr().out
    monkeypatch.setenv("KANVAS_CMD", "python3 -c raise SystemExit(3)")
    assert main([str(tmp_path), "--kanvas"]) == 1


def test_kanvas_command_lookup(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("KANVAS_CMD", raising=False)
    calls: list[list[str]] = []

    def fake_run(cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "ok", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(shutil, "which", lambda name: "/x" if name == "kanvas" else None)
    bootstrap.kanvas_init(tmp_path)
    monkeypatch.setattr(shutil, "which", lambda name: "/x" if name == "uvx" else None)
    bootstrap.kanvas_init(tmp_path)
    assert [c[:2] for c in calls] == [["kanvas", "init"], ["uvx", "kanvas-board"]]
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(RuntimeError, match="uvx"):
        bootstrap.kanvas_init(tmp_path)


def test_missing_project_dir(tmp_path: Path) -> None:
    assert main([str(tmp_path / "nope")]) == 2


def test_pilot_engine_is_in_sync() -> None:
    assert bootstrap.drift(DUMMY, bootstrap.plan_files(DUMMY.name)) == []
