"""needs_you: one digest of everything waiting on a human."""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest
from support import DUMMY, write_json

from factory import needs_you as ny
from factory.kanvas_sync import load_board

NOW = "2026-12-25T12:00:00Z"
NOW_DT = datetime(2026, 12, 25, 12, tzinfo=timezone.utc)


def pr(number: int, **overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "number": number,
        "title": f"PR {number}",
        "url": f"https://github.com/acme/app/pull/{number}",
        "headRefName": f"factory/QA-{number:02d}",
        "labels": [],
        "createdAt": "2026-12-24T12:00:00Z",
        "updatedAt": "2026-12-24T12:00:00Z",
        "isDraft": False,
        "mergeStateStatus": "CLEAN",
    }
    data.update(overrides)
    return data


def board(tmp_path: Path, tasks: list[dict[str, Any]]) -> Path:
    data = {"version": 1, "groups": [{"id": "QA", "name": "Quality"}], "tasks": tasks}
    return write_json(tmp_path / "kanvas.json", data)


CONTRACT = (
    "```factory-contract\n"
    + json.dumps(
        {
            "goal": "x",
            "inputs": ["a"],
            "output": "b",
            "constraints": ["keep the API"],
            "done_when": ["cmd: make check"],
            "reversibility_tier": "tier-1-auto",
        }
    )
    + "\n```"
)


def t(task_id: str, state: str, at: str = "2026-12-24T12:00:00Z", **extra: Any) -> dict[str, Any]:
    data = {"id": task_id, "title": f"Task {task_id}", "state": state, "group": "QA", "deps": [], "at": at}
    data["desc"] = f"Task {task_id}\n{CONTRACT}"
    data.update(extra)
    return data


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2026-12-17T09:00:27Z", datetime(2026, 12, 17, 9, 0, 27, tzinfo=timezone.utc)),
        ("2026-12-17T10:00:27+01:00", datetime(2026, 12, 17, 9, 0, 27, tzinfo=timezone.utc)),
        ("2026-12-17T09:00:27", datetime(2026, 12, 17, 9, 0, 27, tzinfo=timezone.utc)),
        ("yesterday", None),
        ("", None),
        (None, None),
        (17, None),
    ],
)
def test_parse_time(value: object, expected: datetime | None) -> None:
    assert ny.parse_time(value) == expected


def test_last_update_uses_creation_start_and_notes() -> None:
    task = t(
        "QA-01",
        "doing",
        at="2026-12-01T00:00:00Z",
        started={"at": "2026-12-05T00:00:00Z", "by": "agent"},
        notes=[{"at": "2026-12-03T00:00:00Z"}, {"at": "2026-12-20T00:00:00Z"}, "junk", {"at": "bad"}],
    )
    assert ny.last_update(task) == datetime(2026, 12, 20, tzinfo=timezone.utc)
    assert ny.last_update({"id": "X-1", "notes": "junk", "started": "junk"}) is None


def test_board_items_by_state_and_staleness(tmp_path: Path) -> None:
    path = board(
        tmp_path,
        [
            t("QA-01", "proposed"),
            t("QA-02", "proposed", at="2026-12-01T00:00:00Z"),
            t("QA-03", "review"),
            t("QA-04", "doing"),
            t("QA-05", "doing", at="2026-12-01T00:00:00Z"),
            t("QA-06", "doing", at="2026-12-01T00:00:00Z", notes=[{"at": "2026-12-24T00:00:00Z", "text": "alive"}]),
            t("QA-07", "todo", at="2026-12-01T00:00:00Z"),
            t("QA-08", "done", at="2026-12-01T00:00:00Z"),
        ],
    )
    items = ny.board_items(load_board(path), NOW_DT, 3)
    got = {(i.kind, i.ref, i.stale, i.age_days) for i in items}
    assert got == {
        ("approve", "QA-01", False, 1),
        ("approve", "QA-02", True, 24),
        ("review", "QA-03", False, 1),
        ("stalled", "QA-05", True, 24),
    }


