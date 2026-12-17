from __future__ import annotations

import json
from pathlib import Path

import pytest
from support import DUMMY, write_json

from factory.architecture import check, main, parse_rules

RULES = {"package": "src/app", "layers": ["domain", "service"], "forbidden_imports": {"domain": ["sqlite3"]}}


def make_package(root: Path, files: dict[str, str]) -> None:
    pkg = root / "src" / "app"
    pkg.mkdir(parents=True)
    for name, code in files.items():
        (pkg / name).write_text(code, encoding="utf-8")


def test_pilot_respects_its_layers() -> None:
    policy = json.loads((DUMMY / "factory.policy.json").read_text(encoding="utf-8"))
    assert check(DUMMY, parse_rules(policy["architecture"])) == []


def test_upward_and_forbidden_imports_fail(tmp_path: Path) -> None:
    make_package(
        tmp_path,
        {
            "__init__.py": "from app.service import run\n",
            "domain.py": (
                "import sqlite3.dbapi2\nfrom app.service import run\nfrom . import service\nfrom .service import x\n"
            ),
            "service.py": "from app.domain import Order\nimport json\nrun = x = 1\n",
            "helpers.py": "from app.service import run\n",
        },
    )
    errors = check(tmp_path, parse_rules(RULES))
    assert len(errors) == 4
    assert all("src/app/domain.py" in e for e in errors)
    assert any("must not import 'sqlite3.dbapi2'" in e for e in errors)
    assert sum("higher layer 'service'" in e for e in errors) == 3


def test_missing_package_and_layers(tmp_path: Path) -> None:
    assert check(tmp_path, parse_rules(RULES)) == ["package src/app does not exist"]
    make_package(tmp_path, {"domain.py": ""})
    assert check(tmp_path, parse_rules(RULES)) == ["layer 'service' does not exist in src/app"]


@pytest.mark.parametrize(
    "data",
    [[], {"layers": ["a"]}, {"package": "p", "layers": []}, {"package": "p", "layers": ["a"], "forbidden_imports": []}],
)
def test_rules_validation(data: object) -> None:
    with pytest.raises(ValueError):
        parse_rules(data)


def test_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    pilot = ["--policy", str(DUMMY / "factory.policy.json"), "--root", str(DUMMY)]
    assert main(pilot) == 0
    assert main(["--policy", str(write_json(tmp_path / "p.json", {"version": 1}))]) == 0
    assert "nothing to check" in capsys.readouterr().out
    make_package(tmp_path, {"domain.py": "import sqlite3\n", "service.py": ""})
    policy = write_json(tmp_path / "q.json", {"architecture": RULES})
    assert main(["--policy", str(policy), "--root", str(tmp_path)]) == 1
    assert main(["--policy", str(tmp_path / "missing.json")]) == 2
