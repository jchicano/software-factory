"""judge_check: tests a branch touches must be able to fail, and must not be weakened."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from factory.judge_check import contract_is_test_only, is_test_file, main

FENCE = "`" * 3


def git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.email=t@example.com", "-c", "user.name=t", *args], cwd=cwd, check=True, capture_output=True
    )


def write(repo: Path, relative: str, text: str) -> None:
    path = repo / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def commit(repo: Path, message: str) -> None:
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", message)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """Base with one passing test, then a factory branch."""
    git(tmp_path, "init", "-q", "-b", "master")
    write(tmp_path, "README.md", "base\n")
    write(tmp_path, "src/app.py", "def add(a, b):\n    return a + b\n")
    write(tmp_path, "tests/test_app.py", "from app import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n")
    commit(tmp_path, "base")
    git(tmp_path, "switch", "-qc", "factory/QA-01")
    return tmp_path


@pytest.fixture
def check(tmp_path_factory: pytest.TempPathFactory) -> str:
    """Passes unless a test file contains MUST_FAIL, like a suite that only fails on a new failing test."""
    script = tmp_path_factory.mktemp("check") / "check.py"
    script.write_text(
        "import pathlib, sys\n"
        "text = ''.join(p.read_text() for p in pathlib.Path('tests').glob('test_*.py'))\n"
        "sys.exit(1 if 'MUST_FAIL' in text else 0)\n",
        encoding="utf-8",
    )
    return f"{sys.executable} {script}"


def run(repo: Path, check: str, *extra: str) -> int:
    return main(["--base", "master", "--repo", str(repo), "--command", check, *extra])


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("tests/test_orders.py", True),
        ("src/tests/helper.py", True),
        ("spec/orders_spec.rb", True),
        ("app/__tests__/cart.js", True),
        ("conftest.py", True),
        ("src/money_test.py", True),
        ("web/cart.test.ts", True),
        ("web/cart.spec.js", True),
        ("src/orders.py", False),
        ("docs/testing.md", False),
        ("mytests/helper.py", False),
    ],
)
def test_is_test_file(path: str, expected: bool) -> None:
    assert is_test_file(path) is expected


def test_no_test_files_changed(repo: Path, check: str, capsys: pytest.CaptureFixture[str]) -> None:
    write(repo, "README.md", "changed\n")
    commit(repo, "docs")
    assert run(repo, check) == 0
    assert "no test files changed" in capsys.readouterr().out


def test_new_test_that_fails_on_base_is_accepted(repo: Path, check: str, capsys: pytest.CaptureFixture[str]) -> None:
    write(repo, "src/app.py", "def add(a, b):\n    return a + b\n\n\ndef mul(a, b):\n    return a * b\n")
    write(
        repo, "tests/test_mul.py", "from app import mul\n\n\ndef test_mul():\n    assert mul(2, 3) == 6  # MUST_FAIL\n"
    )
    commit(repo, "feature with its test")
    assert run(repo, check) == 0
    assert "fails on the base" in capsys.readouterr().out


def test_changed_tests_that_pass_on_base_are_rejected_when_code_changes(
    check: str, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write(repo, "src/app.py", "def add(a, b):\n    return a + b\n\n\ndef mul(a, b):\n    return a * b\n")
    write(repo, "tests/test_more.py", "from app import add\n\n\ndef test_add_zero():\n    assert add(0, 0) == 0\n")
    commit(repo, "code plus a test that does not exercise it")
    assert run(repo, check) == 1
    assert "passes on the base" in capsys.readouterr().err


def test_test_only_change_that_passes_on_base_is_a_warning(
    repo: Path, check: str, capsys: pytest.CaptureFixture[str]
) -> None:
    write(
        repo,
        "tests/test_properties.py",
        "from app import add\n\n\ndef test_commutative():\n    assert add(1, 2) == add(2, 1)\n",
    )
    commit(repo, "characterization tests")
    assert run(repo, check) == 0
    assert "WARN" in capsys.readouterr().out


def test_strict_mode_rejects_test_only_changes_that_pass_on_base(repo: Path, check: str) -> None:
    write(repo, "tests/test_properties.py", "def test_trivial():\n    assert True\n")
    commit(repo, "tests")
    assert run(repo, check, "--strict") == 1


def contract_block(constraints: list[str]) -> str:
    data = {
        "goal": "Totals never drop",
        "inputs": ["src/app.py"],
        "output": "tests/test_properties.py",
        "constraints": constraints,
        "done_when": ["cmd: make check"],
        "reversibility_tier": "tier-1-auto",
    }
    return FENCE + "factory-contract\n" + json.dumps(data) + "\n" + FENCE


def write_board(repo: Path, desc: str) -> None:
    board = {
        "kanvas": 1,
        "groups": [],
        "tasks": [{"id": "QA-01", "title": "Property tests", "state": "doing", "desc": desc}],
    }
    write(repo, "kanvas.json", json.dumps(board))


def test_contract_can_declare_tests_only(repo: Path, check: str, capsys: pytest.CaptureFixture[str]) -> None:
    write_board(repo, contract_block(["Tests only"]))
    commit(repo, "board")
    # A helper outside the test folders changes too, so the diff alone is not test-only.
    write(repo, "tools/gen.py", "SEED = 1\n")
    write(repo, "tests/test_properties.py", "def test_trivial():\n    assert True\n")
    commit(repo, "tests with helper")
    assert run(repo, check, "--branch", "factory/QA-01") == 0
    assert "WARN" in capsys.readouterr().out
    assert run(repo, check, "--branch", "feature/x") == 1


def test_contract_without_tests_only_keeps_the_rejection(repo: Path, check: str) -> None:
    write_board(repo, contract_block(["Do not change the public API"]))
    write(repo, "tools/gen.py", "SEED = 1\n")
    write(repo, "tests/test_properties.py", "def test_trivial():\n    assert True\n")
    commit(repo, "tests with helper")
    assert run(repo, check, "--task", "QA-01") == 1


def test_contract_lookup_failures_fall_back_to_the_diff(repo: Path, check: str) -> None:
    write(repo, "kanvas.json", "{broken")
    assert contract_is_test_only(repo / "kanvas.json", "QA-01") is None
    write(repo, "kanvas.json", json.dumps({"kanvas": 1, "groups": [], "tasks": []}))
    assert contract_is_test_only(repo / "kanvas.json", "QA-01") is None
    write_board(repo, "no contract here")
    assert contract_is_test_only(repo / "kanvas.json", "QA-01") is None


def test_test_only_diff_is_a_warning_with_a_normal_contract(
    repo: Path, check: str, capsys: pytest.CaptureFixture[str]
) -> None:
    write(repo, "tests/test_properties.py", "def test_trivial():\n    assert True\n")
    commit(repo, "characterization tests")
    write_board(repo, contract_block(["Do not modify source files"]))
    assert contract_is_test_only(repo / "kanvas.json", "QA-01") is False
    assert run(repo, check, "--branch", "factory/QA-01", "--format", "json") == 0
    data = json.loads(capsys.readouterr().out)
    assert data["verdict"] == "warn"
    assert data["test_only"] is True
    assert data["test_only_source"] == "diff"


def test_mixed_diff_with_a_normal_contract_is_still_rejected(
    repo: Path, check: str, capsys: pytest.CaptureFixture[str]
) -> None:
    write_board(repo, contract_block(["Do not modify source files"]))
    write(repo, "tools/gen.py", "SEED = 1\n")
    write(repo, "tests/test_properties.py", "def test_trivial():\n    assert True\n")
    commit(repo, "helper and tests")
    assert run(repo, check, "--branch", "factory/QA-01") == 1
    assert "passes on the base" in capsys.readouterr().err


def test_strict_still_rejects_test_only_diff_with_a_normal_contract(repo: Path, check: str) -> None:
    write(repo, "tests/test_properties.py", "def test_trivial():\n    assert True\n")
    commit(repo, "tests")
    write_board(repo, contract_block(["Do not modify source files"]))
    assert run(repo, check, "--branch", "factory/QA-01", "--strict") == 1


def test_contract_test_only_declaration_in_goal_is_recognized(repo: Path) -> None:
    data = {
        "goal": "Tests only for addition",
        "inputs": ["src/app.py"],
        "output": "tests/test_properties.py",
        "constraints": ["Do not change production code"],
        "done_when": ["cmd: make check"],
        "reversibility_tier": "tier-1-auto",
    }
    write_board(repo, FENCE + "factory-contract\n" + json.dumps(data) + "\n" + FENCE)
    assert contract_is_test_only(repo / "kanvas.json", "QA-01") is True


def test_deleted_test_file_is_rejected(repo: Path, check: str, capsys: pytest.CaptureFixture[str]) -> None:
    (repo / "tests/test_app.py").unlink()
    commit(repo, "delete a test")
    assert run(repo, check) == 1
    assert "deleted test file tests/test_app.py" in capsys.readouterr().err


def test_removed_assertions_are_rejected(repo: Path, check: str, capsys: pytest.CaptureFixture[str]) -> None:
    write(repo, "tests/test_app.py", "from app import add\n\n\ndef test_add():\n    add(1, 2)\n")
    commit(repo, "drop the assertion")
    assert run(repo, check) == 1
    assert "assertion(s) removed" in capsys.readouterr().err


def test_rewritten_assertion_is_not_weakening(repo: Path, check: str) -> None:
    write(repo, "tests/test_app.py", "from app import add\n\n\ndef test_add():\n    assert add(2, 1) == 3\n")
    commit(repo, "rewrite assertion")
    assert run(repo, check, "--tests-only") == 0


@pytest.mark.parametrize("marker", ["@pytest.mark.skip", "@pytest.mark.xfail", "# type: ignore", "# noqa"])
def test_added_skips_and_silencers_are_rejected(repo: Path, check: str, marker: str) -> None:
    prefix = marker + "\n" if marker.startswith("@") else ""
    suffix = "" if prefix else "  " + marker
    write(
        repo,
        "tests/test_app.py",
        f"from app import add\n\n\n{prefix}def test_add():\n    assert add(1, 2) == 3{suffix}\n",
    )
    commit(repo, "silence a test")
    assert run(repo, check) == 1


def test_missing_command_fails_closed(repo: Path, check: str, capsys: pytest.CaptureFixture[str]) -> None:
    write(repo, "tests/test_new.py", "def test_new():\n    assert False\n")
    commit(repo, "test")
    code = main(["--base", "master", "--repo", str(repo), "--command", "definitely-not-a-command-xyz"])
    assert code == 2
    assert "could not run" in capsys.readouterr().err


def test_timeout_fails_closed(repo: Path, check: str) -> None:
    write(repo, "tests/test_new.py", "def test_new():\n    assert False\n")
    commit(repo, "test")
    assert main(["--base", "master", "--repo", str(repo), "--command", "sleep 5", "--timeout", "0.2"]) == 2


def test_missing_base_fails_closed(repo: Path, check: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--base", "does-not-exist", "--repo", str(repo), "--command", "true"]) == 2
    assert "git diff" in capsys.readouterr().err


def test_json_output_and_worktree_cleanup(repo: Path, check: str, capsys: pytest.CaptureFixture[str]) -> None:
    write(repo, "tests/test_properties.py", "def test_trivial():\n    assert True\n")
    commit(repo, "tests")
    assert run(repo, check, "--format", "json") == 0
    data = json.loads(capsys.readouterr().out)
    assert data["verdict"] == "warn" and data["test_only"] is True
    listed = subprocess.run(["git", "worktree", "list"], cwd=repo, capture_output=True, text=True, check=True).stdout
    assert len(listed.strip().splitlines()) == 1


def test_renamed_test_file_counts(repo: Path, check: str) -> None:
    git(repo, "mv", "tests/test_app.py", "tests/test_addition.py")
    commit(repo, "rename")
    assert run(repo, check, "--tests-only") == 0


def test_json_output_ok(repo: Path, check: str, capsys: pytest.CaptureFixture[str]) -> None:
    write(repo, "README.md", "changed\n")
    commit(repo, "docs")
    assert run(repo, check, "--format", "json") == 0
    data = json.loads(capsys.readouterr().out)
    assert data["verdict"] == "ok"


def test_json_output_fail_keeps_stdout_valid_json(repo: Path, check: str, capsys: pytest.CaptureFixture[str]) -> None:
    write(repo, "src/app.py", "def add(a, b):\n    return a + b\n\n\ndef mul(a, b):\n    return a * b\n")
    write(repo, "tests/test_more.py", "from app import add\n\n\ndef test_add_zero():\n    assert add(0, 0) == 0\n")
    commit(repo, "code plus a test that does not exercise it")
    assert run(repo, check, "--format", "json") == 1
    captured = capsys.readouterr()
    data = json.loads(captured.out)
    assert data["verdict"] == "fail"
    assert "TEST-INTEGRITY:" in captured.err