def test_contract_items_for_tasks_created_in_the_panel(tmp_path: Path) -> None:
    block = (
        "```factory-contract\n"
        + json.dumps(
            {
                "goal": "x",
                "inputs": ["a"],
                "output": "b",
                "constraints": ["keep the API"],
                "done_when": ["cmd: make check"],
                "reversibility_tier": "tier-1-auto",
            }
        )
        + "\n```"
    )
    path = board(
        tmp_path,
        [
            t("QA-01", "proposed", desc=""),
            t("QA-02", "proposed", desc=f"idea\n{block}"),
            t("QA-03", "todo", desc=""),
            t("QA-04", "todo", desc=f"idea\n{block}"),
            t("QA-05", "todo", desc="```factory-contract\n{}\n```"),
        ],
    )
    items = ny.board_items(load_board(path), NOW_DT, 3)
    assert {(i.kind, i.ref) for i in items} == {
        ("approve", "QA-01"),
        ("approve", "QA-02"),
        ("contract", "QA-03"),
        ("contract", "QA-05"),
    }
    by_ref = {i.ref: i for i in items}
    assert "no factory-contract block" in by_ref["QA-01"].why
    assert "no factory-contract block" not in by_ref["QA-02"].why
    assert "add or fix it in the board" in by_ref["QA-03"].why
    assert "invalid contract" in by_ref["QA-05"].why


def test_digest_surfaces_unread_comments_on_proposals(tmp_path: Path) -> None:
    question = "Should this fail when the real house model is used?"
    path = board(
        tmp_path,
        [
            t(
                "QA-01",
                "proposed",
                notes=[{"at": "2026-12-24T10:00:00Z", "by": "human", "text": question}],
            )
        ],
    )
    [item] = ny.build(path, [], NOW_DT, 3).items
    assert item.kind == "approve"
    assert "1 unread comment(s) for the planner" in item.why
    assert question in item.why
    assert question in ny.render_markdown(ny.Digest(items=[item]), 3)
    from factory.feedback import ack

    ack(tmp_path, load_board(path)["tasks"][0])
    [acked] = ny.build(path, [], NOW_DT, 3).items
    assert "unread comment" not in acked.why


def test_task_without_timestamps_is_listed_but_never_stale(tmp_path: Path) -> None:
    path = board(tmp_path, [{"id": "QA-01", "title": "x", "state": "proposed", "group": "QA", "deps": []}])
    [item] = ny.board_items(load_board(path), NOW_DT, 0)
    assert (item.age_days, item.stale) == (None, False)


def test_pr_classification() -> None:
    prs = [
        pr(1, labels=[{"name": "factory:tier-3-human"}]),
        pr(2, labels=[{"name": "factory:tier-2-review"}]),
        pr(3, labels=[{"name": "factory:tier-2-review"}], mergeStateStatus="BLOCKED"),
        pr(4, labels=[{"name": "factory:tier-2-review"}], createdAt="2026-12-01T00:00:00Z"),
        pr(5, labels=["factory:tier-1-auto"], headRefName="feature/x", mergeStateStatus="unstable"),
        pr(6, labels=[{"name": "factory:tier-1-auto"}]),
        pr(7, headRefName="factory/QA-07", createdAt="2026-12-10T00:00:00Z"),
        pr(8, headRefName="feature/y", mergeStateStatus="DIRTY", createdAt="2026-12-01T00:00:00Z"),
        pr(9, labels=[{"name": "factory:tier-3-human"}], isDraft=True),
        pr(10, labels="junk", headRefName="factory/QA-10", mergeStateStatus=None),
        pr(11, labels=[{"name": 3}, {"x": 1}], headRefName="factory/QA-11", mergeStateStatus="BEHIND"),
    ]
    items = ny.pr_items(prs, NOW_DT, 3)
    got = {(i.kind, i.ref): i.why for i in items}
    assert got == {
        ("sign-off", "#1"): "tier-3: only a human can merge it",
        ("tier-2", "#3"): "tier-2 merge state blocked",
        ("tier-2", "#4"): "tier-2 open for 24 days",
        ("factory-pr", "#5"): "factory PR merge state unstable",
        ("factory-pr", "#7"): "factory PR open for 15 days",
        ("factory-pr", "#11"): "factory PR merge state behind",
    }
    assert all(i.url.startswith("https://github.com/acme/app/pull/") for i in items)


