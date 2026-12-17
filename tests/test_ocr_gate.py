from __future__ import annotations

from pathlib import Path

import pytest
from support import write_json

from factory.ocr_gate import blocking, main, parse_sarif


def result(level: str | None = None, severity: str | None = None, text: str = "finding") -> dict[str, object]:
    r: dict[str, object] = {
        "message": {"text": text + "\nmore detail"},
        "locations": [{"physicalLocation": {"artifactLocation": {"uri": "src/a.py"}, "region": {"startLine": 7}}}],
    }
    if level:
        r["level"] = level
    if severity:
        r["properties"] = {"severity": severity}
    return r


SARIF = {
    "version": "2.1.0",
    "runs": [
        {
            "results": [
                result(severity="critical", text="SQL injection"),
                result(level="error"),
                result(level="note"),
                result(severity="medium", level="error"),
                {"message": "plain", "locations": [{"physicalLocation": {"artifactLocation": {"uri": "b.py"}}}]},
                {"message": {}},
                "not-an-object",
            ]
        },
        {"results": []},
    ],
}


def test_parse_and_block() -> None:
    findings = parse_sarif(SARIF)
    assert [f.severity for f in findings] == ["critical", "high", "low", "medium", "medium", "medium"]
    assert findings[0].location == "src/a.py:7"
    assert findings[0].message == "SQL injection"
    assert findings[4].location == "b.py"
    assert findings[5].location == "?"
    assert len(blocking(findings, "high")) == 2
    assert len(blocking(findings, "low")) == 6


def test_not_sarif() -> None:
    with pytest.raises(ValueError, match="SARIF"):
        parse_sarif({"results": []})


@pytest.mark.parametrize(
    ("report", "message"),
    [
        ({"runs": []}, "no runs"),
        ({"runs": [1]}, "run 0"),
        ({"runs": [{"tool": {}}]}, "run 0"),
        ({"runs": [{"results": []}, {"results": None}]}, "run 1"),
    ],
)
def test_reports_that_cannot_prove_the_review_ran_fail_closed(report: dict[str, object], message: str) -> None:
    """Regression: an empty or truncated report used to pass the gate as "0 findings"."""
    with pytest.raises(ValueError, match=message):
        parse_sarif(report)


def test_malformed_locations_do_not_crash() -> None:
    """Regression: a non-object location field used to raise AttributeError instead of a verdict."""
    odd = {
        "level": "error",
        "message": {"text": "x"},
        "locations": [{"physicalLocation": {"artifactLocation": "a.py"}}],
    }
    assert parse_sarif({"runs": [{"results": [odd, {"level": "error", "locations": "a.py"}]}]})[0].location == "?"


def test_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([str(write_json(tmp_path / "r.sarif", SARIF))]) == 1
    assert "[critical] src/a.py:7 SQL injection" in capsys.readouterr().out
    clean = write_json(tmp_path / "c.sarif", {"runs": [{"results": [result(level="warning")]}]})
    assert main([str(clean)]) == 0
    assert main([str(clean), "--block-on", "medium"]) == 1
    assert main([str(tmp_path / "missing.sarif")]) == 2
    assert main([str(write_json(tmp_path / "empty.sarif", {"version": "2.1.0", "runs": []}))]) == 2
