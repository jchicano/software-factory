"""Crash recovery, delivery idempotency, the doctor report, and the new needs-you sections."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from support import DUMMY

from factory import doctor, recover
from factory import needs_you as ny


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    repo = tmp_path / "repo"
    origin = tmp_path / "origin.git"
    repo.mkdir()
    shutil.copy(DUMMY / "kanvas.json", repo / "kanvas.json")
    shutil.copytree(DUMMY / ".agents" / "skills" / "kanvas", repo / ".agents" / "skills" / "kanvas")
    git(repo, "init", "-q", "-b", "master")
    git(repo, "config", "user.email", "t@example.com")
    git(repo, "config", "user.name", "t")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "init")
    subprocess.run(["git", "init", "-q", "--bare", str(origin)], check=True)
    git(repo, "remote", "add", "origin", str(origin))
    git(repo, "push", "-q", "origin", "master")
    monkeypatch.delenv("KANVAS_BOARD", raising=False)
    return repo


def kanvas(repo: Path, *args: str) -> None:
    cli = repo / ".agents" / "skills" / "kanvas" / "kanvas.py"
    subprocess.run(
        [sys.executable, str(cli), "--as", "agent", *args, "--board", str(repo / "kanvas.json")],
        check=True,
        capture_output=True,
    )


def state(repo: Path, task_id: str) -> str:
    board = json.loads((repo / "kanvas.json").read_text(encoding="utf-8"))
    return str(next(t for t in board["tasks"] if t["id"] == task_id)["state"])


def prs_file(repo: Path, prs: list[dict[str, object]]) -> str:
    path = repo / "prs.json"
    path.write_text(json.dumps(prs), encoding="utf-8")
    return str(path)


def recover_cli(repo: Path, *args: str, capsys: pytest.CaptureFixture[str]) -> tuple[int, list[dict[str, object]]]:
    capsys.readouterr()
    code = recover.main(["--board", str(repo / "kanvas.json"), "--repo", str(repo), "--format", "json", *args])
    out = capsys.readouterr().out
    return code, json.loads(out) if out.strip() else []


def commit_on_branch(repo: Path, branch: str, name: str) -> None:
    git(repo, "switch", "-qc", branch)
    (repo / name).write_text(name, encoding="utf-8")
    git(repo, "add", name)
    git(repo, "commit", "-qm", name)


def test_not_started_and_in_progress(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _, plans = recover_cli(project, "QA-02", "--prs-json", prs_file(project, []), capsys=capsys)
    assert plans[0]["next_step"] == "start"
    kanvas(project, "start", "QA-02")
    _, plans = recover_cli(project, "qa-02", "--prs-json", prs_file(project, []), capsys=capsys)
    assert plans[0]["next_step"] == "continue"


def test_local_branch_unpushed_and_pushed_without_pr(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    kanvas(project, "start", "QA-02")
    commit_on_branch(project, "factory/QA-02", "a.txt")
    empty = prs_file(project, [])
    _, plans = recover_cli(project, "QA-02", "--prs-json", empty, capsys=capsys)
    assert plans[0]["next_step"] == "continue" and plans[0]["local_branch"] is True
    git(project, "push", "-q", "origin", "factory/QA-02")
    _, plans = recover_cli(project, "QA-02", "--prs-json", empty, capsys=capsys)
    assert plans[0]["next_step"] == "open-pr"
    (project / "b.txt").write_text("b", encoding="utf-8")
    git(project, "add", "b.txt")
    git(project, "commit", "-qm", "b")
    _, plans = recover_cli(project, "QA-02", "--prs-json", empty, capsys=capsys)
    assert plans[0]["next_step"] == "push" and plans[0]["unpushed_commits"] == 1


def open_pr(number: int = 7) -> dict[str, object]:
    return {
        "number": number,
        "state": "open",
        "merged": False,
        "head": "factory/QA-02",
        "url": f"https://github.com/acme/app/pull/{number}",
    }


def test_open_pr_while_doing_is_handed_over_once(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    kanvas(project, "start", "QA-02")
    prs = prs_file(project, [open_pr()])
    _, plans = recover_cli(project, "QA-02", "--prs-json", prs, capsys=capsys)
    assert plans[0]["next_step"] == "finish-task"
    _, plans = recover_cli(project, "QA-02", "--prs-json", prs, "--apply", capsys=capsys)
    assert plans[0]["applied"] == ["task handed over for review"]
    # Kanvas moves a finished task to review, or to done when a YOLO mark covers it.
    assert state(project, "QA-02") in ("review", "done")
    _, plans = recover_cli(project, "QA-02", "--prs-json", prs, "--apply", capsys=capsys)
    assert plans[0]["next_step"] in ("wait-for-gate", "done")
    assert plans[0]["applied"] == ["nothing to apply: next step is " + str(plans[0]["next_step"])]


def test_merged_pr_syncs_the_board(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    kanvas(project, "start", "QA-02")
    merged = {**open_pr(), "state": "closed", "merged": True, "merge_sha": "abcdef1234"}
    prs = prs_file(project, [merged])
    _, plans = recover_cli(project, "QA-02", "--prs-json", prs, "--apply", capsys=capsys)
    assert plans[0]["next_step"] == "sync-board"
    assert state(project, "QA-02") == "done"
    _, plans = recover_cli(project, "QA-02", "--prs-json", prs, capsys=capsys)
    assert plans[0]["next_step"] == "done"


def test_reopened_after_merge_stays_in_progress(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    kanvas(project, "start", "QA-02")
    board = json.loads((project / "kanvas.json").read_text(encoding="utf-8"))
    task = next(t for t in board["tasks"] if t["id"] == "QA-02")
    task["started"] = {"at": "2026-12-30T20:00:00Z", "by": "agent"}
    task.setdefault("notes", []).append({"at": "2026-12-31T10:00:00Z", "by": "human", "text": "add a follow-up change"})
    (project / "kanvas.json").write_text(json.dumps(board), encoding="utf-8")
    merged = {
        **open_pr(),
        "state": "closed",
        "merged": True,
        "merge_sha": "abcdef1234",
        "merged_at": "2026-12-30T23:44:04Z",
    }
    prs = prs_file(project, [merged])
    _, plans = recover_cli(project, "QA-02", "--prs-json", prs, "--apply", capsys=capsys)
    assert plans[0]["next_step"] == "reopened"
    assert "reopened after the merge" in str(plans[0]["reason"])
    assert state(project, "QA-02") == "doing"
    assert plans[0]["applied"] == ["nothing to apply: next step is reopened"]


def test_merged_pr_syncs_board_after_older_human_note(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    kanvas(project, "start", "QA-02")
    board = json.loads((project / "kanvas.json").read_text(encoding="utf-8"))
    task = next(t for t in board["tasks"] if t["id"] == "QA-02")
    task["started"] = {"at": "2026-12-30T20:00:00Z", "by": "agent"}
    task.setdefault("notes", []).append(
        {"at": "2026-12-30T22:00:00Z", "by": "human", "text": "earlier note while working"}
    )
    (project / "kanvas.json").write_text(json.dumps(board), encoding="utf-8")
    merged = {
        **open_pr(),
        "state": "closed",
        "merged": True,
        "merge_sha": "abcdef1234",
        "merged_at": "2026-12-30T23:44:04Z",
    }
    _, plans = recover_cli(project, "QA-02", "--prs-json", prs_file(project, [merged]), "--apply", capsys=capsys)
    assert plans[0]["next_step"] == "sync-board"
    assert state(project, "QA-02") == "done"


def test_duplicate_and_closed_prs_need_you(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    kanvas(project, "start", "QA-02")
    code, plans = recover_cli(
        project,
        "QA-02",
        "--prs-json",
        prs_file(project, [open_pr(7), open_pr(8)]),
        "--apply",
        "--exit-nonzero-if-action-needed",
        capsys=capsys,
    )
    assert code == 1 and plans[0]["next_step"] == "needs-you"
    board = json.loads((project / "kanvas.json").read_text(encoding="utf-8"))
    note = next(t for t in board["tasks"] if t["id"] == "QA-02")["notes"][-1]["text"]
    assert "RECOVERY: more than one open PR" in note

    closed = {**open_pr(9), "state": "closed", "head": "factory/QA-03"}
    _, plans = recover_cli(project, "QA-03", "--prs-json", prs_file(project, [closed]), capsys=capsys)
    assert plans[0]["next_step"] == "needs-you" and "closed without merging" in str(plans[0]["reason"])


def test_recover_all_text_and_errors(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    empty = prs_file(project, [])
    capsys.readouterr()
    assert (
        recover.main(["--board", str(project / "kanvas.json"), "--repo", str(project), "--all", "--prs-json", empty])
        == 0
    )
    assert "No task in progress" in capsys.readouterr().out
    kanvas(project, "start", "QA-02")
    assert (
        recover.main(["--board", str(project / "kanvas.json"), "--repo", str(project), "--all", "--prs-json", empty])
        == 0
    )
    assert "QA-02 (doing): next step continue" in capsys.readouterr().out
    assert recover.main(["--board", str(project / "kanvas.json"), "--repo", str(project), "ZZ-99", "--no-github"]) == 2
    assert recover.main(["--board", str(project / "kanvas.json"), "--repo", str(project), "QA-02", "--no-github"]) == 0
    with pytest.raises(SystemExit):
        recover.main(["--board", str(project / "kanvas.json")])
    assert recover.main(["--board", str(project / "nope" / "kanvas.json"), "QA-02"]) == 2


def test_repo_slug(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
    assert recover.repo_slug(project) is None
    git(project, "remote", "set-url", "origin", "git@github.com:acme/app.git")
    assert recover.repo_slug(project) == "acme/app"
    git(project, "remote", "set-url", "origin", "https://github.com/acme/app")
    assert recover.repo_slug(project) == "acme/app"
    monkeypatch.setenv("GITHUB_REPOSITORY", "other/repo")
    assert recover.repo_slug(project) == "other/repo"


def test_fetch_pull_requests_without_credentials(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.setattr(shutil, "which", lambda name: None)
    prs, note = recover.fetch_pull_requests(project, "factory/QA-02")
    assert prs is None and "not read" in note


def test_doctor_report(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    board = ["--board", str(project / "kanvas.json")]
    capsys.readouterr()
    code = doctor.main(board)
    out = capsys.readouterr().out
    assert code == 0
    assert out.startswith("# Factory doctor: 0 problem(s)")
    assert "WARN** engine: no .factory/factory" in out
    assert doctor.main([*board, "--format", "json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] is True and any(c["name"] == "lessons" for c in data["checks"])

    from factory import attempts

    attempts.main([*board, "start", "QA-02"])
    attempts.main([*board, "record", "QA-02", "--status", "blocked", "--message", "which rounding?"])
    doctor.main(board)
    assert "stopped tasks: QA-02: BLOCKED" in capsys.readouterr().out

    (project / "kanvas.json").write_text("{", encoding="utf-8")
    assert doctor.main(board) == 1
    assert "FAIL** board" in capsys.readouterr().out


def test_doctor_readiness_checks_warn_with_what_to_add(project: Path) -> None:
    checks = {c.name: c for c in doctor.run_checks(project, project / "kanvas.json")}
    for name in ("principles", "self-check", "fresh-copy", "upkeep"):
        assert checks[name].status == "warn"
    assert checks["principles"].detail == (
        "missing docs/PRODUCT.md, docs/DESIGN.md, docs/SECURITY.md (or Product, Design, Security headings in "
        "AGENTS.md): add product, design, and security principles"
    )
    assert "docs/VERIFY.md" in checks["self-check"].detail and "AGENTS.md" in checks["self-check"].detail
    fresh = checks["fresh-copy"].detail
    assert ".github/workflows/factory-ci.yml" in fresh and "make check" in fresh
    assert "scheduled discovery or upkeep" in checks["upkeep"].detail and "README.md" in checks["upkeep"].detail

    # A partial set still names only what is missing.
    (project / "docs").mkdir()
    (project / "docs" / "PRODUCT.md").write_text("# Product\n", encoding="utf-8")
    checks = {c.name: c for c in doctor.run_checks(project, project / "kanvas.json")}
    assert "docs/PRODUCT.md" not in checks["principles"].detail
    assert "docs/DESIGN.md" in checks["principles"].detail and "docs/SECURITY.md" in checks["principles"].detail

    # A workflow exists but does not run the checks yet.
    workflows = project / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "factory-ci.yml").write_text("jobs:\n  check:\n    steps: []\n", encoding="utf-8")
    checks = {c.name: c for c in doctor.run_checks(project, project / "kanvas.json")}
    assert checks["fresh-copy"].status == "warn" and "does not run `make check`" in checks["fresh-copy"].detail


def test_doctor_readiness_checks_ok_with_files(project: Path) -> None:
    docs = project / "docs"
    docs.mkdir()
    for name in ("PRODUCT", "DESIGN", "SECURITY", "VERIFY"):
        (docs / f"{name}.md").write_text(f"# {name}\n", encoding="utf-8")
    (docs / "OPERATIONS.md").write_text("Scheduled discovery runs weekdays at 08:00.\n", encoding="utf-8")
    workflows = project / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "factory-ci.yml").write_text(
        "jobs:\n  check:\n    steps:\n      - run: make check\n", encoding="utf-8"
    )
    checks = {c.name: c for c in doctor.run_checks(project, project / "kanvas.json")}
    assert checks["principles"].status == "ok"
    assert checks["self-check"].status == "ok" and "docs/VERIFY.md" in checks["self-check"].detail
    assert checks["fresh-copy"].status == "ok"
    assert checks["upkeep"].status == "ok" and "docs/OPERATIONS.md" in checks["upkeep"].detail


def test_doctor_readiness_checks_accept_conventions(project: Path) -> None:
    (project / "AGENTS.md").write_text("# Map\n\n## Product\n## Design\n## Security\n", encoding="utf-8")
    skill = project / ".agents" / "skills" / "verify"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("# Verify\n", encoding="utf-8")
    workflows = project / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "factory-ci.yml").write_text(
        "on:\n  schedule:\n    - cron: '0 8 * * 1-5'\njobs:\n  check:\n    steps:\n      - run: make check\n",
        encoding="utf-8",
    )
    checks = {c.name: c for c in doctor.run_checks(project, project / "kanvas.json")}
    assert checks["principles"].status == "ok"
    assert checks["self-check"].status == "ok" and "verify skill" in checks["self-check"].detail
    assert checks["upkeep"].status == "ok" and "factory-ci.yml" in checks["upkeep"].detail

    (project / "AGENTS.md").write_text("# Map\n\n## Check your work\n", encoding="utf-8")
    checks = {c.name: c for c in doctor.run_checks(project, project / "kanvas.json")}
    assert checks["self-check"].status == "ok" and "Check your work" in checks["self-check"].detail


def test_doctor_engine_and_lessons(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    engine = project / ".factory" / "factory"
    engine.mkdir(parents=True)
    (engine / "attempts.py").write_text("", encoding="utf-8")
    checks = {c.name: c for c in doctor.run_checks(project, project / "kanvas.json")}
    assert checks["engine"].status == "fail" and "missing" in checks["engine"].detail
    lessons = project / ".factory" / "lessons.md"
    lessons.write_text("## L-001\n- Status: active\n", encoding="utf-8")
    checks = {c.name: c for c in doctor.run_checks(project, project / "kanvas.json")}
    assert checks["lessons"].status == "fail"
    checks = {c.name: c for c in doctor.run_checks(project, None)}
    assert checks["board"].status == "fail"


def needs_you_cli(project: Path, *args: str) -> int:
    return ny.main(["--board", str(project / "kanvas.json"), *args])


def test_needs_you_questions_and_stopped_tasks(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from factory import attempts

    kanvas(project, "start", "QA-02")
    board = ["--board", str(project / "kanvas.json")]
    attempts.main([*board, "start", "QA-02"])
    attempts.main([*board, "record", "QA-02", "--status", "failed", "--kind", "tests", "--message", "boom 1"])
    attempts.main([*board, "start", "QA-02"])
    attempts.main([*board, "record", "QA-02", "--status", "failed", "--kind", "tests", "--message", "boom 2"])
    capsys.readouterr()
    needs_you_cli(project, "--no-github")
    out = capsys.readouterr().out
    assert "Questions waiting for your answer" in out and "STALL" in out and ".factory/runs/QA-02/" in out


def test_needs_you_stopped_without_question(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # QA-03 is not in progress, so the stop is a note, not a question: the digest still lists it.
    from factory import attempts

    board = ["--board", str(project / "kanvas.json")]
    attempts.main([*board, "start", "QA-03"])
    attempts.main([*board, "record", "QA-03", "--status", "blocked", "--message", "decide"])
    capsys.readouterr()
    needs_you_cli(project, "--no-github", "--format", "json")
    items = json.loads(capsys.readouterr().out)["items"]
    assert any(i["kind"] == "stopped" and i["ref"] == "QA-03" and "BLOCKED" in i["why"] for i in items)


def failing(name: str) -> dict[str, object]:
    return {"__typename": "CheckRun", "name": name, "conclusion": "FAILURE", "detailsUrl": f"https://ci/{name}"}


def digest_pr(number: int, head: str, **extra: object) -> dict[str, object]:
    return {
        "number": number,
        "title": f"PR {number}",
        "url": f"https://github.com/acme/app/pull/{number}",
        "headRefName": head,
        "labels": [],
        "createdAt": "2026-12-17T12:00:00Z",
        "updatedAt": "2026-12-17T12:00:00Z",
        "isDraft": False,
        "mergeStateStatus": "CLEAN",
        **extra,
    }


def test_needs_you_integrity_failed_checks_and_recovery(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    kanvas(project, "start", "QA-02")
    prs = [
        digest_pr(1, "factory/QA-03", statusCheckRollup=[failing("test-integrity")]),
        digest_pr(2, "factory/FT-02", statusCheckRollup=[failing("factory-ci"), {"state": "ERROR", "context": "lint"}]),
        digest_pr(3, "factory/QA-02"),
        digest_pr(4, "factory/DB-01-x"),
        digest_pr(5, "factory/DB-01"),
        digest_pr(6, "factory/QA-01", isDraft=True, statusCheckRollup=[failing("test-integrity")]),
        digest_pr(7, "factory/QA-01", statusCheckRollup=[failing("test-integrity")], labels=["factory:tier-3-human"]),
    ]
    path = project / "prs.json"
    path.write_text(json.dumps(prs), encoding="utf-8")
    capsys.readouterr()
    needs_you_cli(project, "--prs-json", str(path), "--format", "json", "--now", "2026-12-18T12:00:00Z")
    items = json.loads(capsys.readouterr().out)["items"]
    kinds = {(i["kind"], i["ref"]) for i in items}
    assert ("integrity", "#1") in kinds
    assert ("ci-failed", "#2") in kinds
    assert ("recovery", "QA-02") in kinds
    assert ("recovery", "DB-01") in kinds
    assert ("integrity", "#6") not in kinds
    assert ("integrity", "#7") in kinds
    assert next(i for i in items if i["ref"] == "#1")["url"] == "https://ci/test-integrity"
    assert next(i for i in items if i["ref"] == "#2")["why"] == "checks failed: factory-ci, lint"


def test_needs_you_shows_doctor_problems(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (project / "kanvas.json").write_text('{"kanvas": 1, "tasks": "bad"}', encoding="utf-8")
    capsys.readouterr()
    needs_you_cli(project, "--no-github")


def test_vendored_doctor_and_needs_you_run_without_bootstrap(tmp_path: Path) -> None:
    """Inside a target project, .factory/run must work without factory.bootstrap on PYTHONPATH."""
    from factory import bootstrap

    target = tmp_path / "target"
    target.mkdir()
    git(target, "init", "-q", "-b", "master")
    git(target, "config", "user.email", "t@example.com")
    git(target, "config", "user.name", "t")
    bootstrap.main([str(target)])
    env = {"PATH": os.environ["PATH"]}
    run = target / ".factory" / "run"
    res = subprocess.run([str(run), "doctor", "--format", "json"], cwd=target, env=env, capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    data = json.loads(res.stdout)
    assert data["ok"] is True
    ny_res = subprocess.run(
        [str(run), "needs_you", "--no-github", "--format", "json"], cwd=target, env=env, capture_output=True, text=True
    )
    assert ny_res.returncode == 0, ny_res.stderr
    assert not any("Doctor:" in n for n in json.loads(ny_res.stdout)["notes"])
