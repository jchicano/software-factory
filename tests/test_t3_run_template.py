"""Shell-level tests for templates/t3/factory-t3-run.sh with a stub t3 CLI."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest
from support import ROOT

RUNNER = ROOT / "templates" / "t3" / "factory-t3-run.sh"


def write_runner_project(
    tmp_path: Path,
    *,
    models: dict[str, str] | None = None,
    task_state: str = "todo",
) -> Path:
    project = tmp_path / "project"
    (project / ".factory").mkdir(parents=True)
    factory_run = project / ".factory" / "run"
    factory_run.write_text(
        "#!/bin/sh\n"
        "mod=$1; shift\n"
        f'PYTHONPATH={shlex.quote(str(ROOT))} exec {shlex.quote(sys.executable)} -m "factory.$mod" "$@"\n',
        encoding="utf-8",
    )
    factory_run.chmod(0o755)
    policy: dict[str, object] = {}
    if models is not None:
        policy["models"] = models
    (project / "factory.policy.json").write_text(json.dumps(policy), encoding="utf-8")
    if task_state == "proposed":
        tasks = [
            {
                "id": "QA-01",
                "title": "Proposal",
                "state": "proposed",
                "at": "2026-12-17T09:00:27Z",
                "by": "human",
                "desc": "A proposal",
            }
        ]
    else:
        contract = {
            "goal": "Do the task",
            "inputs": ["src/app.py"],
            "output": "A change",
            "constraints": ["Minimal change"],
            "done_when": ["cmd: make check"],
            "reversibility_tier": "tier-1-auto",
        }
        desc = "Do the task\n\n```factory-contract\n" + json.dumps(contract) + "\n```"
        tasks = [
            {
                "id": "QA-01",
                "title": "Demo task",
                "state": "todo",
                "at": "2026-12-17T09:00:27Z",
                "by": "human",
                "desc": desc,
            }
        ]
    board = {"kanvas": 1, "title": "Demo", "groups": [], "tasks": tasks}
    (project / "kanvas.json").write_text(json.dumps(board), encoding="utf-8")
    return project


def fake_t3(tmp_path: Path) -> tuple[Path, Path]:
    """A t3 stub that records argv and enforces the real CLI's flag validation rules."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "t3.log"
    t3 = bin_dir / "t3"
    t3.write_text(
        "#!/bin/sh\n"
        f"printf '%s\\n' '---CALL---' >> {shlex.quote(str(log))}\n"
        'for arg in "$@"; do\n'
        f"  printf '%s\\n' \"$arg\" >> {shlex.quote(str(log))}\n"
        "done\n"
        "provider=0\n"
        "model=0\n"
        'for arg in "$@"; do\n'
        '  case "$arg" in\n'
        '    --local) echo "Unrecognized flag: --local in command t3 thread start" >&2; exit 1 ;;\n'
        "    --provider) provider=1 ;;\n"
        "    --model) model=1 ;;\n"
        "  esac\n"
        "done\n"
        'if [ "$provider" = 1 ] && [ "$model" = 0 ]; then\n'
        '  echo "--provider and --model go together." >&2\n'
        "  exit 1\n"
        "fi\n"
        "exit 0\n",
        encoding="utf-8",
    )
    t3.chmod(0o755)
    (bin_dir / "python3").symlink_to(sys.executable)
    gh = bin_dir / "gh"
    gh.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    gh.chmod(0o755)
    return bin_dir, log


