"""Human corrections become checks; the second correction stops the task for a replan."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from support import DUMMY, write_json

from factory import attempts, lessons
from factory import feedback as fb
from factory.loop_common import utc_now


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    shutil.copy(DUMMY / "kanvas.json", tmp_path / "kanvas.json")
    shutil.copytree(DUMMY / ".agents" / "skills" / "kanvas", tmp_path / ".agents" / "skills" / "kanvas")
    git(tmp_path, "init", "-q", "-b", "master")
    git(tmp_path, "config", "user.email", "t@example.com")
    git(tmp_path, "config", "user.name", "t")
    monkeypatch.delenv("KANVAS_BOARD", raising=False)
    return tmp_path


def board_file(project: Path) -> Path:
    return project / "kanvas.json"


def kanvas(project: Path, *args: str, by: str = "human") -> None:
    cli = project / ".agents" / "skills" / "kanvas" / "kanvas.py"
    subprocess.run(
        [sys.executable, str(cli), "--as", by, *args, "--board", str(board_file(project))],
        check=True,
        capture_output=True,
    )


def edit_board(project: Path, task_id: str, **fields: Any) -> None:
    board = json.loads(board_file(project).read_text(encoding="utf-8"))
    for task in board["tasks"]:
        if task["id"] == task_id:
            task.update(fields)
    board_file(project).write_text(json.dumps(board, indent=2), encoding="utf-8")


def record_of(project: Path, task: str = "QA-02") -> dict[str, Any]:
    data: dict[str, Any] = json.loads(
        (project / ".factory/state/attempts" / f"{task}.json").read_text(encoding="utf-8")
    )
    return data


def cli(project: Path, *args: str, capsys: pytest.CaptureFixture[str]) -> tuple[int, dict[str, Any]]:
    capsys.readouterr()
    code = attempts.main(["--board", str(board_file(project)), "--format", "json", *args])
    out = capsys.readouterr()
    return code, json.loads(out.out) if out.out.strip() else {"stderr": out.err}


def review(project: Path, task: str = "QA-02") -> None:
    edit_board(project, task, state="review")


def test_first_correction_requires_a_check_when_the_attempt_passes(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _ = cli(project, "start", "QA-02", capsys=capsys)
    assert code == 0
    assert cli(project, "record", "QA-02", "--status", "passed", capsys=capsys)[0] == 0

    review(project)
    kanvas(project, "note", "QA-02", "Keep money in integer cents")
    code, started = cli(project, "start", "QA-02", capsys=capsys)
    assert code == 0 and started["needs_check"] is True
    data = record_of(project)
    assert data["corrections"][0]["kind"] == "review-note"
    assert data["correction_pending"]["notes"] == ["Keep money in integer cents"]

    code, failure = cli(project, "record", "QA-02", "--status", "passed", capsys=capsys)
    assert code == 2 and "correct skill" in str(failure["stderr"]) and "--check" in str(failure["stderr"])
    assert record_of(project)["attempts"][-1]["status"] == "running"

    code, passed = cli(
        project,
        "record",
        "QA-02",
        "--status",
        "passed",
        "--check",
        "tests/test_money.py fails without the fix",
        capsys=capsys,
    )
    assert code == 0 and passed["decision"] == "passed"
    data = record_of(project)
    assert data["correction_pending"] is None
    run_json = json.loads((project / str(passed["evidence"]) / "run.json").read_text(encoding="utf-8"))
    assert run_json["check"] == "tests/test_money.py fails without the fix"
    summary = (project / str(passed["evidence"]) / "SUMMARY.md").read_text(encoding="utf-8")
    assert "tests/test_money.py fails without the fix" in summary
    kanvas(project, "note", "QA-02", "Added the cents regression test", by="opencode")
    assert fb.actionable(project, board_file(project))["resume"] == []


def test_second_correction_stops_for_replan_and_a_human_reply_unlocks(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cli(project, "start", "QA-02", capsys=capsys)
    cli(project, "record", "QA-02", "--status", "passed", capsys=capsys)

    review(project)
    kanvas(project, "note", "QA-02", "Use cents")
    cli(project, "start", "QA-02", capsys=capsys)
    cli(project, "record", "QA-02", "--status", "passed", "--check", "check one", capsys=capsys)

    kanvas(project, "note", "QA-02", "Round half up")
    code, result = cli(project, "start", "QA-02", capsys=capsys)
    assert code == attempts.EXIT_STOPPED and result["decision"] == "replan"
    data = record_of(project)
    assert data["stopped"]["decision"] == "replan"
    assert len(data["attempts"]) == 2  # no blind third attempt started
    assert len(data["corrections"]) == 2
    notes = json.loads(board_file(project).read_text(encoding="utf-8"))["tasks"]
    qa02 = next(t for t in notes if t["id"] == "QA-02")
    stop_note = qa02["notes"][-1]["text"]
    assert stop_note.startswith("Needs you: REWORK:")
    for option in ("correct skill", "split", "approach", "abandon", "attempts replan QA-02"):
        assert option in stop_note
    # A task stopped for replan is not offered back to the agent until the human decides.
    assert fb.actionable(project, board_file(project))["resume"] == []
    assert ny_stopped(project) == ["QA-02"]

    # The human's replan decision is a new reply: it unlocks with a fresh correction window.
    kanvas(project, "note", "QA-02", "Rewrite the contract and split the rounding work")
    assert [t["id"] for t in fb.actionable(project, board_file(project))["resume"]] == ["QA-02"]
    code, started = cli(project, "start", "QA-02", capsys=capsys)
    assert code == 0 and started["attempt"] == 3
    data = record_of(project)
    assert data["stopped"] is None
    assert data["replans"][-1]["note"] == "Rewrite the contract and split the rounding work"
    assert data["correction_window_start"] == 2
    assert data["correction_pending"] is None


def ny_stopped(project: Path) -> list[str]:
    from datetime import datetime, timezone

    from factory import needs_you as ny

    digest = ny.build(board_file(project), None, datetime.now(timezone.utc), 3)
    return [item.ref for item in digest.items if item.kind == "stopped"]


def test_replan_command_unlocks_after_a_rework_stop(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cli(project, "start", "QA-02", capsys=capsys)
    cli(project, "record", "QA-02", "--status", "passed", capsys=capsys)
    review(project)
    kanvas(project, "note", "QA-02", "First fix")
    cli(project, "start", "QA-02", capsys=capsys)
    kanvas(project, "note", "QA-02", "Second fix")
    code, result = cli(project, "start", "QA-02", capsys=capsys)
    assert code == attempts.EXIT_STOPPED and result["decision"] == "replan"

    code, replanned = cli(project, "replan", "QA-02", "--note", "split the task", capsys=capsys)
    assert code == 0 and replanned["decision"] == "replanned"
    data = record_of(project)
    assert data["stopped"] is None and data["correction_window_start"] == len(data["corrections"])
    assert data["replans"][-1]["note"] == "split the task"
    assert data["resume_after_replan"] is True
    # The replan unlocks a task already in review even without a new human note.
    resume = {t["id"]: t for t in fb.actionable(project, board_file(project))["resume"]}
    assert "replan decision received" in resume["QA-02"]["reason"]
    code, _ = cli(project, "start", "QA-02", capsys=capsys)
    assert code == 0 and record_of(project)["resume_after_replan"] is False
    # A replan command is only valid for a task stopped with REWORK.
    assert cli(project, "replan", "QA-02", capsys=capsys)[0] == 2
    assert cli(project, "replan", "QA-03", capsys=capsys)[0] == 2


def test_return_from_review_without_a_note_counts_as_a_correction(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cli(project, "start", "QA-02", capsys=capsys)
    cli(project, "record", "QA-02", "--status", "passed", capsys=capsys)

    def returned() -> None:
        edit_board(project, "QA-02", state="todo")
        write_json(project / ".factory/state/watcher.json", {"version": 2, "tasks": {"QA-02": {"returned": True}}})

    returned()
    code, started = cli(project, "start", "QA-02", capsys=capsys)
    assert code == 0 and started["needs_check"] is True
    assert record_of(project)["corrections"][-1]["kind"] == "return"
    cli(project, "record", "QA-02", "--status", "passed", "--check", "regression test", capsys=capsys)

    data = record_of(project)
    data["return_handled"] = False
    write_json(project / ".factory/state/attempts/QA-02.json", data)
    returned()
    code, result = cli(project, "start", "QA-02", capsys=capsys)
    assert code == attempts.EXIT_STOPPED and result["decision"] == "replan"
    task = next(t for t in json.loads(board_file(project).read_text(encoding="utf-8"))["tasks"] if t["id"] == "QA-02")
    assert task["notes"][-1]["text"].startswith("Needs you: REWORK:")
    assert fb.actionable(project, board_file(project))["resume"] == []


def test_return_from_review_is_detected_without_a_watcher_snapshot(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from factory import kanvas_sync

    kanvas(project, "start", "QA-02", "-m", "Plan", by="opencode")
    cli(project, "start", "QA-02", capsys=capsys)
    cli(project, "record", "QA-02", "--status", "passed", capsys=capsys)
    assert kanvas_sync.main(["--board", str(board_file(project)), "finish", "QA-02", "--summary", "ready"]) == 0
    edit_board(project, "QA-02", state="todo")
    event = attempts.human_unblock(project, board_file(project), "QA-02", utc_now())
    assert event is not None and event.get("correction") is True and event["kind"] == "return"
    assert record_of(project)["correction_pending"]["kind"] == "return"


def test_answering_an_agent_question_is_not_a_human_correction(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    kanvas(project, "start", "QA-02", "-m", "Plan", by="opencode")
    cli(project, "start", "QA-02", capsys=capsys)
    cli(project, "record", "QA-02", "--status", "failed", "--message", "budget question", capsys=capsys)
    kanvas(project, "ask", "QA-02", "Which rounding mode should invoices use?", by="opencode")
    kanvas(project, "note", "QA-02", "Round half up")
    code, started = cli(project, "start", "QA-02", capsys=capsys)
    assert code == 0 and "needs_check" not in started
    data = record_of(project)
    assert data["corrections"] == [] and data.get("correction_pending") is None


def test_a_blocked_decision_is_not_counted_as_a_correction(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    kanvas(project, "start", "QA-02", "-m", "Plan", by="opencode")
    cli(project, "start", "QA-02", capsys=capsys)
    code, _ = cli(project, "record", "QA-02", "--status", "blocked", "--message", "which currency?", capsys=capsys)
    assert code == attempts.EXIT_STOPPED
    kanvas(project, "note", "QA-02", "Use EUR")
    code, started = cli(project, "start", "QA-02", capsys=capsys)
    assert code == 0 and "needs_check" not in started
    assert record_of(project)["corrections"] == []


def test_correction_notes_become_lesson_candidates_and_promote(project: Path) -> None:
    # Use the library entry points directly for two tasks with the same correction class.
    for task in ("QA-02", "QA-03"):
        attempts.start(project, board_file(project), task, 90, 4, utc_now())
        edit_board(project, task, state="review")
        kanvas(project, "note", task, "Keep money in integer cents")
        event = attempts.human_unblock(project, board_file(project), task, utc_now())
        assert event is not None and event.get("correction") is True
    _, parsed, problems = lessons.load(project)
    assert not problems and len(parsed) == 1
    assert parsed[0].lesson == "Repeated failure (review): Keep money in integer cents"
    assert len(parsed[0].evidence) == 2


def test_stall_detects_the_same_failure_after_a_different_one(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cli(project, "start", "QA-02", capsys=capsys)
    assert (
        cli(
            project,
            "record",
            "QA-02",
            "--status",
            "failed",
            "--kind",
            "tests",
            "--message",
            "alpha fails",
            capsys=capsys,
        )[0]
        == 0
    )
    cli(project, "start", "QA-02", capsys=capsys)
    assert (
        cli(
            project,
            "record",
            "QA-02",
            "--status",
            "failed",
            "--kind",
            "tests",
            "--message",
            "beta fails",
            capsys=capsys,
        )[0]
        == 0
    )
    cli(project, "start", "QA-02", capsys=capsys)
    code, result = cli(
        project, "record", "QA-02", "--status", "failed", "--kind", "tests", "--message", "alpha fails", capsys=capsys
    )
    assert code == attempts.EXIT_STOPPED and result["decision"] == "stall"
    assert "again in this attempt window" in str(result["reason"])


def test_max_corrections_must_be_positive(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli(project, "start", "QA-02", "--max-corrections", "0", capsys=capsys)[0] == 2
