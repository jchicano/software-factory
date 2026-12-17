from __future__ import annotations

import json
from pathlib import Path

import pytest
from support import write_json

from factory.contract import ContractError, load_contract, main, parse_contract, render_progress


def test_valid_contract_round_trips(contract_data: dict[str, object]) -> None:
    contract = parse_contract(contract_data)
    assert contract.reversibility_tier == "tier-1-auto"
    assert contract.commands == ("make check",)
    assert contract.to_dict() == contract_data


def test_all_problems_are_reported_at_once(contract_data: dict[str, object]) -> None:
    contract_data.update(goal=" ", done_when=["review by eye"], reversibility_tier="tier-0", extra=1, id="qa7")
    with pytest.raises(ContractError) as err:
        parse_contract(contract_data)
    text = " | ".join(err.value.problems)
    for expected in ("unknown fields: extra", "'goal'", "review by eye", "cmd:", "reversibility_tier", "'id'"):
        assert expected in text


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("inputs", "not-a-list"),
        ("constraints", []),
        ("done_when", []),
        ("done_when", ["check: observation only"]),
        ("done_when", ["cmd:   "]),
        ("constraints", ["ok", ""]),
        ("title", "  "),
    ],
)
def test_invalid_fields_are_rejected(contract_data: dict[str, object], field: str, value: object) -> None:
    contract_data[field] = value
    with pytest.raises(ContractError):
        parse_contract(contract_data)


def test_missing_fields_and_non_objects() -> None:
    with pytest.raises(ContractError, match="missing fields"):
        parse_contract({"goal": "x"})
    with pytest.raises(ContractError, match="JSON object"):
        parse_contract(["no"])


def test_progress_template_lists_every_criterion(contract_data: dict[str, object]) -> None:
    text = render_progress(parse_contract(contract_data))
    assert text.startswith("# PROGRESS - QA-07 Reject zero quantity")
    assert "- [ ] cmd: make check" in text
    assert "same failure twice" in text


def test_load_contract_reports_bad_json(tmp_path: Path) -> None:
    bad = tmp_path / "c.json"
    bad.write_text("{", encoding="utf-8")
    with pytest.raises(ContractError, match="invalid JSON"):
        load_contract(bad)


def test_cli(tmp_path: Path, contract_data: dict[str, object], capsys: pytest.CaptureFixture[str]) -> None:
    good = write_json(tmp_path / "good.json", contract_data)
    bad = write_json(tmp_path / "bad.json", {"goal": "x"})
    assert main(["validate", str(good)]) == 0
    assert main(["validate", str(good), str(bad), str(tmp_path / "missing.json")]) == 1
    assert "missing fields" in capsys.readouterr().err
    out = tmp_path / "PROGRESS.md"
    assert main(["progress", str(good), "-o", str(out)]) == 0
    assert "Done criteria" in out.read_text(encoding="utf-8")
    assert main(["progress", str(bad)]) == 1
    capsys.readouterr()
    assert main(["progress", str(good)]) == 0
    assert "# PROGRESS" in capsys.readouterr().out
    assert main(["template"]) == 0
    parse_contract(json.loads(capsys.readouterr().out))