def test_markdown_digest_groups_sections_in_order(tmp_path: Path) -> None:
    path = board(tmp_path, [t("QA-01", "proposed", at="2026-12-01T00:00:00Z"), t("QA-02", "review")])
    prs = [pr(5, labels=[{"name": "factory:tier-3-human"}])]
    digest = ny.build(path, prs, NOW_DT, 3)
    digest.notes.append("GitHub: example note.")
    text = ny.render_markdown(digest, 3)
    assert text.startswith("# Needs you (3)\n")
    assert text.index("## Proposals to approve") < text.index("## Finished work to review") < text.index("tier-3")
    assert "- QA-01 Task QA-01: proposal waiting for your approval, 24 days **(waiting 3+ days)**" in text
    assert "- QA-02 Task QA-02: finished work waiting for your review, 1 days\n" in text
    assert "- [#5](https://github.com/acme/app/pull/5) PR 5: tier-3: only a human can merge it, 1 days" in text
    assert "Stalled" not in text
    assert text.endswith("> GitHub: example note.\n")


def test_markdown_without_age_and_nothing_pending() -> None:
    digest = ny.Digest(items=[ny.Item("stalled", "QA-1", "T", "why")])
    assert ny.render_markdown(digest, 3) == "# Needs you (1)\n\n## Stalled in progress\n- QA-1 T: why\n"
    assert ny.render_markdown(ny.Digest(), 3) == ny.NOTHING + "\n"


def test_build_without_board_or_prs() -> None:
    digest = ny.build(None, None, NOW_DT, 3)
    assert not digest.action_needed
    assert digest.notes == ["Kanvas: no kanvas.json found, so the board was not checked."]
    assert digest.to_dict() == {"action_needed": False, "items": [], "notes": digest.notes}


class Done:
    def __init__(self, code: int, out: str = "", err: str = "") -> None:
        self.returncode, self.stdout, self.stderr = code, out, err


def test_fetch_prs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("factory.needs_you.shutil.which", lambda _: None)
    assert ny.fetch_prs() == (None, "GitHub: gh is not installed, so pull requests were not checked.")

    monkeypatch.setattr("factory.needs_you.shutil.which", lambda _: "/usr/bin/gh")
    calls: list[list[str]] = []

    def ok(cmd: list[str], **_: Any) -> Done:
        calls.append(cmd)
        return Done(0, json.dumps([pr(1)]))

    monkeypatch.setattr("factory.needs_you.subprocess.run", ok)
    prs, note = ny.fetch_prs()
    assert note is None and prs is not None and prs[0]["number"] == 1
    assert calls[0][:5] == ["gh", "pr", "list", "--state", "open"]
    assert ny.PR_FIELDS in calls[0]

    monkeypatch.setattr("factory.needs_you.subprocess.run", lambda *a, **k: Done(0, ""))
    assert ny.fetch_prs() == ([], None)

    monkeypatch.setattr(
        "factory.needs_you.subprocess.run",
        lambda *a, **k: Done(4, "", "To get started with GitHub CLI, run: gh auth login\nmore"),
    )
    assert ny.fetch_prs() == (
        None,
        "GitHub: gh failed (To get started with GitHub CLI, run: gh auth login), so pull requests were not checked.",
    )
    monkeypatch.setattr("factory.needs_you.subprocess.run", lambda *a, **k: Done(1))
    assert ny.fetch_prs()[1] == "GitHub: gh failed (exit code 1), so pull requests were not checked."

    def boom(*_: Any, **__: Any) -> Done:
        raise subprocess.TimeoutExpired("gh", 60)

    monkeypatch.setattr("factory.needs_you.subprocess.run", boom)
    note = ny.fetch_prs()[1]
    assert note is not None and note.startswith("GitHub: could not run gh")


@pytest.mark.parametrize("data", [{}, [1], "x"])
def test_pr_list_shape(data: object) -> None:
    with pytest.raises(ValueError, match="JSON list of objects"):
        ny._pr_list(data)