def run_runner(project: Path, bin_dir: Path, mode: str, **env_overrides: str) -> subprocess.CompletedProcess[str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in ("DRY_RUN", "T3_WAIT", "KANVAS_BOARD", "T3_BASE_BRANCH", "T3_PROVIDER")
    }
    env.update({"T3": str(bin_dir / "t3"), "PATH": f"{bin_dir}:{env.get('PATH', '')}"})
    env.update(env_overrides)
    return subprocess.run(
        ["sh", str(RUNNER), str(project), mode],
        cwd=project,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def t3_calls(log: Path) -> list[list[str]]:
    if not log.is_file():
        return []
    calls: list[list[str]] = []
    for line in log.read_text(encoding="utf-8").splitlines():
        if line == "---CALL---":
            calls.append([])
        elif calls:
            calls[-1].append(line)
    return calls


def flag_value(call: list[str], flag: str) -> str | None:
    if flag not in call:
        return None
    return call[call.index(flag) + 1]


def test_execute_passes_provider_and_model_when_configured(tmp_path: Path) -> None:
    project = write_runner_project(tmp_path, models={"coder": "openai/coder-model"})
    bin_dir, log = fake_t3(tmp_path)
    result = run_runner(project, bin_dir, "execute", T3_PROVIDER="test-provider")
    assert result.returncode == 0, result.stderr
    calls = t3_calls(log)
    assert len(calls) == 1
    call = calls[0]
    assert call[:3] == ["thread", "start", str(project)]
    assert f"KANVAS_BOARD={project}/kanvas.json" in call[3]
    assert flag_value(call, "--worktree") == "master"
    assert flag_value(call, "--title") == "factory: execute contracts"
    assert flag_value(call, "--provider") == "test-provider"
    assert flag_value(call, "--model") == "openai/coder-model"


def test_execute_omits_provider_and_model_for_default_model(tmp_path: Path) -> None:
    project = write_runner_project(tmp_path, models=None)
    bin_dir, log = fake_t3(tmp_path)
    result = run_runner(project, bin_dir, "execute", T3_PROVIDER="test-provider")
    assert result.returncode == 0, result.stderr
    calls = t3_calls(log)
    assert len(calls) == 1
    assert "--provider" not in calls[0]
    assert "--model" not in calls[0]


def test_discover_passes_provider_and_model_when_configured(tmp_path: Path) -> None:
    project = write_runner_project(tmp_path, models={"planner": "openai/planner-model", "coder": "openai/coder-model"})
    bin_dir, log = fake_t3(tmp_path)
    result = run_runner(project, bin_dir, "discover", T3_PROVIDER="test-provider")
    assert result.returncode == 0, result.stderr
    calls = t3_calls(log)
    assert len(calls) == 1
    call = calls[0]
    assert call[:3] == ["thread", "start", str(project)]
    assert flag_value(call, "--worktree") == "master"
    assert flag_value(call, "--title") == "factory: discover opportunities"
    assert flag_value(call, "--provider") == "test-provider"
    assert flag_value(call, "--model") == "openai/planner-model"


def test_discover_omits_provider_and_model_for_default_model(tmp_path: Path) -> None:
    project = write_runner_project(tmp_path, models=None)
    bin_dir, log = fake_t3(tmp_path)
    result = run_runner(project, bin_dir, "discover", T3_PROVIDER="test-provider")
    assert result.returncode == 0, result.stderr
    calls = t3_calls(log)
    assert len(calls) == 1
    assert "--provider" not in calls[0]
    assert "--model" not in calls[0]


@pytest.mark.parametrize("models", [None, {"planner": "openai/planner-model", "coder": "openai/coder-model"}])
def test_digest_uses_valid_t3_invocation_without_local_or_unpaired_provider(
    tmp_path: Path, models: dict[str, str] | None
) -> None:
    project = write_runner_project(tmp_path, models=models, task_state="proposed")
    bin_dir, log = fake_t3(tmp_path)
    result = run_runner(project, bin_dir, "digest", T3_PROVIDER="test-provider")
    assert result.returncode == 0, result.stderr
    calls = t3_calls(log)
    assert len(calls) == 1
    call = calls[0]
    assert call[:3] == ["thread", "start", str(project)]
    assert flag_value(call, "--title") == "factory: needs you digest"
    assert "--local" not in call
    assert "--provider" not in call
    assert "--model" not in call
    assert "--worktree" not in call


def test_dry_run_and_wait_keep_working(tmp_path: Path) -> None:
    project = write_runner_project(tmp_path, models={"coder": "openai/coder-model"})
    bin_dir, log = fake_t3(tmp_path)
    result = run_runner(project, bin_dir, "execute", DRY_RUN="1", T3_WAIT="1")
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("DRY_RUN:")
    assert "'--provider' 'opencode' '--model' 'openai/coder-model'" in result.stdout
    assert "'--wait'" in result.stdout
    assert t3_calls(log) == []
