"""kanvas_sync against the real Kanvas (0.5.0 copy installed in the pilot by `kanvas init`)."""

from __future__ import annotations

import copy
import importlib.util
import json
import shutil
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from support import DUMMY, KANVAS_PY, write_json

from factory import kanvas_sync as ks
from factory.contract import ContractError, parse_contract


def load_kanvas() -> ModuleType:
    spec = importlib.util.spec_from_file_location("kanvas_real", KANVAS_PY)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


KANVAS = load_kanvas()


@pytest.fixture
def board_path(tmp_path: Path) -> Path:
    """Copy of the pilot (board + Kanvas CLI) in a temporary directory."""
    shutil.copy(DUMMY / "kanvas.json", tmp_path / "kanvas.json")
    shutil.copytree(DUMMY / ".agents" / "skills" / "kanvas", tmp_path / ".agents" / "skills" / "kanvas")
    return tmp_path / "kanvas.json"


def board_variants() -> list[dict[str, Any]]:
    base = ks.load_board(DUMMY / "kanvas.json")
    variants = [copy.deepcopy(base)]
    stop = copy.deepcopy(base)
    stop["tasks"][2].pop("yolo")
    stop["tasks"][2]["yolo_before"] = True
    variants.append(stop)
    chain = copy.deepcopy(base)
    chain["tasks"][1]["yolo"] = True  # QA-02 and QA-03 chained under YOLO
    variants.append(chain)
    cyc = copy.deepcopy(base)
    cyc["tasks"][1]["deps"] = ["QA-03"]
    variants.append(cyc)
    broken = copy.deepcopy(base)
    broken["groups"].append({"id": "bad id", "name": "Bad"})
    broken["groups"].append({"id": "QA", "name": "Dup"})
    broken["tasks"].append({"id": "QA-01", "title": "dup", "state": "todo", "deps": ["QA-99", "QA-01"]})
    broken["tasks"].append({"id": "x1", "title": "bad id", "state": "later", "group": "ZZ", "deps": []})
    broken["tasks"].append({"id": "FT-09", "title": "early", "state": "done", "deps": ["FT-01"]})
    variants.append(broken)
    return variants


@pytest.mark.parametrize("board", board_variants())
def test_same_semantics_as_real_kanvas(board: dict[str, Any]) -> None:
    real = KANVAS.parse_board(json.dumps(board))
    assert ks.yolo_cover(board) == KANVAS.yolo_cover(real)
    tasks, real_tasks = ks.task_map(board), KANVAS.task_map(real)
    assert {k: ks.view_state(t, tasks) for k, t in tasks.items()} == {
        k: KANVAS.view_state(t, real_tasks) for k, t in real_tasks.items()
    }
    assert sorted(map(sorted, ks.find_cycles(board))) == sorted(map(sorted, KANVAS.find_cycles(real)))
    real_errors, real_warnings = KANVAS.problems(real)
    errors, warnings = ks.validate_board(board)
    assert len(errors) == len(real_errors)
    assert len([w for w in warnings if "factory-contract" not in w]) == len(real_warnings)


def test_pilot_board_is_valid_and_ready_respects_yolo() -> None:
    board = ks.load_board(DUMMY / "kanvas.json")
    assert ks.validate_board(board) == ([], [])
    assert [t["id"] for t in ks.ready_tasks(board)] == ["QA-02"]
    assert ks.yolo_cover(board) == {"QA-03": "QA-03", "QA-02": "QA-03", "QA-01": "QA-03"}
    tiers = {t["id"]: c.reversibility_tier for t in board["tasks"] if (c := ks.extract_contract(t))}
    assert set(tiers.values()) == {"tier-1-auto", "tier-2-review", "tier-3-human"}


