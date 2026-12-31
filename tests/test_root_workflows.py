"""Committed root workflows must only call engine entry points present in a clean checkout.

The source repository does not commit `.factory/` (only `.factory/lessons.md`), while connected
projects receive a committed `.factory/` from bootstrap. A root workflow that invokes
`.factory/run` or `.factory/sync-kanvas` exits 127 in a clean checkout; it must call the tracked
`python -m factory.*` modules instead. Regression test for QA-01.
"""

from __future__ import annotations

import re
import subprocess

from support import ROOT

WORKFLOWS = ROOT / ".github" / "workflows"
UNTRACKED_FACTORY = re.compile(r"(?<![\w-])\.factory/[\w./-]+")
PYTHON_MODULE = re.compile(r"python[0-9.]*\s+-m\s+factory\.([A-Za-z_][A-Za-z0-9_]*)")


def tracked(path: str) -> bool:
    result = subprocess.run(
        ["git", "ls-files", "--error-unmatch", path],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode == 0


def code_lines() -> list[tuple[str, int, str]]:
    lines: list[tuple[str, int, str]] = []
    for path in sorted(WORKFLOWS.glob("*.y*ml")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if line.lstrip().startswith("#"):
                continue
            lines.append((path.name, number, line))
    return lines


def test_root_workflows_do_not_invoke_uncommitted_factory_entry_points() -> None:
    lines = code_lines()
    assert lines
    bad = [
        (name, number, match.group(0))
        for name, number, line in lines
        if (match := UNTRACKED_FACTORY.search(line)) is not None
    ]
    assert not bad, f"root workflows invoke .factory paths that are not committed here: {bad}"


def test_root_workflows_only_call_tracked_factory_modules() -> None:
    modules = sorted({match.group(1) for _, _, line in code_lines() for match in PYTHON_MODULE.finditer(line)})
    assert modules
    missing = [module for module in modules if not tracked(f"factory/{module}.py")]
    assert not missing, f"root workflows call untracked factory modules: {missing}"
