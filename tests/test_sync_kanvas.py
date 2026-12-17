"""The .factory/sync-kanvas helper, end to end: a real git remote and a fake gh."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from support import DUMMY, ROOT

GIT_ID = {
    "GIT_AUTHOR_NAME": "test",
    "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "test",
    "GIT_COMMITTER_EMAIL": "test@example.com",
}

FAKE_GH = """#!/bin/sh
# Fake gh: answers "pr view <n>" and "pr list" from files next to it.
echo "$*" >> "$(dirname "$0")/calls.log"
case "$2" in
  view) cat "$(dirname "$0")/view.tsv" ;;
  list) cat "$(dirname "$0")/list.tsv" ;;
esac
"""


def git(cwd: Path, *args: str) -> str:
    env = {**os.environ, **GIT_ID}
    return subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True, check=True).stdout


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """The pilot as a git checkout of a bare 'origin', with the current engine installed."""
    work = tmp_path / "work"
    shutil.copytree(DUMMY, work, ignore=shutil.ignore_patterns(".venv", "__pycache__", ".pytest_cache"))
    subprocess.run(
        [sys.executable, "-m", "factory.bootstrap", str(work), "--update"], cwd=ROOT, check=True, capture_output=True
    )
    remote = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "master", str(remote))
    git(work, "init", "-q", "-b", "master")
    git(work, "add", "-A")
    git(work, "commit", "-qm", "initial")
    git(work, "remote", "add", "origin", str(remote))
    git(work, "push", "-q", "origin", "master")
    return work


@pytest.fixture
def gh(tmp_path: Path) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "gh"
    fake.write_text(FAKE_GH, encoding="utf-8")
    fake.chmod(0o755)
    (bin_dir / "view.tsv").write_text("", encoding="utf-8")
    (bin_dir / "list.tsv").write_text("", encoding="utf-8")
    return bin_dir


def sync(project: Path, gh: Path, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
    full = {
        **{k: v for k, v in os.environ.items() if k not in ("GH_TOKEN", "KANVAS_BOARD", "GITHUB_REPOSITORY")},
        "PATH": f"{gh}{os.pathsep}{os.environ['PATH']}",
        "FACTORY_GIT_NAME": "jchicano",
        "FACTORY_GIT_EMAIL": "1+jchicano@users.noreply.github.com",
        **env,
    }
    return subprocess.run(
        [str(project / ".factory" / "sync-kanvas"), *args],
        cwd=project,
        env=full,
        capture_output=True,
        text=True,
        check=False,
    )


def remote_board(project: Path) -> dict[str, dict[str, object]]:
    git(project, "fetch", "-q", "origin", "master")
    data = json.loads(git(project, "show", "FETCH_HEAD:kanvas.json"))
    return {t["id"]: t for t in data["tasks"]}


def remote_log(project: Path) -> list[str]:
    git(project, "fetch", "-q", "origin", "master")
    return git(project, "log", "--format=%an <%ae>|%s", "FETCH_HEAD").splitlines()


def test_installed_by_bootstrap_as_an_executable(project: Path) -> None:
    script = project / ".factory" / "sync-kanvas"
    assert os.access(script, os.X_OK)
    assert script.read_bytes() == (ROOT / "templates" / "project" / "sync-kanvas").read_bytes()


def test_merged_pr_marks_its_task_done_and_pushes_once(project: Path, gh: Path) -> None:
    (gh / "view.tsv").write_text("7\tfactory/QA-02\t3a5d1f38e2437\tQA-02: business rules\n", encoding="utf-8")
    result = sync(project, gh, "master", "7", REPO="acme/app")
    assert result.returncode == 0, result.stderr
    assert "Pushed: chore(kanvas): mark QA-02 done after PR #7 [skip ci]" in result.stdout
    board = remote_board(project)
    assert board["QA-02"]["state"] == "done"
    assert board["QA-02"]["notes"] == [
        {"at": board["QA-02"]["notes"][0]["at"], "by": "factory", "text": "Merged via PR #7 (3a5d1f3)."}  # type: ignore[index]
    ]
    log = remote_log(project)
    assert (
        log[0] == "jchicano <1+jchicano@users.noreply.github.com>|chore(kanvas): mark QA-02 done after PR #7 [skip ci]"
    )
    assert (gh / "calls.log").read_text(encoding="utf-8").startswith("pr view 7 --repo acme/app --json")

    again = sync(project, gh, "master", "7")
    assert again.returncode == 0, again.stderr
    assert "skip: QA-02 is already done" in again.stdout
    assert "The board is already up to date." in again.stdout
    assert remote_log(project) == log


def test_catch_up_mode_marks_every_merged_factory_pr(project: Path, gh: Path) -> None:
    (gh / "list.tsv").write_text(
        "6\tfactory/QA-01\tcccccccccc\tQA-01: done long ago\n"
        "8\tfactory/QA-02\taaaaaaaaaa\tQA-02: docs\n"
        "9\tfactory/QA-02-followup\tdddddddddd\tQA-02: follow-up\n"
        "10\tfactory/QA-03\tbbbbbbbbbb\tQA-03: property tests\n",
        encoding="utf-8",
    )
    result = sync(project, gh, "master", GH_TOKEN="not-a-real-token")  # header path; a file remote ignores it
    assert result.returncode == 0, result.stderr
    assert remote_log(project)[0].endswith("|chore(kanvas): mark QA-02, QA-03 done after merged PRs [skip ci]")
    board = remote_board(project)
    assert (board["QA-02"]["state"], board["QA-03"]["state"]) == ("done", "done")
    assert [n["text"] for n in board["QA-02"]["notes"]] == ["Merged via PR #8 (aaaaaaa)."]  # type: ignore[attr-defined]
    assert "pr list --state merged --base master" in (gh / "calls.log").read_text(encoding="utf-8")


def test_unmerged_or_unrelated_prs_change_nothing(project: Path, gh: Path) -> None:
    before = remote_log(project)
    result = sync(project, gh, "master", "3")
    assert result.returncode == 0
    assert "No merged factory/* pull requests to sync." in result.stdout
    (gh / "view.tsv").write_text("4\tfactory/QA-99\tabc\tQA-99: unknown\n", encoding="utf-8")
    result = sync(project, gh, "master", "4")
    assert "skip: QA-99 is not on the board" in result.stdout
    assert remote_log(project) == before


def test_without_kanvas_json_it_is_a_no_op(project: Path, gh: Path) -> None:
    (project / "kanvas.json").unlink()
    result = sync(project, gh, "master", "7")
    assert result.returncode == 0
    assert "No kanvas.json" in result.stdout
    assert not (gh / "calls.log").exists()


def test_usage(project: Path, gh: Path) -> None:
    result = sync(project, gh)
    assert result.returncode == 2
    assert "usage:" in result.stderr


def reject_pushes(project: Path, times: int) -> Path:
    """A pre-receive hook on origin that rejects the next <times> pushes, as if master moved."""
    hook = project.parent / "origin.git" / "hooks" / "pre-receive"
    counter = project.parent / "rejections"
    counter.write_text(str(times), encoding="utf-8")
    hook.write_text(
        f"""#!/bin/sh
left=$(cat "{counter}")
if [ "$left" -gt 0 ]; then echo $((left - 1)) > "{counter}"; echo "rejected" >&2; exit 1; fi
""",
        encoding="utf-8",
    )
    hook.chmod(0o755)
    return counter


def test_retries_when_the_push_is_rejected(project: Path, gh: Path) -> None:
    reject_pushes(project, 1)
    (gh / "view.tsv").write_text("7\tfactory/QA-02\t3a5d1f3\tQA-02: docs\n", encoding="utf-8")
    result = sync(project, gh, "master", "7")
    assert result.returncode == 0, result.stderr
    assert "retrying (2/3)" in result.stdout
    assert remote_board(project)["QA-02"]["state"] == "done"
    assert len(remote_log(project)) == 2


def test_gives_up_after_three_rejected_pushes(project: Path, gh: Path) -> None:
    reject_pushes(project, 3)
    (gh / "view.tsv").write_text("7\tfactory/QA-02\t3a5d1f3\tQA-02: docs\n", encoding="utf-8")
    result = sync(project, gh, "master", "7")
    assert result.returncode == 1
    assert "Could not push the board after 3 attempts." in result.stderr
    assert remote_board(project)["QA-02"]["state"] == "todo"
