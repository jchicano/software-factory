#!/usr/bin/env python3
"""Prune clean git worktrees whose PRs are closed or merged.

Used by the scheduled T3 workflow ``factory-cleanup`` to clean up worktrees
for closed/merged factory PRs. Safe by design:

- Never touches the main checkout.
- Never removes a dirty worktree (anything ``git status --porcelain`` reports; it is listed
  under ``blocked_dirty`` instead so a person can look at it).
- Keeps worktrees whose branch still has an OPEN PR.
- Skips branches with no PR history and detached worktrees not merged into the base branch.
- Deletes a local branch only when ``git branch -d`` accepts it (already merged).

Usage:
    python3 scripts/prune_closed_worktrees.py [--dry-run] [--json] [--project PATH ...]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_PROJECTS = (
    "/Users/mac/projects/software-factory",
    "/Users/mac/projects/home-dashboard",
    "/Users/mac/projects/lander",
)


@dataclass
class Pruned:
    project: str
    path: str
    branch: str | None
    pr: int | None
    state: str


@dataclass
class Summary:
    pruned: list[Pruned] = field(default_factory=list)
    kept_open: list[dict[str, Any]] = field(default_factory=list)
    blocked_dirty: list[dict[str, Any]] = field(default_factory=list)
    skipped_no_pr: list[dict[str, Any]] = field(default_factory=list)
    failed: list[dict[str, str]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def run(args: list[str], *, cwd: Path | None = None, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    env = None
    if not shutil.which("gh") and Path("/opt/homebrew/bin").is_dir():
        env = {**os.environ, "PATH": "/opt/homebrew/bin:/usr/local/bin:" + os.environ.get("PATH", "")}
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, check=False, timeout=timeout, env=env)


def git(path: Path, *args: str, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    return run(["git", "-C", str(path), *args], timeout=timeout)


def worktrees(project: Path) -> list[dict[str, Any]]:
    result = git(project, "worktree", "list", "--porcelain")
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "git worktree list failed")
    entries: list[dict[str, Any]] = []
    current: dict[str, Any] = {}
    for line in result.stdout.splitlines():
        if not line.strip():
            if current:
                entries.append(current)
                current = {}
            continue
        key, _, value = line.partition(" ")
        if key == "worktree":
            current["path"] = value
        elif key == "branch":
            current["branch"] = value.removeprefix("refs/heads/")
        elif key == "detached":
            current["detached"] = True
    if current:
        entries.append(current)
    return entries


def pr_states(project: Path) -> dict[str, list[dict[str, Any]]]:
    result = run(
        [
            "gh",
            "pr",
            "list",
            "--state",
            "all",
            "--limit",
            "200",
            "--json",
            "number,state,headRefName,mergedAt,closedAt",
        ],
        cwd=project,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "gh pr list failed")
    data = json.loads(result.stdout or "[]")
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in data if isinstance(data, list) else []:
        branch = str(row.get("headRefName") or "")
        if branch:
            grouped.setdefault(branch, []).append(row)
    return grouped


def is_clean(path: Path) -> bool:
    result = git(path, "status", "--porcelain")
    return result.returncode == 0 and not result.stdout.strip()


def prune_one(
    project: Path,
    path: str,
    *,
    branch: str | None,
    pr: int | None,
    state: str,
    dry_run: bool,
    summary: Summary,
) -> None:
    if not dry_run:
        removed = git(project, "worktree", "remove", path)
        if removed.returncode != 0:
            summary.failed.append({"path": path, "error": (removed.stderr or removed.stdout).strip()})
            return
        if branch and state == "MERGED":
            git(project, "branch", "-d", branch)
    summary.pruned.append(Pruned(str(project), path, branch, pr, state))


def classify(
    project: Path,
    entry: dict[str, Any],
    prs: dict[str, list[dict[str, Any]]],
) -> tuple[str, str | None, int | None]:
    path = str(entry.get("path") or "")
    branch = entry.get("branch")
    detached = bool(entry.get("detached")) or not branch
    if detached:
        base = "origin/master" if git(project, "rev-parse", "--verify", "origin/master").returncode == 0 else "master"
        merged = git(Path(path), "merge-base", "--is-ancestor", "HEAD", base)
        return ("merged-detached", None, None) if merged.returncode == 0 else ("no-pr", None, None)
    rows = prs.get(branch or "", [])
    if not rows:
        return ("no-pr", branch, None)
    open_rows = [r for r in rows if str(r.get("state")) == "OPEN"]
    if open_rows:
        return ("open", branch, int(open_rows[0].get("number") or 0) or None)
    merged_rows = [r for r in rows if str(r.get("state")) == "MERGED"]
    closed_rows = [r for r in rows if str(r.get("state")) == "CLOSED"]
    chosen = merged_rows[0] if merged_rows else closed_rows[0] if closed_rows else None
    if chosen is None:
        return ("no-pr", branch, None)
    return (str(chosen.get("state") or "").lower(), branch, int(chosen.get("number") or 0) or None)


def process_project(project: Path, summary: Summary, *, dry_run: bool) -> None:
    if not project.is_dir() or not (project / ".git").exists():
        summary.errors.append(f"{project}: not a git checkout")
        return
    try:
        git(project, "fetch", "--prune", "origin", timeout=60)
        entries = worktrees(project)
        prs = pr_states(project)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as e:
        summary.errors.append(f"{project}: {e}")
        return

    for entry in entries:
        path = str(entry.get("path") or "")
        if not path:
            continue
        resolved = Path(path).resolve()
        if resolved == project or not resolved.exists():
            continue
        kind, branch, pr = classify(project, entry, prs)
        if kind == "open":
            summary.kept_open.append({"project": str(project), "path": path, "branch": branch, "pr": pr})
            continue
        if kind == "no-pr":
            summary.skipped_no_pr.append({"project": str(project), "path": path, "branch": branch})
            continue
        state = "MERGED" if kind == "merged-detached" else kind.upper()
        dirty = not is_clean(resolved)
        if dirty:
            summary.blocked_dirty.append(
                {"project": str(project), "path": path, "branch": branch, "pr": pr, "state": state}
            )
            continue
        prune_one(project, path, branch=branch, pr=pr, state=state, dry_run=dry_run, summary=summary)
        if not dry_run:
            git(project, "worktree", "prune")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--project", action="append", default=None, help="project checkout (repeatable)")
    parser.add_argument("--dry-run", action="store_true", help="report what would be pruned without changing anything")
    parser.add_argument("--json", action="store_true", help="print JSON summary")
    args = parser.parse_args(argv)
    projects = [Path(p).resolve() for p in (args.project or DEFAULT_PROJECTS)]
    summary = Summary()
    for project in projects:
        process_project(project, summary, dry_run=args.dry_run)

    output = asdict(summary)
    output["dry_run"] = args.dry_run
    if args.json:
        print(json.dumps(output, indent=2))
    else:
        print(
            f"pruned: {len(summary.pruned)} kept_open: {len(summary.kept_open)} "
            f"blocked_dirty: {len(summary.blocked_dirty)} skipped_no_pr: {len(summary.skipped_no_pr)}"
        )
        for row in summary.pruned:
            print(f"  pruned {row.path} ({row.branch or 'detached'} PR #{row.pr} {row.state})")
        for issue in summary.errors + [f"{x['path']}: {x['error']}" for x in summary.failed]:
            print(f"  error {issue}")
    return 1 if summary.errors else 0


if __name__ == "__main__":
    sys.exit(main())
