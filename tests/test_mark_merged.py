"""mark-merged: a merged factory/<TASK-ID> pull request closes its Kanvas task."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from support import DUMMY, KANVAS_PY, write_json

from factory import kanvas_sync as ks


@pytest.fixture
def board_path(tmp_path: Path) -> Path:
    """Copy of the pilot (board + the project's Kanvas CLI) in a temporary directory."""
    shutil.copy(DUMMY / "kanvas.json", tmp_path / "kanvas.json")
    shutil.copytree(DUMMY / ".agents" / "skills" / "kanvas", tmp_path / ".agents" / "skills" / "kanvas")
    return tmp_path / "kanvas.json"


def task(path: Path, task_id: str) -> dict[str, object]:
    return ks.task_map(ks.load_board(path))[task_id]


def kanvas_check(path: Path) -> subprocess.CompletedProcess[str]:
    """The official Kanvas validator, so the result is a board Kanvas itself accepts."""
    return subprocess.run(
        [sys.executable, str(KANVAS_PY), "check", "--board", str(path)], capture_output=True, text=True, check=False
    )


@pytest.mark.parametrize(
    ("branch", "title", "expected"),
    [
        ("factory/QA-02", "", "QA-02"),
        ("factory/qa-02", "", "QA-02"),
        ("factory/QA-02-business-rules", "", "QA-02"),
        ("factory/QA-02_docs", "", "QA-02"),
        ("factory/QA-02/retry", "", "QA-02"),
        ("factory/QA-02x", "", None),
        ("factory/docs", "QA-03: property tests", "QA-03"),
        ("factory/docs", "[ft-01]: coupons", "FT-01"),
        ("factory/QA-02", "FT-01: other title", "QA-02"),
        ("factory/docs", "no task here", None),
        ("feature/QA-02", "QA-02: docs", None),
        ("QA-02", "", None),
        ("", "", None),
    ],
)
def test_task_id_from_pr(branch: str, title: str, expected: str | None) -> None:
    assert ks.task_id_from_pr(branch, title) == expected


@pytest.mark.parametrize("state", ["todo", "doing", "review", "proposed"])
def test_marks_the_task_done_with_a_note_and_kanvas_accepts_it(board_path: Path, state: str) -> None:
    board = ks.load_board(board_path)
    ks.task_map(board)["QA-02"]["state"] = state
    write_json(board_path, board)

    report = ks.mark_merged(board_path, "factory/QA-02", 7, "3a5d1f38e2437c0ffee")

    assert report == f"marked QA-02 done ({state} -> done) after PR #7 (3a5d1f3)"
    qa02 = task(board_path, "QA-02")
    assert qa02["state"] == "done"
    notes = qa02["notes"]
    assert isinstance(notes, list)
    assert notes[-1]["by"] == "factory"
    assert notes[-1]["text"] == "Merged via PR #7 (3a5d1f3)."
    assert notes[-1]["at"].endswith("Z")
    assert ks.validate_board(ks.load_board(board_path))[0] == []
    assert kanvas_check(board_path).returncode == 0
    # Everything else is untouched.
    assert task(board_path, "QA-03")["state"] == "todo"


def test_is_idempotent_and_writes_nothing_the_second_time(board_path: Path) -> None:
    ks.mark_merged(board_path, "factory/QA-02", 7, "3a5d1f3")
    after_first = board_path.read_bytes()
    assert ks.mark_merged(board_path, "factory/QA-02", 7, "3a5d1f3") == "skip: QA-02 is already done"
    assert board_path.read_bytes() == after_first
    notes = task(board_path, "QA-02")["notes"]
    assert isinstance(notes, list) and len(notes) == 1


@pytest.mark.parametrize(
    ("branch", "title", "report"),
    [
        ("factory/QA-01", "", "skip: QA-01 is already done"),
        ("factory/QA-99", "", "skip: QA-99 is not on the board"),
        ("feature/QA-02", "", "skip: feature/QA-02 does not name a task (expected factory/<TASK-ID>)"),
        ("factory/cleanup", "Tidy up", "skip: factory/cleanup does not name a task (expected factory/<TASK-ID>)"),
    ],
)
def test_nothing_to_do_leaves_the_board_untouched(board_path: Path, branch: str, title: str, report: str) -> None:
    before = board_path.read_bytes()
    assert ks.mark_merged(board_path, branch, 3, "abc", title) == report
    assert board_path.read_bytes() == before


def test_title_names_the_task_when_the_branch_does_not(board_path: Path) -> None:
    assert ks.mark_merged(board_path, "factory/docs", 4, "", "QA-03: property tests").endswith("(unknown)")
    assert task(board_path, "QA-03")["state"] == "done"


def test_without_the_project_kanvas_copy_it_writes_the_same_shape(board_path: Path) -> None:
    shutil.rmtree(board_path.parent / ".agents")
    assert ks.load_project_kanvas(board_path) is None
    assert ks.mark_merged(board_path, "factory/QA-02", 9, "deadbeefcafe").startswith("marked QA-02 done")
    assert not list(board_path.parent.glob("*.tmp"))
    assert task(board_path, "QA-02")["state"] == "done"
    assert kanvas_check(board_path).returncode == 0
    before = board_path.read_bytes()
    assert ks.mark_merged(board_path, "factory/QA-02", 9, "deadbeefcafe") == "skip: QA-02 is already done"
    assert board_path.read_bytes() == before


def test_project_kanvas_that_cannot_be_imported_falls_back(board_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("factory.kanvas_sync.importlib_util.spec_from_file_location", lambda *a, **k: None)
    assert ks.load_project_kanvas(board_path) is None


def run(*args: str) -> int:
    return ks.main(list(args))


def test_cli_marks_and_then_skips(board_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    common = ("--board", str(board_path), "mark-merged", "--branch", "factory/QA-02", "--pr", "1", "--sha", "3a5d1f3")
    assert run(*common) == 0
    assert "marked QA-02 done (todo -> done) after PR #1 (3a5d1f3)" in capsys.readouterr().out
    assert run(*common) == 0
    assert capsys.readouterr().out.strip() == "skip: QA-02 is already done"


def test_cli_without_a_board_is_a_no_op(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("KANVAS_BOARD", raising=False)
    monkeypatch.chdir(tmp_path)
    assert run("mark-merged", "--branch", "factory/QA-02", "--pr", "1") == 0
    assert "skip: no kanvas.json" in capsys.readouterr().out
    missing = tmp_path / "nowhere" / "kanvas.json"
    assert run("--board", str(missing), "mark-merged", "--branch", "factory/QA-02", "--pr", "1") == 0
    assert "does not exist" in capsys.readouterr().out


def test_cli_reports_a_broken_board(board_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    board_path.write_text("{not json", encoding="utf-8")
    shutil.rmtree(board_path.parent / ".agents")
    assert run("--board", str(board_path), "mark-merged", "--branch", "factory/QA-02", "--pr", "1") == 1
    assert "error:" in capsys.readouterr().err


def test_cli_fails_when_the_board_is_invalid_after_the_change(
    board_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    board = ks.load_board(board_path)
    board["tasks"].append({"id": "FT-09", "title": "early", "state": "todo", "deps": ["FT-99"]})
    write_json(board_path, board)
    assert run("--board", str(board_path), "mark-merged", "--branch", "factory/QA-02", "--pr", "1") == 1
    captured = capsys.readouterr()
    assert "marked QA-02 done" in captured.out
    assert "FT-99" in captured.err


def test_cli_requires_branch_and_pr() -> None:
    with pytest.raises(SystemExit):
        run("mark-merged", "--branch", "factory/QA-02")
    with pytest.raises(SystemExit):
        run("mark-merged", "--pr", "nope", "--branch", "factory/QA-02")


def test_module_entry_point(board_path: Path) -> None:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "factory.kanvas_sync",
            "--board",
            str(board_path),
            "mark-merged",
            "--branch",
            "factory/QA-02",
            "--pr",
            "5",
            "--sha",
            "0123456789",
        ],
        capture_output=True,
        text=True,
        check=False,
        cwd=Path(ks.__file__).resolve().parents[1],
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(board_path.read_text(encoding="utf-8"))["tasks"][1]["state"] == "done"