def test_contract_block_round_trip(contract_data: dict[str, object]) -> None:
    contract = parse_contract(contract_data)
    desc = ks.contract_description(contract)
    assert desc.startswith(contract.goal)
    found = ks.extract_contract({"desc": desc})
    assert found is not None
    assert found.goal == contract.goal
    assert ks.extract_contract({"desc": "no contract"}) is None
    in_note = ks.extract_contract({"desc": "an idea", "notes": [{"text": "chat"}, {"text": desc}]})
    assert in_note is not None and in_note.goal == contract.goal
    newest = ks.extract_contract({"notes": [{"text": desc}, {"text": desc.replace(contract.goal, "newer goal")}]})
    assert newest is not None and newest.goal == "newer goal"
    with pytest.raises(ContractError, match="invalid JSON"):
        ks.extract_contract({"desc": "```factory-contract\n{roto\n```"})
    assert ks.extract_contract({"notes": [{"by": "human", "text": desc}]}) is None
    with pytest.raises(ContractError, match="invalid JSON"):
        ks.extract_contract({"notes": [{"text": desc}, {"by": "opencode", "text": "```factory-contract\n{roto\n```"}]})


def test_invalid_contract_and_missing_contract_are_reported() -> None:
    board = ks.load_board(DUMMY / "kanvas.json")
    board["tasks"][1]["desc"] = "```factory-contract\n{}\n```"
    board["tasks"][3]["desc"] = "no block"
    errors, warnings = ks.validate_board(board)
    assert any("invalid contract" in e for e in errors)
    assert any("FT-01: no factory-contract block" in w for w in warnings)


