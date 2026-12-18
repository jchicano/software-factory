---
name: execute-contract
description: Autonomously carry out a task approved on the Kanvas board from its contract, with a failing test first, real evidence, atomic commits, and a stall exit. Use it when a ready task (kanvas_sync ready) needs to be implemented.
---

# Execute a contract

The contract is the only source of truth: if something is not in it, you do not do it. You work on a `factory/<ID>` branch inside your worktree.

## 0. Pick up the task
```bash
.factory/run recover <ID>          # continue an interrupted delivery instead of starting over
.factory/run kanvas_sync ready
.factory/run kanvas_sync contract <ID> -o .factory/work/<ID>/contract.json
.factory/run contract progress .factory/work/<ID>/contract.json -o .factory/work/<ID>/PROGRESS.md
git switch -c factory/<ID>
.factory/run kanvas_sync --as opencode start <ID> --plan "Plan: <2-3 lines>"
.factory/run lessons list          # known failures and their checks
```
If `recover` reports `wait-for-gate`, `finish-task`, `sync-board`, or `done`, follow that step instead of redoing the work; `recover <ID> --apply` performs the safe ones.

At the start of every attempt, and again before each full `make check`:
```bash
.factory/run attempts start <ID>   # exit 3: the task is stopped (stalled or out of budget); stop
.factory/run attempts check <ID>   # exit 3: the time budget is spent; stop
```
If the task has no contract or is ambiguous, do not guess: run `.factory/run kanvas_sync note <ID> "Question: ..."` and stop.

## 1. A contract with PASS/FAIL criteria
The `done_when` entries are your criteria. Every `cmd:` must exit 0; every `check:` needs observable evidence on the real surface (running the CLI, calling the API, opening the UI), not your opinion. Before changing code, run every `cmd:` and record the baseline in `PROGRESS.md`.

## 2. A failing test first
Write the test that demonstrates the requested behavior and check that it **fails for the right reason**. Commit it on its own only if the contract asks for that; otherwise it goes in with the fix.

## 3. The READ -> CHANGE -> RUN -> CLEAN loop
- Small changes. After each one, run the quick checks; when an increment is done, run the full `make check`.
- **Never edit, delete, skip, or weaken the test that judges your change** (no `skip`, no `# type: ignore`, no lowering coverage thresholds). The risk gate detects removed assertions and silencers and raises the tier. If you believe the test is wrong, stop and note it in Kanvas.
- One atomic commit per green increment: `git commit -m "<ID>: <what changes>"`. No co-author trailers.
- Use `rtk` to read long output; for the final verdict on a failure, use `rtk bypass <command>` so you do not miss any detail.

## 4. Recording attempts, stalling, and budget
After each full `make check` of an attempt, record the result. The loop keeps the history on disk, detects a repeated failure by itself, and posts the stop on the Kanvas board, so you never decide this by memory:
```bash
.factory/run attempts record <ID> --status failed --kind tests --message "<first line of the failure>" --log .factory/work/<ID>/check.log
.factory/run attempts record <ID> --status passed
.factory/run attempts record <ID> --status blocked --message "<the decision you need>"
```
Exit code 3 means the task is stopped: STALL (the same failure twice in a row), BUDGET (time or attempts spent), or BLOCKED. The task then shows "waiting for the human" on the board with the reason and the evidence path. **Stop there.** No blind third attempt.

Record every failed attempt in the `PROGRESS.md` table as well. If the contract requires something outside your permissions or outside its scope, record it as `blocked`.

## 5. Wrap up
When every `done_when` passes with evidence, continue with the `verify-and-pr` skill. Do not move the task to review before the PR exists.
