"""Install the factory into a target project.

Creates in the project (without overwriting anything that exists, unless `--force`):

- `AGENTS.md`: short map for agents (if it already exists, prints the lines to add).
- `factory.policy.json`: risk gate and architecture rules.
- `kanvas.json`: empty board (Kanvas format 1).
- `opencode.json`: strict OpenCode permissions + Open Code Review plugin.
- `.agents/skills/<skill>/SKILL.md`: factory skills (OpenCode reads them from there).
- `.factory/`: copy of the engine (`.factory/run <module>`), standard library only.
- `.github/workflows/factory-ci.yml` and `factory-gate.yml`: managed like the engine, so `--update`
  propagates CI and gate fixes to connected projects and `--check` reports an outdated copy.

    python -m factory.bootstrap ../my-project --name "My project"
    python -m factory.bootstrap ../my-project --update   # refresh the engine and skills
    python -m factory.bootstrap ../my-project --check    # exit 1 if the copy is outdated
    python -m factory.bootstrap ../my-project --kanvas   # also run `kanvas init`
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

FACTORY_ROOT = Path(__file__).resolve().parents[1]
ENGINE_MODULES = (
    "__init__.py",
    "py.typed",
    "contract.py",
    "risk_gate.py",
    "kanvas_sync.py",
    "architecture.py",
    "ocr_gate.py",
    "needs_you.py",
    "loop_common.py",
    "attempts.py",
    "lessons.py",
    "recover.py",
    "review_check.py",
    "judge_check.py",
    "doctor.py",
    "feedback.py",
    "watcher.py",
    "model_routing.py",
)
SKILLS = ("discover-opportunities", "execute-contract", "correct", "verify-and-pr")
WORKFLOWS = ("factory-ci.yml", "factory-gate.yml")
KANVAS_LINE = "Plan and track work on the Kanvas board; follow .agents/skills/kanvas/SKILL.md."
FACTORY_LINE = (
    "Software factory: tasks run as contracts; follow .agents/skills/execute-contract/SKILL.md and factory.policy.json."
)


@dataclass(frozen=True)
class Planned:
    target: str  # path relative to the project
    content: bytes
    managed: bool  # True: maintained by the factory (--update/--check); False: seed the project adapts
    executable: bool = False


def _read(rel: str) -> bytes:
    return (FACTORY_ROOT / rel).read_bytes()


def plan_files(project_name: str) -> list[Planned]:
    agents = _read("templates/project/AGENTS.md").decode("utf-8").replace("{{PROJECT}}", project_name)
    board = {"kanvas": 1, "title": project_name, "groups": [], "tasks": []}
    files = [
        Planned("AGENTS.md", agents.encode("utf-8"), managed=False),
        Planned("factory.policy.json", _read("templates/project/factory.policy.json"), managed=False),
        Planned("kanvas.json", (json.dumps(board, ensure_ascii=False, indent=2) + "\n").encode("utf-8"), managed=False),
        Planned("opencode.json", _read("templates/opencode/opencode.json"), managed=False),
        Planned(".factory/run", _read("templates/project/run"), managed=True, executable=True),
        Planned(".factory/sync-kanvas", _read("templates/project/sync-kanvas"), managed=True, executable=True),
        Planned(".factory/.gitignore", b"work/\nstate/\nruns/\n__pycache__/\n", managed=True),
        Planned(".factory/lessons.md", _read("templates/project/lessons.md"), managed=False),
        Planned("docs/VERIFY.md", _read("templates/project/docs/VERIFY.md"), managed=False),
    ]
    files += [
        Planned(f"docs/{name}", _read(f"templates/project/docs/{name}"), managed=False)
        for name in ("PRODUCT.md", "DESIGN.md", "SECURITY.md")
    ]
    files += [Planned(f".factory/factory/{m}", _read(f"factory/{m}"), managed=True) for m in ENGINE_MODULES]
    files += [Planned(f".agents/skills/{s}/SKILL.md", _read(f"skills/{s}/SKILL.md"), managed=True) for s in SKILLS]
    files += [
        Planned(f".github/workflows/{wf}", _read(f"templates/github-workflows/{wf}"), managed=True) for wf in WORKFLOWS
    ]
    return files


def drift(project: Path, files: Sequence[Planned]) -> list[str]:
    """Managed files that are missing or differ from the factory."""
    out = []
    for f in files:
        path = project / f.target
        if f.managed and (not path.is_file() or path.read_bytes() != f.content):
            out.append(f.target)
    return out


def apply(project: Path, files: Sequence[Planned], *, force: bool, update: bool, dry_run: bool) -> list[str]:
    report = []
    for f in files:
        path = project / f.target
        exists = path.exists()
        same = exists and path.is_file() and path.read_bytes() == f.content
        if same:
            report.append(f"same      {f.target}")
            continue
        if exists and not (force or (update and f.managed)):
            report.append(f"kept      {f.target}")
            continue
        report.append(f"{'update' if exists else 'create':9} {f.target}")
        if dry_run:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(f.content)
        if f.executable:
            path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return report


def agents_md_hint(project: Path) -> str | None:
    """If the project already had its own AGENTS.md, the lines it lacks to point to the factory."""
    path = project / "AGENTS.md"
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    missing = [line for line in (KANVAS_LINE, FACTORY_LINE) if line not in text]
    return "\n".join(missing) or None


def kanvas_init(project: Path) -> str:
    env = os.environ.get("KANVAS_CMD")
    if env:
        cmd = env.split()
    elif shutil.which("kanvas"):
        cmd = ["kanvas"]
    elif shutil.which("uvx"):
        cmd = ["uvx", "kanvas-board"]
    else:
        raise RuntimeError("cannot find `kanvas` or `uvx`: install uv and run `uvx kanvas-board init`")
    result = subprocess.run([*cmd, "init", str(project)], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"kanvas init failed: {(result.stderr or result.stdout).strip()}")
    return result.stdout.strip()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="factory.bootstrap", description=__doc__.split("\n")[0])
    parser.add_argument("project", type=Path)
    parser.add_argument("--name", help="project name (defaults to the folder name)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--force", action="store_true", help="also overwrite seed files")
    mode.add_argument("--update", action="store_true", help="refresh only the managed engine, skills, and workflows")
    mode.add_argument("--check", action="store_true", help="exit 1 if the engine, skills, or workflows are outdated")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--kanvas", action="store_true", help="run kanvas init to install its skill and CLI")
    args = parser.parse_args(argv)

    project = args.project.resolve()
    if not project.is_dir():
        print(f"error: directory {project} does not exist", file=sys.stderr)
        return 2
    files = plan_files(args.name or project.name)
    if args.check:
        stale = drift(project, files)
        for target in stale:
            print(f"outdated  {target}")
        if stale:
            print("run: python -m factory.bootstrap <project> --update")
        else:
            print("OK: engine, skills, and workflows are up to date")
        return 1 if stale else 0

    had_agents = (project / "AGENTS.md").is_file()
    for line in apply(project, files, force=args.force, update=args.update, dry_run=args.dry_run):
        print(line)
    opencode = project / "opencode.json"
    if opencode.is_file() and not args.dry_run:
        # opencode.json is the project's own file: only the factory agent profiles' models are synced.
        try:
            from factory.model_routing import sync_opencode

            _, changes = sync_opencode(project, opencode, None, check=False)
            for change in changes:
                print(f"opencode  {change}")
        except Exception as e:  # a broken config must not break the bootstrap
            print(f"opencode  not synced: {e}")
    hint = agents_md_hint(project) if had_agents and not args.force else None
    if hint:
        print("\nYour AGENTS.md already existed; add these lines:\n" + hint)
    if args.kanvas and not args.dry_run:
        try:
            print(kanvas_init(project))
        except RuntimeError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
