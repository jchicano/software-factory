"""Reactive panel: the board watcher, human feedback, and unblocking stopped tasks."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from support import DUMMY

from factory import attempts, watcher
from factory import feedback as fb
from factory import needs_you as ny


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
    monkeypatch.delenv("FACTORY_ORCA_AUTOMATION", raising=False)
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


class Trigger:
    def __init__(self, code: int = 0) -> None:
        self.code = code
        self.calls: list[list[str]] = []

    def __call__(self, command: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append(command)
        return subprocess.CompletedProcess(command, self.code, "", "boom" if self.code else "")


def check(project: Path, now: float, trigger: Trigger, **kw: Any) -> tuple[int, dict[str, Any]]:
    options: dict[str, Any] = {
        "trigger": "orca automations run {automation}",
        "automation": "auto-1",
        "dry_run": False,
        "debounce": 0,
        "cooldown": 0,
        "now": now,
        "runner": trigger,
    }
    options.update(kw)
    return watcher.check_once(board_file(project), **options)


def cli_attempts(project: Path, *args: str) -> int:
    return attempts.main(["--board", str(board_file(project)), *args])


def stall(project: Path, task: str = "QA-02") -> None:
    for message in ("boom 1", "boom 2"):
        cli_attempts(project, "start", task)
        assert cli_attempts(project, "record", task, "--status", "failed", "--kind", "tests", "--message", message) in (
            0,
            3,
        )
    assert cli_attempts(project, "start", task) == 3


def record(project: Path, task: str = "QA-02") -> dict[str, Any]:
    data: dict[str, Any] = json.loads(
        (project / ".factory/state/attempts" / f"{task}.json").read_text(encoding="utf-8")
    )
    return data


def actionable(project: Path) -> dict[str, list[dict[str, Any]]]:
    return fb.actionable(project, board_file(project))


# --- feedback ------------------------------------------------------------------


def test_human_notes_are_unread_until_an_agent_answers() -> None:
    task = {
        "notes": [
            {"at": "1", "by": "human", "text": "old"},
            {"at": "2", "by": "opencode", "text": "Question: which?"},
            {"at": "3", "by": "human", "text": "this one"},
            {"at": "4", "by": "Human", "text": "and that"},
        ]
    }
    assert [n["text"] for n in fb.unread_human_notes(task)] == ["this one", "and that"]
    assert fb.unread_human_notes({"notes": "bad"}) == []
    assert fb.notes_of({}) == []


def test_ready_tasks_start_and_human_note_on_todo_resumes(project: Path) -> None:
    result = actionable(project)
    assert "QA-02" in {t["id"] for t in result["start"]}
    kanvas(project, "note", "QA-02", "Mention rounding")
    result = actionable(project)
    resume = {t["id"]: t for t in result["resume"]}
    assert resume["QA-02"]["notes"][0]["text"] == "Mention rounding"
    assert resume["QA-02"]["branch"] == "factory/QA-02"
    assert "QA-02" not in {t["id"] for t in result["start"]}
    text = fb.render(result)
    assert "Ready to resume" in text and "human (" in text
    assert "Ready to start" in fb.render({"start": [{"id": "QA-03", "title": "t"}], "resume": []})
    assert fb.render({"start": [], "resume": []}) == "Nothing to start or resume.\n"


def test_agent_notes_do_not_count_as_feedback(project: Path) -> None:
    kanvas(project, "note", "QA-02", "working on it", by="opencode")
    assert actionable(project)["resume"] == []


def test_proposal_feedback_lists_proposed_tasks_with_unread_notes(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert fb.proposal_feedback(project, board_file(project)) == []
    kanvas(project, "note", "FT-01", "Should coupons be capped per order?")
    items = fb.proposal_feedback(project, board_file(project))
    assert [item["id"] for item in items] == ["FT-01"]
    assert items[0]["has_contract"] is True
    assert items[0]["notes"][0]["text"] == "Should coupons be capped per order?"
    assert "FT-01" not in {t["id"] for t in actionable(project)["start"]}
    board = ["--board", str(board_file(project))]
    capsys.readouterr()
    assert fb.main([*board, "proposal-feedback", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["id"] == "FT-01"
    assert fb.main([*board, "proposal-feedback"]) == 0
    assert "Proposals with unread human comments" in capsys.readouterr().out
    kanvas(project, "note", "FT-01", "Yes, one per order", by="opencode-discover")
    assert fb.proposal_feedback(project, board_file(project)) == []
    assert fb.main([*board, "proposal-feedback"]) == 0
    assert "No proposals with unread human comments." in capsys.readouterr().out


def test_task_without_contract_is_not_actionable(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    edit_board(project, "QA-02", desc="an idea typed in the panel")
    kanvas(project, "note", "QA-02", "what about this?")
    result = actionable(project)
    assert "QA-02" not in {t["id"] for t in result["start"]}
    assert "QA-02" not in {t["id"] for t in result["resume"]}
    assert fb.main(["--board", str(board_file(project)), "actionable"]) == 0
    assert "Waiting for a contract, not actionable: QA-02 (todo)" in capsys.readouterr().out


def test_doing_task_with_passed_attempt_is_resumable(project: Path) -> None:
    kanvas(project, "start", "QA-02", "-m", "Plan", by="opencode")
    assert cli_attempts(project, "start", "QA-02") == 0
    assert cli_attempts(project, "record", "QA-02", "--status", "passed") == 0
    resumed = {t["id"]: t for t in actionable(project)["resume"]}
    assert resumed["QA-02"]["reason"] == "previous attempt passed; delivery unfinished"


def test_doing_task_waiting_for_human_answer_is_not_actionable(project: Path) -> None:
    kanvas(project, "start", "QA-02", "-m", "Plan", by="opencode")
    assert cli_attempts(project, "start", "QA-02") == 0
    assert cli_attempts(project, "record", "QA-02", "--status", "passed") == 0
    kanvas(project, "ask", "QA-02", "which location picker?", by="opencode")
    assert actionable(project)["resume"] == []
    kanvas(project, "note", "QA-02", "use a map")
    assert [t["id"] for t in actionable(project)["resume"]] == ["QA-02"]


def test_runnable_accepts_actionable_or_contractable(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "kanvas.json"
    path.write_text(
        json.dumps({"version": 1, "groups": [], "tasks": [{"id": "QA-01", "title": "x", "state": "done", "deps": []}]}),
        encoding="utf-8",
    )
    args = ["--board", str(path), "runnable"]
    assert fb.main(args) == 1
    assert "Nothing to run" in capsys.readouterr().out
    path.write_text(
        json.dumps({"version": 1, "groups": [], "tasks": [{"id": "QA-01", "title": "x", "state": "todo", "deps": []}]}),
        encoding="utf-8",
    )
    assert fb.main(args) == 0


def test_ack_hides_notes_until_a_newer_one_arrives(project: Path) -> None:
    kanvas(project, "note", "QA-02", "first")
    board = ["--board", str(board_file(project))]
    assert fb.main([*board, "ack", "QA-02"]) == 0
    assert actionable(project)["resume"] == []
    kanvas(project, "note", "QA-02", "second")
    assert [n["text"] for n in actionable(project)["resume"][0]["notes"]] == ["second"]


def test_feedback_cli(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    board = ["--board", str(board_file(project))]
    capsys.readouterr()
    assert fb.main([*board, "feedback", "QA-02"]) == 0
    assert "no unread human notes" in capsys.readouterr().out
    kanvas(project, "note", "QA-02", "use cents")
    assert fb.main([*board, "feedback", "qa-02", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["notes"][0]["text"] == "use cents"
    assert fb.main([*board, "feedback", "QA-02"]) == 0
    assert "human (" in capsys.readouterr().out
    assert fb.main([*board, "feedback", "ZZ-99"]) == 2
    assert fb.main([*board, "ack", "ZZ-99"]) == 2
    with pytest.raises(SystemExit):
        fb.main([*board, "feedback"])
    assert fb.main(["--board", str(project / "missing" / "kanvas.json"), "actionable"]) == 2
    assert fb.main([*board, "actionable", "--json"]) == 0
    assert "start" in json.loads(capsys.readouterr().out)
    assert fb.main([*board, "actionable"]) == 0
    assert "Ready to resume" in capsys.readouterr().out


def test_kanvas_sync_exposes_actionable_feedback_and_ack(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from factory import kanvas_sync

    board = ["--board", str(board_file(project))]
    kanvas(project, "note", "QA-02", "hello")
    kanvas(project, "note", "FT-01", "which tier?")
    capsys.readouterr()
    assert kanvas_sync.main([*board, "actionable", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["resume"][0]["id"] == "QA-02"
    assert kanvas_sync.main([*board, "feedback", "QA-02"]) == 0
    assert "hello" in capsys.readouterr().out
    assert kanvas_sync.main([*board, "proposal-feedback", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["id"] == "FT-01"
    assert kanvas_sync.main([*board, "ack", "QA-02"]) == 0
    assert kanvas_sync.main([*board, "actionable"]) == 0
    assert "Ready to resume" not in capsys.readouterr().out


# --- unblock -------------------------------------------------------------------


def test_human_reply_unblocks_a_stalled_task_and_keeps_history(project: Path) -> None:
    kanvas(project, "start", "QA-02", "-m", "plan", by="opencode")
    stall(project)
    assert record(project)["stopped"]["decision"] == "stall"
    kanvas(project, "note", "QA-02", "Round half up")
    assert cli_attempts(project, "start", "QA-02") == 0
    data = record(project)
    assert data["stopped"] is None
    assert data["window_start"] == 2 and len(data["attempts"]) == 3
    assert data["unblocks"][0]["was_stopped"] == "stall"
    assert data["unblocks"][0]["notes"] == ["Round half up"]
    assert len(list((project / ".factory/runs/QA-02").iterdir())) == 3


def test_unblock_happens_once_per_reply(project: Path) -> None:
    kanvas(project, "start", "QA-02", "-m", "plan", by="opencode")
    stall(project)
    kanvas(project, "note", "QA-02", "try again")
    assert attempts.apply_human_feedback(project, board_file(project)) == ["QA-02"]
    assert attempts.apply_human_feedback(project, board_file(project)) == []
    assert len(record(project)["unblocks"]) == 1


def test_after_unblock_the_same_failure_does_not_stall_immediately(project: Path) -> None:
    kanvas(project, "start", "QA-02", "-m", "plan", by="opencode")
    stall(project)
    kanvas(project, "note", "QA-02", "look at the fixture")
    assert cli_attempts(project, "start", "QA-02") == 0
    # Same failure as before the reply: it is a first failure of the new window, not a stall.
    assert cli_attempts(project, "record", "QA-02", "--status", "failed", "--kind", "tests", "--message", "boom 3") == 0
    assert cli_attempts(project, "start", "QA-02") == 0
    assert cli_attempts(project, "record", "QA-02", "--status", "failed", "--kind", "tests", "--message", "boom 4") == 3
    assert record(project)["stopped"]["decision"] == "stall"


def test_unblock_gives_a_fresh_attempt_window(project: Path) -> None:
    kanvas(project, "start", "QA-02", "-m", "plan", by="opencode")
    for message in ("a fails", "b fails", "c fails", "d fails"):
        cli_attempts(project, "start", "QA-02")
        cli_attempts(project, "record", "QA-02", "--status", "failed", "--message", message)
    assert record(project)["stopped"]["decision"] == "attempts"
    kanvas(project, "note", "QA-02", "I fixed the environment")
    assert cli_attempts(project, "start", "QA-02") == 0
    assert cli_attempts(project, "record", "QA-02", "--status", "failed", "--message", "e fails") == 0


def test_agent_note_does_not_unblock(project: Path) -> None:
    kanvas(project, "start", "QA-02", "-m", "plan", by="opencode")
    stall(project)
    kanvas(project, "note", "QA-02", "still working", by="opencode")
    assert cli_attempts(project, "start", "QA-02") == 3


def test_unblock_without_record_or_board(project: Path) -> None:
    assert attempts.human_unblock(project, board_file(project), "QA-03") is None
    assert attempts.apply_human_feedback(project, None) == []


# --- needs_you -----------------------------------------------------------------


def test_digest_moves_an_answered_stop_to_resume(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    kanvas(project, "start", "QA-02", "-m", "plan", by="opencode")
    stall(project)
    capsys.readouterr()
    ny.main(["--board", str(board_file(project)), "--no-github"])
    assert "Questions waiting for your answer" in capsys.readouterr().out
    kanvas(project, "note", "QA-02", "Round half up")
    ny.main(["--board", str(board_file(project)), "--no-github"])
    out = capsys.readouterr().out
    assert "Answered by you, waiting for the agent to resume" in out
    assert "Round half up" in out
    assert "Questions waiting for your answer" not in out
    assert "Tasks the loop stopped" not in out
    # Reading the digest does not change the loop state.
    assert record(project)["stopped"]["decision"] == "stall"


# --- watcher -------------------------------------------------------------------


def test_first_run_records_the_board_without_triggering(project: Path) -> None:
    trigger = Trigger()
    _, result = check(project, 100, trigger)
    assert result["decision"] == "initialized" and trigger.calls == []
    _, result = check(project, 101, trigger)
    assert result["decision"] == "idle" and trigger.calls == []


def test_approval_triggers_once(project: Path) -> None:
    trigger = Trigger()
    check(project, 100, trigger)
    edit_board(project, "FT-01", state="todo")
    _, result = check(project, 110, trigger)
    assert result["decision"] == "triggered"
    assert result["events"] == ["FT-01: approved"]
    assert trigger.calls == [["orca", "automations", "run", "auto-1"]]
    _, result = check(project, 120, trigger)
    assert result["decision"] == "idle" and len(trigger.calls) == 1


def test_agent_notes_never_trigger(project: Path) -> None:
    trigger = Trigger()
    check(project, 100, trigger)
    kanvas(project, "start", "QA-02", "-m", "plan", by="opencode")
    kanvas(project, "note", "QA-02", "Question: which rounding?", by="factory")
    kanvas(project, "note", "FT-01", "Question: why coupons?", by="factory-planner")
    for now in (110, 120):
        _, result = check(project, now, trigger)
        assert result["decision"] == "idle"
    assert trigger.calls == []


def test_human_comment_on_proposal_triggers_the_planner_only(project: Path) -> None:
    trigger = Trigger()
    check(project, 100, trigger)
    kanvas(project, "note", "FT-01", "Should this be tier 3?")
    code, result = check(
        project,
        110,
        trigger,
        plan_trigger="orca automations run {automation}",
        plan_automation="plan-1",
    )
    assert code == 0 and result["decision"] == "triggered"
    assert result["events"] == ["FT-01: new human note on proposal"]
    assert result["roles"] == ["plan"]
    assert result["proposals"][0]["id"] == "FT-01"
    assert trigger.calls == [["orca", "automations", "run", "plan-1"]]
    _, result = check(project, 120, trigger, plan_trigger="orca automations run {automation}", plan_automation="plan-1")
    assert result["decision"] == "idle"
    assert len(trigger.calls) == 1


def test_proposal_comment_and_approval_trigger_both_roles(project: Path) -> None:
    trigger = Trigger()
    check(project, 100, trigger)
    kanvas(project, "note", "DB-01", "Why SQLite and not JSON?")
    edit_board(project, "FT-01", state="todo")
    code, result = check(
        project,
        110,
        trigger,
        plan_trigger="orca automations run {automation}",
        plan_automation="plan-1",
    )
    assert code == 0 and result["decision"] == "triggered"
    assert result["roles"] == ["execute", "plan"]
    assert trigger.calls == [
        ["orca", "automations", "run", "auto-1"],
        ["orca", "automations", "run", "plan-1"],
    ]


def test_upgrade_triggers_planner_for_an_existing_proposal_comment(project: Path) -> None:
    trigger = Trigger()
    check(project, 100, trigger)
    kanvas(project, "note", "FT-01", "Left before the watcher knew about proposals")
    state_path = project / ".factory" / "state" / "watcher.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    state.pop("version", None)
    state["pending"] = []
    state["digest"] = watcher.board_digest(board_file(project))
    state["tasks"]["FT-01"]["human_notes"] = 1
    state_path.write_text(json.dumps(state), encoding="utf-8")
    code, result = check(
        project,
        110,
        trigger,
        plan_trigger="orca automations run {automation}",
        plan_automation="plan-1",
    )
    assert code == 0 and result["decision"] == "triggered"
    assert result["events"] == ["FT-01: new human note on proposal"]
    assert trigger.calls == [["orca", "automations", "run", "plan-1"]]
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert state["version"] == watcher.STATE_VERSION


def test_human_note_on_doing_task_triggers_and_unblocks(project: Path) -> None:
    trigger = Trigger()
    kanvas(project, "start", "QA-02", "-m", "plan", by="opencode")
    stall(project)
    check(project, 100, trigger)
    kanvas(project, "note", "QA-02", "Round half up")
    _, result = check(project, 110, trigger)
    assert result["decision"] == "triggered"
    assert "QA-02: new human note" in result["events"]
    assert result["unblocked"] == ["QA-02"]
    assert record(project)["stopped"] is None
    assert result["actionable"]["resume"][0]["notes"][0]["text"] == "Round half up"


def test_returned_from_review_triggers(project: Path) -> None:
    trigger = Trigger()
    edit_board(project, "QA-02", state="review")
    check(project, 100, trigger)
    edit_board(project, "QA-02", state="todo")
    _, result = check(project, 110, trigger)
    assert result["decision"] == "triggered"
    assert result["events"] == ["QA-02: returned from review"]
    resume = {t["id"]: t for t in actionable(project)["resume"]}
    assert resume["QA-02"]["returned"] is True


def test_yolo_turned_on_triggers(project: Path) -> None:
    trigger = Trigger()
    check(project, 100, trigger)
    edit_board(project, "QA-02", yolo=True)
    _, result = check(project, 110, trigger)
    assert "QA-02: YOLO turned on" in result["events"]


def test_debounce_and_cooldown_hold_the_trigger_until_later(project: Path) -> None:
    trigger = Trigger()
    check(project, 100, trigger)
    edit_board(project, "FT-01", state="todo")
    _, result = check(project, 101, trigger, debounce=10)
    assert result["decision"] == "debouncing" and trigger.calls == []
    _, result = check(project, 112, trigger, debounce=10)
    assert result["decision"] == "triggered" and len(trigger.calls) == 1
    kanvas(project, "note", "QA-02", "please check rounding")
    _, result = check(project, 113, trigger, cooldown=60)
    assert result["decision"] == "cooldown"
    _, result = check(project, 130, trigger, cooldown=60)
    assert result["decision"] == "cooldown" and len(trigger.calls) == 1
    _, result = check(project, 200, trigger, cooldown=60)
    assert result["decision"] == "triggered" and len(trigger.calls) == 2


def test_failed_trigger_stays_pending_and_dry_run_changes_nothing(project: Path) -> None:
    trigger = Trigger()
    check(project, 100, trigger)
    edit_board(project, "FT-01", state="todo")
    state_before = (project / ".factory/state/watcher.json").read_text(encoding="utf-8")
    _, result = check(project, 110, trigger, dry_run=True)
    assert result["decision"] == "would-trigger" and trigger.calls == []
    assert (project / ".factory/state/watcher.json").read_text(encoding="utf-8") == state_before
    failing = Trigger(code=1)
    code, result = check(project, 120, failing)
    assert code == 1 and result["decision"] == "trigger-failed"
    _, result = check(project, 130, trigger)
    assert result["decision"] == "triggered" and len(trigger.calls) == 1


def test_missing_trigger_binary_is_a_failure(project: Path) -> None:
    check(project, 100, Trigger())
    edit_board(project, "FT-01", state="todo")
    code, result = watcher.check_once(
        board_file(project),
        trigger="/nonexistent/orca automations run x",
        automation=None,
        dry_run=False,
        debounce=0,
        cooldown=0,
        now=110,
    )
    assert code == 1 and result["decision"] == "trigger-failed"


def test_change_with_nothing_actionable_is_dropped(project: Path) -> None:
    trigger = Trigger()
    check(project, 100, trigger)
    edit_board(project, "QA-01", title="Renamed")
    _, result = check(project, 110, trigger)
    assert result["decision"] == "idle" and trigger.calls == []


def test_trigger_needs_an_automation_id() -> None:
    with pytest.raises(Exception, match="automation id"):
        watcher.trigger_command("orca automations run {automation}", None)
    assert watcher.trigger_command("make notify", None) == ["make", "notify"]


def test_watcher_cli(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    board = ["--board", str(board_file(project))]
    capsys.readouterr()
    assert watcher.main([*board, "--once"]) == 0
    assert "initialized" in capsys.readouterr().out
    edit_board(project, "FT-01", state="todo")
    assert (
        watcher.main([*board, "--once", "--dry-run", "--debounce", "0", "--format", "json", "--trigger", "true"]) == 0
    )
    assert json.loads(capsys.readouterr().out)["decision"] == "would-trigger"
    assert watcher.main([*board, "--once", "--dry-run", "--debounce", "0", "--trigger", "true"]) == 0
    assert "would-trigger" in capsys.readouterr().out
    assert watcher.main([*board, "--once", "--debounce", "0", "--trigger", "true"]) == 0
    assert "triggered" in capsys.readouterr().out
    assert watcher.main([*board, "--once", "--debounce", "0"]) == 0
    assert watcher.main(["--board", str(project / "none" / "kanvas.json")]) == 2
    with pytest.raises(SystemExit):
        watcher.main([*board, "--debounce", "-1"])


def test_t3_trigger_command_and_ade_preset(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    runner = project / "custom-t3-run.sh"
    runner.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    cmd = watcher.trigger_command(
        watcher.ADE_TRIGGERS["t3"],
        None,
        project=project,
        board=board_file(project),
        runner=str(runner),
    )
    assert cmd == ["sh", str(runner), str(project), "execute"]
    plan_cmd = watcher.trigger_command(
        watcher.ADE_PLAN_TRIGGERS["t3"],
        None,
        project=project,
        board=board_file(project),
        runner=str(runner),
    )
    assert plan_cmd == ["sh", str(runner), str(project), "discover"]

    with pytest.raises(Exception, match="runner script"):
        watcher.trigger_command(watcher.ADE_TRIGGERS["t3"], None, project=project)

    board = ["--board", str(board_file(project))]
    assert watcher.main([*board, "--once", "--ade", "t3", "--runner", str(runner)]) == 0
    edit_board(project, "FT-01", state="todo")
    capsys.readouterr()
    assert (
        watcher.main(
            [
                *board,
                "--once",
                "--ade",
                "t3",
                "--runner",
                str(runner),
                "--dry-run",
                "--debounce",
                "0",
                "--format",
                "json",
            ]
        )
        == 0
    )
    out = json.loads(capsys.readouterr().out)
    assert out["decision"] == "would-trigger"
    assert "custom-t3-run.sh" in out["command"] and "execute" in out["command"]


def test_t3_proposal_comment_triggers_discover(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    runner = project / "custom-t3-run.sh"
    runner.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    board = ["--board", str(board_file(project))]
    assert watcher.main([*board, "--once", "--ade", "t3", "--runner", str(runner)]) == 0
    kanvas(project, "note", "FT-01", "What about a fixed discount?")
    capsys.readouterr()
    assert (
        watcher.main(
            [
                *board,
                "--once",
                "--ade",
                "t3",
                "--runner",
                str(runner),
                "--dry-run",
                "--debounce",
                "0",
                "--format",
                "json",
            ]
        )
        == 0
    )
    out = json.loads(capsys.readouterr().out)
    assert out["decision"] == "would-trigger"
    assert out["roles"] == ["plan"]
    assert "custom-t3-run.sh" in out["command"] and "discover" in out["command"]


def test_invalid_factory_ade_exits_2_without_traceback(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("FACTORY_ADE", "bogus")
    board = ["--board", str(board_file(project))]
    assert watcher.main([*board, "--once", "--dry-run"]) == 2
    captured = capsys.readouterr()
    assert "error:" in captured.err
    assert "orca" in captured.err and "t3" in captured.err
    assert "Traceback" not in captured.err


@pytest.mark.parametrize("value", ["", "   "])
def test_empty_factory_ade_falls_back_to_orca(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], value: str
) -> None:
    monkeypatch.setenv("FACTORY_ADE", value)
    board = ["--board", str(board_file(project))]
    assert watcher.main([*board, "--once"]) == 0
    capsys.readouterr()
    edit_board(project, "FT-01", state="todo")
    assert (
        watcher.main([*board, "--once", "--dry-run", "--debounce", "0", "--format", "json", "--automation", "auto-1"])
        == 0
    )
    out = json.loads(capsys.readouterr().out)
    assert out["decision"] == "would-trigger"
    assert "orca automations run auto-1" in out["command"]


def test_invalid_factory_ade_interval_does_not_crash(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("FACTORY_ADE", "bogus")
    board = ["--board", str(board_file(project))]
    assert watcher.main([*board, "--interval", "0.01", "--dry-run"]) == 2
    captured = capsys.readouterr()
    assert "error:" in captured.err
    assert "Traceback" not in captured.err
