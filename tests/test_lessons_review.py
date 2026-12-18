"""Lessons memory and the criterion-by-criterion review verdict."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from support import DUMMY

from factory import lessons
from factory import review_check as rc


@pytest.fixture
def project(tmp_path: Path) -> Path:
    shutil.copy(DUMMY / "kanvas.json", tmp_path / "kanvas.json")
    shutil.copytree(DUMMY / ".agents" / "skills" / "kanvas", tmp_path / ".agents" / "skills" / "kanvas")
    return tmp_path


def lessons_cli(project: Path, *args: str) -> int:
    return lessons.main(["--board", str(project / "kanvas.json"), *args])


def test_missing_file_is_valid_and_empty(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert lessons_cli(project, "validate") == 0
    assert "no .factory/lessons.md" in capsys.readouterr().out
    assert lessons_cli(project, "list") == 0
    assert "No active lessons" in capsys.readouterr().out


def test_capture_promotes_only_when_repeated(project: Path) -> None:
    first = lessons.capture(project, "QA-01", "tests", "test_total fails", "run/a1", "2026-12-18")
    assert first["promoted"] is None
    assert not lessons.lessons_path(project).exists()
    second = lessons.capture(project, "QA-02", "tests", "test_total fails", "run/b1", "2026-12-18")
    assert second["promoted"] == "L-001"
    _, parsed, problems = lessons.load(project)
    assert not problems
    assert parsed[0].evidence == ["run/a1", "run/b1"] and parsed[0].status == "active"
    third = lessons.capture(project, "QA-03", "tests", "test_total fails", "run/c1", "2026-12-19")
    assert third["promoted"] is None
    _, parsed, _ = lessons.load(project)
    assert parsed[0].evidence[-1] == "run/c1" and len(parsed) == 1


def test_same_task_three_times_promotes(project: Path) -> None:
    for n in range(3):
        result = lessons.capture(project, "QA-01", "lint", "ruff E501", f"run/{n}", "2026-12-18")
    assert result["promoted"] == "L-001"
    assert [c["id"] for c in lessons.check_candidates(project)] == ["L-001"]


def test_list_supersede_and_validate(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for task in ("QA-01", "QA-02"):
        lessons.capture(project, task, "tests", "boom", f"evidence {task}", "2026-12-18")
    capsys.readouterr()
    assert lessons_cli(project, "list") == 0
    assert "L-001 [active, 2026-12-18]" in capsys.readouterr().out
    assert lessons_cli(project, "--format", "json", "list", "--all") == 0
    assert json.loads(capsys.readouterr().out)[0]["id"] == "L-001"
    assert lessons_cli(project, "supersede", "L-001", "--by", "tests/test_gate.py", "--date", "2026-12-20") == 0
    _, parsed, problems = lessons.load(project)
    assert parsed[0].status == "superseded" and parsed[0].superseded == "2026-12-20 by tests/test_gate.py"
    assert not problems
    assert lessons_cli(project, "list") == 0
    assert "No active lessons" in capsys.readouterr().out
    assert lessons_cli(project, "supersede", "L-404", "--by", "x") == 2
    assert lessons_cli(project, "check-candidates") == 0
    assert "No lesson needs" in capsys.readouterr().out


@pytest.mark.parametrize(
    "body",
    [
        "## L-001\n- Status: maybe\n- Created: 2026-12-18\n- Evidence: x\n- Lesson: y\n",
        "## L-001\n- Status: active\n- Created: yesterday\n- Evidence: x\n- Lesson: y\n",
        "## L-001\n- Status: superseded\n- Created: 2026-12-18\n- Evidence: x\n- Lesson: y\n",
        "## L-001\n- Status: active\n- Created: 2026-12-18\n- Lesson: y\n",
        "## L-001\n- Status: active\n- Created: 2026-12-18\n- Evidence: x\n",
        "## L-001\n- Status: active\n- Created: 2026-12-18\n- Evidence: x\n- Lesson: y\nfree text\n",
        "## L-001\n- Status: active\n- Created: 2026-12-18\n- Evidence: x\n- Lesson: y\n"
        "## L-001\n- Status: active\n- Created: 2026-12-18\n- Evidence: x\n- Lesson: y\n",
    ],
)
def test_malformed_lessons_fail_validation(project: Path, body: str) -> None:
    path = lessons.lessons_path(project)
    path.parent.mkdir(parents=True)
    path.write_text("# Lessons\n\n" + body, encoding="utf-8")
    assert lessons_cli(project, "validate") == 1
    assert lessons_cli(project, "supersede", "L-001", "--by", "x") == 2
    result = lessons.capture(project, "QA-01", "tests", "boom", "e", "2026-12-18")
    assert "warning" in result


def test_capture_and_candidates_cli(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for task in ("QA-01", "QA-02", "QA-03"):
        code = lessons_cli(
            project,
            "capture",
            "--task",
            task,
            "--kind",
            "tests",
            "--message",
            "boom",
            "--evidence",
            task,
            "--date",
            "2026-12-18",
        )
        assert code == 0
    capsys.readouterr()
    assert lessons_cli(project, "capture", "--task", "QA-04", "--message", "boom") == 0
    capsys.readouterr()
    assert lessons_cli(project, "--format", "json", "check-candidates") == 0
    assert json.loads(capsys.readouterr().out)[0]["id"] == "L-001"
    assert lessons_cli(project, "check-candidates") == 0
    assert "L-001 (seen" in capsys.readouterr().out


def test_attempts_capture_lessons(project: Path) -> None:
    from factory import attempts

    board = ["--board", str(project / "kanvas.json")]
    for task in ("QA-02", "QA-03"):
        attempts.main([*board, "start", task])
        attempts.main([*board, "record", task, "--status", "failed", "--kind", "tests", "--message", "same boom"])
    _, parsed, _ = lessons.load(project)
    assert len(parsed) == 1 and "same boom" in parsed[0].lesson


PASSING = "FACTORY_CRITERION 1: PASS - ok\nFACTORY_CRITERION 2: PASS - ok\nFACTORY_REVIEW: PASS\n"


@pytest.mark.parametrize(
    ("review", "reviewer_exit", "problem"),
    [
        (PASSING, 0, None),
        ("- `FACTORY_CRITERION 1`: `PASS`\n* FACTORY_CRITERION 2: PASS\n`FACTORY_REVIEW`: PASS", 0, None),
        (PASSING, 3, "exited with 3"),
        ("FACTORY_CRITERION 1: PASS\nFACTORY_REVIEW: PASS", 0, "no verdict for criterion 2"),
        (PASSING + "FACTORY_CRITERION 3: PASS\n", 0, "unknown criterion 3"),
        (PASSING + "FACTORY_CRITERION 1: PASS\n", 0, "answered twice"),
        (PASSING.replace("2: PASS", "2: FAIL"), 0, "criterion 2 failed"),
        (PASSING.replace("FACTORY_REVIEW: PASS", ""), 0, "no final"),
        ("FACTORY_REVIEW: PASS\nFACTORY_REVIEW: FAIL\n" + PASSING, 0, "contradictory"),
        (PASSING.replace("FACTORY_REVIEW: PASS", "FACTORY_REVIEW: FAIL"), 0, "final verdict is FAIL"),
        (
            "FACTORY_CRITERION 1: FAIL\nFACTORY_CRITERION 2: PASS\nFACTORY_REVIEW: PASS",
            0,
            "PASS but some criteria failed",
        ),
    ],
)
def test_review_verdicts(review: str, reviewer_exit: int, problem: str | None) -> None:
    result = rc.evaluate(review, ["one", "two"], reviewer_exit)
    if problem is None:
        assert result.passed, result.problems
    else:
        assert not result.passed
        assert any(problem in p for p in result.problems), result.problems


def test_review_without_criteria_fails_closed() -> None:
    assert not rc.evaluate("FACTORY_REVIEW: PASS", []).passed


def contract_file(project: Path) -> Path:
    path = project / "contract.json"
    data = {
        "goal": "g",
        "inputs": ["src/a.py"],
        "output": "o",
        "constraints": ["none"],
        "done_when": ["cmd: make check", "check: two"],
        "reversibility_tier": "tier-1-auto",
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_review_cli_posts_failures_on_the_board(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    contract = contract_file(project)
    review = project / "review.txt"
    review.write_text(PASSING, encoding="utf-8")
    base = ["--contract", str(contract), "--review", str(review)]
    assert rc.main(base) == 0
    assert "PASS: 2 criterion(s)" in capsys.readouterr().out
    review.write_text(PASSING.replace("2: PASS", "2: FAIL"), encoding="utf-8")
    code = rc.main([*base, "--task", "QA-03", "--board", str(project / "kanvas.json"), "--evidence", "run/a1"])
    assert code == 1
    assert "criterion 2 failed" in capsys.readouterr().err
    board = json.loads((project / "kanvas.json").read_text(encoding="utf-8"))
    note = next(t for t in board["tasks"] if t["id"] == "QA-03")["notes"][-1]["text"]
    assert note.startswith("Needs you: REVIEW:") and "Evidence: run/a1" in note
    code = rc.main([*base, "--format", "json"])
    assert code == 1 and json.loads(capsys.readouterr().out)["passed"] is False


def test_review_cli_usage_errors(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    contract = contract_file(project)
    assert rc.main(["--contract", str(project / "missing.json"), "--review", str(contract)]) == 2
    assert rc.main(["--contract", str(contract), "--review", str(project / "missing.txt")]) == 2
    import io

    monkeypatch.setattr("sys.stdin", io.StringIO(PASSING))
    assert rc.main(["--contract", str(contract), "--review", "-"]) == 0