def write_prs(tmp_path: Path, prs: list[dict[str, Any]]) -> str:
    return str(write_json(tmp_path / "prs.json", prs))


def test_cli_markdown_with_prs_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = board(tmp_path, [t("QA-01", "review")])
    prs = write_prs(tmp_path, [pr(2, labels=[{"name": "factory:tier-3-human"}])])
    assert ny.main(["--board", str(path), "--prs-json", prs, "--now", NOW]) == 0
    out = capsys.readouterr().out
    assert "# Needs you (2)" in out and "[#2]" in out


def test_cli_json_and_exit_flag(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = board(tmp_path, [t("QA-01", "doing", at="2026-12-10T00:00:00Z")])
    args = ["--board", str(path), "--no-github", "--now", NOW, "--format", "json", "--stale-days", "14"]
    assert ny.main([*args, "--exit-nonzero-if-action-needed"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["action_needed"] is True
    assert data["items"][0] | {"url": ""} == {
        "kind": "stalled",
        "ref": "QA-01",
        "title": "Task QA-01",
        "why": "in progress with no update for 15 days",
        "age_days": 15,
        "stale": True,
        "url": "",
    }
    assert ny.main([*args[:-2], "--stale-days", "30", "--exit-nonzero-if-action-needed"]) == 0
    assert json.loads(capsys.readouterr().out) == {"action_needed": False, "items": [], "notes": []}


def test_cli_nothing_pending(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = board(tmp_path, [t("QA-01", "todo"), t("QA-02", "done")])
    assert ny.main(["--board", str(path), "--no-github", "--exit-nonzero-if-action-needed"]) == 0
    assert capsys.readouterr().out == ny.NOTHING + "\n"


def test_cli_without_board_uses_gh_and_reports_degradation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("KANVAS_BOARD", raising=False)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("factory.needs_you.shutil.which", lambda _: None)
    assert ny.main(["--exit-nonzero-if-action-needed"]) == 0
    out = capsys.readouterr().out
    assert out.startswith(ny.NOTHING)
    assert "> Kanvas: no kanvas.json found" in out
    assert "> GitHub: gh is not installed" in out


def test_cli_finds_the_board_through_kanvas_board(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("KANVAS_BOARD", str(DUMMY / "kanvas.json"))
    monkeypatch.chdir(tmp_path)
    assert ny.main(["--no-github", "--now", NOW]) == 0
    out = capsys.readouterr().out
    assert "FT-01" in out and "DB-01" in out


@pytest.mark.parametrize(
    ("setup", "message"),
    [
        ("bad-board", "error:"),
        ("bad-prs", "JSON list of objects"),
        ("missing-prs", "error:"),
    ],
)
def test_cli_errors_exit_2(tmp_path: Path, capsys: pytest.CaptureFixture[str], setup: str, message: str) -> None:
    path = board(tmp_path, [t("QA-01", "review")])
    prs = write_prs(tmp_path, [])
    if setup == "bad-board":
        path.write_text("{", encoding="utf-8")
    elif setup == "bad-prs":
        Path(prs).write_text('{"number": 1}', encoding="utf-8")
    else:
        prs = str(tmp_path / "missing.json")
    assert ny.main(["--board", str(path), "--prs-json", prs]) == 2
    assert message in capsys.readouterr().err


@pytest.mark.parametrize(
    "args",
    [["--stale-days", "-1"], ["--now", "soon"], ["--no-github", "--prs-json", "x.json"], ["--format", "html"]],
)
def test_cli_rejects_bad_arguments(args: list[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        ny.main(args)
    assert exc.value.code == 2


def test_module_entry_point(tmp_path: Path) -> None:
    path = board(tmp_path, [t("QA-01", "proposed")])
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "factory.needs_you",
            "--board",
            str(path),
            "--no-github",
            "--exit-nonzero-if-action-needed",
        ],
        capture_output=True,
        text=True,
        check=False,
        cwd=Path(ny.__file__).resolve().parents[1],
    )
    assert result.returncode == 1
    assert "QA-01" in result.stdout
