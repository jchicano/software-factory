"""The task loop: attempts, stalls, budgets, evidence, and posting stops on the board."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from support import DUMMY

from factory import attempts
from factory import loop_common as lc

T0 = "2026-12-18T10:00:00Z"


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A git project with the pilot board and its Kanvas CLI."""
    shutil.copy(DUMMY / "kanvas.json", tmp_path / "kanvas.json")
    shutil.copytree(DUMMY / ".agents" / "skills" / "kanvas", tmp_path / ".agents" / "skills" / "kanvas")
    for args in (
        ["init", "-q", "-b", "master"],
        ["config", "user.email", "t@example.com"],
        ["config", "user.name", "t"],
    ):
        subprocess.run(["git", *args], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-qm", "init"], cwd=tmp_path, check=True)
    monkeypatch.delenv("KANVAS_BOARD", raising=False)
    return tmp_path


def cli(project: Path, *args: str, capsys: pytest.CaptureFixture[str]) -> tuple[int, dict[str, object]]:
    capsys.readouterr()
    code = attempts.main(["--board", str(project / "kanvas.json"), "--format", "json", *args])
    out = capsys.readouterr()
    return code, json.loads(out.out) if out.out.strip() else {"stderr": out.err}


def task(project: Path, task_id: str) -> dict[str, object]:
    board = json.loads((project / "kanvas.json").read_text(encoding="utf-8"))
    found: dict[str, object] = next(t for t in board["tasks"] if t["id"] == task_id)
    return found


def start_task(project: Path, task_id: str = "QA-02") -> None:
    kanvas = project / ".agents" / "skills" / "kanvas" / "kanvas.py"
    subprocess.run(
        [sys.executable, str(kanvas), "--as", "agent", "start", task_id, "--board", str(project / "kanvas.json")],
        check=True,
        capture_output=True,
    )


def attempt(
    project: Path, capsys: pytest.CaptureFixture[str], status: str, message: str, at: str, **kw: str
) -> tuple[int, dict[str, object]]:
    code, _ = cli(project, "start", "QA-02", "--now", at, capsys=capsys)
    assert code == 0
    extra = [x for k, v in kw.items() for x in (f"--{k}", v)]
    return cli(project, "record", "QA-02", "--status", status, "--message", message, "--now", at, *extra, capsys=capsys)


def test_signature_ignores_numbers_addresses_and_case() -> None:
    a = attempts.signature("tests", "test_total failed at line 12 in 0x7F3a")
    b = attempts.signature("tests", "TEST_TOTAL   failed at line 15 in 0x0011\nsecond line")
    assert a == b
    assert a != attempts.signature("lint", "test_total failed at line 12")
    assert attempts.signature("tests", "") == "tests|"


def test_failed_attempt_continues_and_leaves_evidence(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, result = attempt(project, capsys, "failed", "test_total fails", T0, kind="tests")
    assert code == 0 and result["decision"] == "continue"
    folder = project / str(result["evidence"])
    run_json = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    assert run_json["status"] == "failed" and run_json["decision"] == "continue"
    assert "QA-02 attempt 1: failed" in (folder / "SUMMARY.md").read_text(encoding="utf-8")
    code, result = cli(project, "start", "QA-02", capsys=capsys)
    assert result["previous_failure"] == "test_total fails"


def test_same_failure_twice_is_a_stall_posted_on_the_board(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    start_task(project)
    attempt(project, capsys, "failed", "test_total failed at line 12", T0, kind="tests")
    code, result = attempt(
        project, capsys, "failed", "test_total failed at line 15", "2026-12-18T10:05:00Z", kind="tests"
    )
    assert code == attempts.EXIT_STOPPED and result["decision"] == "stall"
    assert "Evidence: .factory/runs/QA-02/" in str(result["reason"])
    notes = task(project, "QA-02")["notes"]
    assert isinstance(notes, list)
    assert str(notes[-1]["text"]).startswith("Question: STALL")
    # A stopped task does not start again until it is reset.
    code, result = cli(project, "start", "QA-02", capsys=capsys)
    assert code == attempts.EXIT_STOPPED and result["decision"] == "stall"
    code, result = cli(project, "check", "QA-02", capsys=capsys)
    assert code == attempts.EXIT_STOPPED
    code, result = cli(project, "reset", "QA-02", capsys=capsys)
    assert code == 0 and result["removed"] is True


def test_different_failures_do_not_stall(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    attempt(project, capsys, "failed", "test_total fails", T0, kind="tests")
    code, result = attempt(project, capsys, "failed", "ruff found E501", "2026-12-18T10:05:00Z", kind="lint")
    assert code == 0 and result["decision"] == "continue"


def test_attempts_budget(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for message in ["a fails", "b fails"]:
        cli(project, "start", "QA-02", "--max-attempts", "2", capsys=capsys)
        code, result = cli(project, "record", "QA-02", "--status", "failed", "--message", message, capsys=capsys)
    assert code == attempts.EXIT_STOPPED and result["decision"] == "attempts"


def test_time_budget_is_checked_between_attempts(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cli(project, "start", "QA-02", "--budget-minutes", "10", "--now", T0, capsys=capsys)
    code, _ = cli(
        project,
        "record",
        "QA-02",
        "--status",
        "failed",
        "--message",
        "x",
        "--now",
        "2026-12-18T10:30:00Z",
        capsys=capsys,
    )
    assert code == attempts.EXIT_STOPPED
    record = json.loads((project / ".factory/state/attempts/QA-02.json").read_text(encoding="utf-8"))
    assert record["stopped"]["decision"] == "budget"


def test_check_stops_when_the_running_attempt_uses_the_budget(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cli(project, "start", "QA-02", "--budget-minutes", "10", "--now", T0, capsys=capsys)
    code, result = cli(project, "check", "QA-02", "--now", "2026-12-18T10:05:00Z", capsys=capsys)
    assert code == 0 and result["decision"] == "continue"
    code, result = cli(project, "check", "QA-02", "--now", "2026-12-18T10:20:00Z", capsys=capsys)
    assert code == attempts.EXIT_STOPPED and result["decision"] == "budget"


def test_check_without_attempts(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, result = cli(project, "check", "QA-02", capsys=capsys)
    assert code == 0 and result["reason"] == "no attempt recorded yet"


def test_crashed_session_resumes_the_same_attempt(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cli(project, "start", "QA-02", "--now", T0, capsys=capsys)
    code, result = cli(project, "start", "QA-02", "--now", "2026-12-18T11:00:00Z", capsys=capsys)
    assert code == 0 and result["decision"] == "resume" and result["attempt"] == 1


def test_blocked_stops_and_passed_clears(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, result = attempt(project, capsys, "blocked", "need a decision about rounding", T0)
    assert code == attempts.EXIT_STOPPED and str(result["reason"]).startswith("BLOCKED")
    cli(project, "reset", "QA-02", capsys=capsys)
    log = project / "out.txt"
    log.write_text("all good\n", encoding="utf-8")
    cli(project, "start", "QA-02", capsys=capsys)
    code, result = cli(project, "record", "QA-02", "--status", "passed", "--log", str(log), capsys=capsys)
    assert code == 0 and result["decision"] == "passed"
    assert (project / str(result["evidence"]) / "output.log").read_text(encoding="utf-8") == "all good\n"


def test_status_and_text_output(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _, result = cli(project, "status", "QA-02", capsys=capsys)
    assert result["decision"] == "not started"
    attempt(project, capsys, "failed", "x", T0)
    capsys.readouterr()
    assert attempts.main(["--board", str(project / "kanvas.json"), "status", "qa-02"]) == 0
    out = capsys.readouterr().out
    assert "#1 failed" in out


def test_usage_errors(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli(project, "start", "not a task", capsys=capsys)[0] == 2
    assert cli(project, "record", "QA-02", "--status", "failed", capsys=capsys)[0] == 2
    cli(project, "start", "QA-02", capsys=capsys)
    assert cli(project, "record", "QA-02", "--status", "failed", capsys=capsys)[0] == 0
    assert cli(project, "record", "QA-02", "--status", "failed", capsys=capsys)[0] == 2
    cli(project, "start", "QA-03", capsys=capsys)
    assert cli(project, "record", "QA-03", "--status", "failed", "--log", "missing.txt", capsys=capsys)[0] == 2
    assert cli(project, "start", "QA-03", "--budget-minutes", "-1", capsys=capsys)[0] == 2
    with pytest.raises(SystemExit):
        attempts.main(["--board", str(project / "kanvas.json"), "status", "QA-02", "--now", "yesterday"])


def test_surface_without_board_or_task(project: Path) -> None:
    assert "no Kanvas board" in lc.surface(None, "QA-02", "x")
    assert "not on the board" in lc.surface(project / "kanvas.json", "ZZ-99", "x")
    # Not in progress: the reason becomes a note instead of a question.
    assert lc.surface(project / "kanvas.json", "QA-03", "hello") == "note added to QA-03"
    notes = task(project, "QA-03")["notes"]
    assert isinstance(notes, list) and notes[-1]["text"] == "Needs you: hello"


def test_loop_common_helpers(tmp_path: Path) -> None:
    assert lc.parse_iso("2026-12-18T10:00:00") is not None
    assert lc.parse_iso("nope") is None and lc.parse_iso(None) is None
    assert lc.iso(lc.utc_now()).endswith("Z")
    assert lc.read_json(tmp_path / "missing.json") is None
    (tmp_path / "bad.json").write_text("{", encoding="utf-8")
    with pytest.raises(lc.LoopError):
        lc.read_json(tmp_path / "bad.json")
    (tmp_path / "list.json").write_text("[]", encoding="utf-8")
    with pytest.raises(lc.LoopError):
        lc.read_json(tmp_path / "list.json")
    assert lc.git(tmp_path, "rev-parse", "HEAD") is None
    assert lc.project_root(None) == Path.cwd().resolve()
