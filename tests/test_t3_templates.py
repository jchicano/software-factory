"""T3 Code helper templates: automatic settling of finished factory threads."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from support import ROOT

SETTLE = ROOT / "templates" / "t3" / "factory-t3-settle.sh"
WATCHER = ROOT / "templates" / "t3" / "factory-watcher.sh"


def fake_t3(tmp_path: Path, threads: list[dict[str, object]]) -> tuple[Path, Path]:
    log = tmp_path / "t3-calls.log"
    script = tmp_path / "t3"
    payload = json.dumps(threads)
    script.write_text(
        f"""#!/bin/sh
printf '%s\\n' "$*" >> {log}
if [ "$1" = "thread" ] && [ "$2" = "list" ]; then
  cat <<'JSON'
{payload}
JSON
  exit 0
fi
if [ "$1" = "thread" ] && [ "$2" = "settle" ]; then
  printf '{{"settled":true}}\\n'
  exit 0
fi
exit 1
""",
        encoding="utf-8",
    )
    script.chmod(0o755)
    return script, log


def factory_threads() -> list[dict[str, object]]:
    return [
        {"threadId": "factory-done", "title": "factory: discover opportunities", "status": "completed"},
        {"threadId": "factory-running", "title": "factory: execute contracts", "status": "running"},
        {
            "threadId": "factory-waiting",
            "title": "factory: needs you digest",
            "status": "completed",
            "waitingForInput": True,
        },
        {
            "threadId": "factory-pending",
            "title": "factory: execute contracts",
            "status": "completed",
            "pendingRequestCount": 1,
        },
        {"threadId": "factory-failed", "title": "factory: discover opportunities", "status": "failed"},
        {
            "threadId": "factory-settled",
            "title": "factory: discover opportunities",
            "status": "completed",
            "settled": True,
        },
        {"threadId": "human", "title": "My own thread", "status": "completed"},
    ]


def run(script: Path, *args: str, t3: Path) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "T3": str(t3)}
    return subprocess.run([str(script), *args], env=env, capture_output=True, text=True, check=False)


def test_settle_only_completed_factory_threads(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    t3, log = fake_t3(tmp_path, factory_threads())
    result = run(SETTLE, str(project), t3=t3)
    assert result.returncode == 0, result.stderr
    assert result.stdout == "settled factory-done\n"
    settles = [line for line in log.read_text(encoding="utf-8").splitlines() if line.startswith("thread settle ")]
    assert settles == ["thread settle factory-done --json"]


def test_settle_dry_run_and_disabled_by_dry_run_env(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    t3, log = fake_t3(tmp_path, factory_threads())
    result = run(SETTLE, str(project), "--dry-run", t3=t3)
    assert result.returncode == 0, result.stderr
    assert result.stdout == "would settle factory-done\n"
    env = {**os.environ, "T3": str(t3), "DRY_RUN": "1"}
    result = subprocess.run([str(SETTLE), str(project)], env=env, capture_output=True, text=True, check=False)
    assert result.returncode == 0 and "would settle factory-done" in result.stdout
    assert "thread settle" not in log.read_text(encoding="utf-8")


def test_settle_tolerates_unavailable_t3(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    t3 = tmp_path / "missing-t3"
    result = run(SETTLE, str(project), t3=t3)
    assert result.returncode == 0 and result.stdout == ""


def test_watcher_once_settles_finished_threads_after_its_check(tmp_path: Path) -> None:
    project = tmp_path / "project"
    factory = project / ".factory"
    factory.mkdir(parents=True)
    runner = factory / "run"
    log = tmp_path / "watcher-calls.log"
    runner.write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> {log}\nexit 0\n', encoding="utf-8")
    runner.chmod(0o755)
    t3, t3_log = fake_t3(tmp_path, factory_threads())
    result = run(WATCHER, str(project), "once", t3=t3)
    assert result.returncode == 0, result.stderr
    assert "watcher --once --ade t3" in log.read_text(encoding="utf-8")
    assert "thread settle factory-done --json" in t3_log.read_text(encoding="utf-8")
    t3_log.write_text("", encoding="utf-8")
    env = {**os.environ, "T3": str(t3), "DRY_RUN": "1"}
    result = subprocess.run([str(WATCHER), str(project), "once"], env=env, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    assert "thread settle" not in t3_log.read_text(encoding="utf-8")


WORKFLOWS = ROOT / "templates" / "t3" / "factory-t3-workflows.sh"


def test_install_workflows_renders_one_file_per_project(tmp_path: Path) -> None:
    project = tmp_path / "My Project"
    project.mkdir()
    (project / "kanvas.json").write_text("{}", encoding="utf-8")
    out_dir = tmp_path / "workflows"
    env = {**os.environ, "T3_WORKFLOWS_DIR": str(out_dir)}
    result = subprocess.run([str(WORKFLOWS), str(project)], env=env, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    target = out_dir / "factory-my-project.ts"
    assert target.is_file()
    text = target.read_text(encoding="utf-8")
    assert "__PROJECT__" not in text and "__BOARD__" not in text and "__SLUG__" not in text
    assert "__PRUNE_SCRIPT__" not in text
    assert json.dumps(str(project)) in text
    assert json.dumps(str(project / "kanvas.json")) in text
    assert 'const SLUG = "my-project";' in text
    assert 'every("1 minute")' in text and 'daily("08:00"' in text and 'daily("18:00"' in text
    assert "factory-${SLUG}-cleanup" in text and '"--project", PROJECT' in text
    assert "prune_closed_worktrees.py" in text
    # A task created manually without a contract must still wake the execute workflow.
    assert '"needs-contract", "--state", "proposed,todo", "--json"' in text
    assert "...actionableTasks(), ...contractableTasks(), ...recoverableTasks()" in text
    # A resumed task still in todo is marked doing before the agent starts.
    assert '"claim"' in text and 'kanvasRun(["start", precheck.task])' in text
    # Human corrections become checks; a REWORK stop waits for the human's replan decision.
    assert "follow the correct skill" in text and "--check" in text and "REWORK/replan" in text
    # Internal review rounds are capped: the prompt tells the agent to stop when review_check exits 3.
    assert "review_check exits 3" in text and "do not loop on a third review" in text
    again = subprocess.run([str(WORKFLOWS), str(project)], env=env, capture_output=True, text=True, check=False)
    assert again.returncode == 0 and target.read_text(encoding="utf-8") == text


def test_prune_script_requires_project_and_has_no_personal_paths() -> None:
    script = ROOT / "scripts" / "prune_closed_worktrees.py"
    assert "/Users/mac/projects" not in script.read_text(encoding="utf-8")
    result = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, check=False)
    assert result.returncode == 2 and "--project" in result.stderr


def test_install_workflows_dry_run_and_missing_board(tmp_path: Path) -> None:
    project = tmp_path / "demo"
    project.mkdir()
    missing = subprocess.run([str(WORKFLOWS), str(project)], capture_output=True, text=True, check=False)
    assert missing.returncode == 2 and "no kanvas.json" in missing.stderr
    (project / "kanvas.json").write_text("{}", encoding="utf-8")
    out_dir = tmp_path / "workflows"
    env = {**os.environ, "T3_WORKFLOWS_DIR": str(out_dir), "DRY_RUN": "1"}
    result = subprocess.run([str(WORKFLOWS), str(project)], env=env, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    assert "factory-${SLUG}-execute" in result.stdout
    assert not out_dir.exists()