def test_needs_contract_lists_missing_and_invalid(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    board = copy.deepcopy(ks.load_board(DUMMY / "kanvas.json"))
    missing = board["tasks"][1]
    missing["desc"] = "an idea typed in the panel"
    invalid = board["tasks"][3]
    invalid["desc"] = "```factory-contract\n{}\n```"
    path = write_json(tmp_path / "kanvas.json", board)
    assert [t["id"] for t in ks.needs_contract(ks.load_board(path))] == [missing["id"], invalid["id"]]
    assert ks.main(["--board", str(path), "needs-contract", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert [r["id"] for r in rows] == [missing["id"], invalid["id"]]
    assert rows[0]["problem"] == "no factory-contract block"
    assert rows[1]["problem"].startswith("invalid contract:")
    assert ks.main(["--board", str(path), "needs-contract"]) == 0
    assert f"{missing['id']}  [{missing['state']}]" in capsys.readouterr().out
    assert ks.main(["--board", str(path), "needs-contract", "--state", "done"]) == 0
    assert "Every task has a contract." in capsys.readouterr().out
    assert ks.main(["--board", str(DUMMY / "kanvas.json"), "needs-contract"]) == 0
    assert "Every task has a contract." in capsys.readouterr().out


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("{", "invalid JSON"),
        ("[]", "JSON object"),
        ('{"kanvas": 9}', "newer"),
        ('{"tasks": {}}', "list of objects"),
        ('{"tasks": [{"title": "x"}]}', "'id'"),
    ],
)
def test_load_board_errors(tmp_path: Path, text: str, message: str) -> None:
    path = tmp_path / "kanvas.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ks.BoardError, match=message):
        ks.load_board(path)


def test_find_board(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, board_path: Path) -> None:
    nested = tmp_path / "a" / "b"
    nested.mkdir(parents=True)
    monkeypatch.delenv("KANVAS_BOARD", raising=False)
    assert ks.find_board(nested) == board_path
    monkeypatch.setenv("KANVAS_BOARD", "/x/kanvas.json")
    assert ks.find_board(nested) == Path("/x/kanvas.json")
    monkeypatch.delenv("KANVAS_BOARD")
    with pytest.raises(ks.BoardError, match="kanvas init"):
        ks.find_board(Path("/"))


def test_kanvas_command_resolution(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, board_path: Path) -> None:
    monkeypatch.delenv("KANVAS_CMD", raising=False)
    assert ks.kanvas_command(board_path)[1].endswith(".agents/skills/kanvas/kanvas.py")
    monkeypatch.setenv("KANVAS_CMD", "uvx kanvas-board")
    assert ks.kanvas_command(board_path) == ["uvx", "kanvas-board"]
    monkeypatch.delenv("KANVAS_CMD")
    lonely = tmp_path / "lonely" / "kanvas.json"
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(ks.BoardError, match="cannot find Kanvas"):
        ks.kanvas_command(lonely)
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/kanvas")
    assert ks.kanvas_command(lonely) == ["kanvas"]


def run(board: Path, *args: str) -> int:
    return ks.main(["--board", str(board), "--as", "pytest", *args])


def test_full_cycle_through_the_real_cli(
    board_path: Path, tmp_path: Path, contract_data: dict[str, object], capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(board_path, "validate") == 0
    capsys.readouterr()
    assert run(board_path, "ready", "--json") == 0
    assert [r["id"] for r in json.loads(capsys.readouterr().out)] == ["QA-02"]

    out = tmp_path / "work" / "QA-02.json"
    assert run(board_path, "contract", "QA-02", "-o", str(out)) == 0
    assert parse_contract(json.loads(out.read_text(encoding="utf-8"))).id == "QA-02"

    # New proposal via kanvas batch: arrives as proposed and carries its contract.
    contract_file = write_json(tmp_path / "c.json", contract_data)
    capsys.readouterr()
    assert run(board_path, "propose", str(contract_file), "--group", "Quality", "--dry-run") == 0
    assert json.loads(capsys.readouterr().out)["tasks"][0]["title"] == "Reject zero quantity"
    assert run(board_path, "propose", str(contract_file), "--group", "Quality") == 0
    board = ks.load_board(board_path)
    new = ks.task_map(board)["QA-04"]
    assert new["state"] == "proposed"
    assert new["by"] == "pytest"
    assert ks.extract_contract(new) == parse_contract(
        {k: v for k, v in contract_data.items() if k not in ("id", "title")}
    )

    # YOLO: QA-02 is covered by QA-03 -> finish moves it to done; QA-03 unblocks and ends in review.
    assert run(board_path, "start", "QA-02", "--plan", "Plan: document") == 0
    assert run(board_path, "note", "QA-02", "avance") == 0
    assert run(board_path, "finish", "QA-02", "--summary", "Rules documented") == 0
    summary = tmp_path / "s.md"
    summary.write_text("Property tests added", encoding="utf-8")
    assert run(board_path, "start", "QA-03", "--plan", "Plan: tests") == 0
    assert run(board_path, "finish", "QA-03", "--summary-file", str(summary)) == 0
    states = {t["id"]: t["state"] for t in ks.load_board(board_path)["tasks"]}
    assert (states["QA-02"], states["QA-03"]) == ("done", "review")
    assert run(board_path, "validate") == 0

    capsys.readouterr()
    assert run(board_path, "ready") == 0
    assert "No tasks ready" in capsys.readouterr().out


def test_cli_errors(board_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(board_path, "start", "FT-02", "--plan", "x") == 1
    assert "blocked" in capsys.readouterr().err
    assert run(board_path, "contract", "ZZ-1") == 1
    board = ks.load_board(board_path)
    board["tasks"][1]["desc"] = "no contract"
    write_json(board_path, board)
    assert run(board_path, "contract", "QA-02") == 1
    assert "has no factory-contract block" in capsys.readouterr().err
    board["tasks"][1]["deps"] = ["QA-03"]
    board["tasks"][2]["deps"] = ["QA-02"]
    write_json(board_path, board)
    assert run(board_path, "validate") == 1
    assert "circular dependency" in capsys.readouterr().out
    untitled = write_json(
        tmp_path / "u.json",
        {
            "goal": "g",
            "inputs": [],
            "output": "o",
            "constraints": ["c"],
            "done_when": ["cmd: x"],
            "reversibility_tier": "tier-1-auto",
        },
    )
    assert run(board_path, "propose", str(untitled), "--group", "Quality") == 1
    assert "title" in capsys.readouterr().err


def test_ready_prints_rows(board_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(board_path, "ready") == 0
    assert "QA-02  [tier-1-auto]" in capsys.readouterr().out
