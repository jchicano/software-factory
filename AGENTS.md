# software-factory: map for agents

A short map; the details live in `docs/`. Read only what your task needs.

| You need to | Read |
|---|---|
| Understand the pieces and the loop | `docs/architecture.md` |
| Write or validate a task contract | `docs/task-contract.md` |
| Know what merges on its own | `docs/merge-policy.md` |
| Set up OpenCode, RTK, and Open Code Review | `docs/opencode-setup.md` |
| Work with the board | `docs/kanvas-workflow.md` |

## First run after cloning
Start the moving parts and be explicit about it:
- Serve the board and keep it running: in a project, `python3 .agents/skills/kanvas/kanvas.py serve` (one Kanvas server holds every board; `serve -b <kanvas.json>` adds another project's board).
- Set up the ADE automations and reactive watcher (Orca in `templates/orca/README.md`, or T3 Code in `templates/t3/README.md`), then ask the human what to enable.
- Ask before enabling automations, turning on YOLO, or installing something at login. Never leave them running silently.

## Code
- `factory/`: engine in Python 3.10+ using only the standard library (it is vendored into target projects). No runtime dependencies.
- `skills/` and `templates/`: what `factory.bootstrap` copies into each project.
- `examples/dummy-service/`: pilot with the factory installed. If you change `factory/`, `skills/`, or `templates/github-workflows/`, run `python -m factory.bootstrap examples/dummy-service --update`.

## Rules
- `make check` must be green before any commit (lint, format, strict mypy, architecture, tests with coverage >= 90%, and smoke).
- Every fixed bug comes with a regression test. Never weaken tests to make them pass.
- Commits only as `jchicano`, with no co-author trailers.
- The default branch is `master`.
