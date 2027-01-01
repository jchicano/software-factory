# Working with Kanvas

Kanvas 0.5 stores the plan in `kanvas.json` (format 1) and requires agents to change it through its CLI. States: `proposed -> todo -> doing -> review -> done`. A `todo` task with unfinished dependencies shows as blocked.

| Who | What they can do |
|---|---|
| Agents | Propose, start ready tasks, finish or pause their own tasks, add notes and dependencies |
| You | Approve proposals, change approved tasks, accept (`done`) or send back with feedback, turn on YOLO |
| The gate | Mark a task `done` when its `factory/<TASK-ID>` pull request is merged |

## Contracts on the board
`kanvas_sync propose` turns JSON contracts into proposals through `kanvas.py batch`. The description starts with what you need to decide (goal, deliverable, risk, done criteria) and ends with the `factory-contract` block that agents read.

Tasks you create yourself in the panel start **without** a contract, and the factory does not run them: `kanvas_sync actionable` leaves them out, and `needs_you` lists the approved ones under "Tasks waiting for a contract". The execution automation contracts them before running them: it derives the contract from the description and writes it where Kanvas lets agents write: `edit` on a proposal, or a note signed `factory-planner` on an approved task (the newest contract wins; the description always has priority). If the description is too vague for done criteria, it asks on the board instead of guessing.

```bash
python -m factory.kanvas_sync validate                 # kanvas.py check rules + valid contracts
python -m factory.kanvas_sync needs-contract [--json]  # tasks without a factory-contract block
python -m factory.kanvas_sync ready [--json]           # same as kanvas.py ready, with tier and YOLO
python -m factory.kanvas_sync contract QA-02 -o c.json
python -m factory.kanvas_sync --as opencode propose c1.json c2.json --group Quality --prefix QA
python -m factory.kanvas_sync --as opencode start QA-02 --plan "Plan: ..."
python -m factory.kanvas_sync --as opencode finish QA-02 --summary-file summary.md
python -m factory.kanvas_sync --as opencode note QA-02 "Blocked: ..."
```
In a target project, use `.factory/run kanvas_sync ...` instead. The read-side logic (blocking, cycles, YOLO coverage) mirrors `kanvas.py` 0.5.0, and the tests compare it against the real Kanvas; writes always go through its CLI.

## YOLO
You turn on YOLO for a task on the board. It covers that task and everything it depends on upstream: proposals in the chain become approved, each covered task goes straight to `done` when finished, and the YOLO task itself reaches `review` so you can check the result of the whole chain. "YOLO stops here" does the same but stops before that task.

In the pilot, QA-03 has YOLO: QA-02 runs and closes on its own, and QA-03 comes back to you for review.

## One board for many worktrees
Each Orca worktree has its own copy of `kanvas.json`. Export `KANVAS_BOARD=/absolute/path/to/main-checkout/kanvas.json` in the automations so every agent writes to the board you see in the browser. The Kanvas CLI uses a lock and atomic writes, so this is safe in parallel. Commit `kanvas.json` from the main checkout whenever you want to record the plan's history.

## Merged pull requests close their tasks
A pull request from a `factory/<TASK-ID>` branch (or titled `<TASK-ID>: ...`) is the delivery of that task. When it is merged, `factory-gate` runs `.factory/sync-kanvas`, which calls `.factory/run kanvas_sync mark-merged --branch factory/<TASK-ID> --pr <n> --sha <merge commit>`. That moves the task to `done` through the project's own Kanvas code (same lock and serialization as the CLI), adds the note "Merged via PR #<n> (<short sha>)." and pushes `chore(kanvas): mark <TASK-ID> done after PR #<n> [skip ci]` to the default branch.

The merge is the decision: for tier-1 and tier-2 the gate made it under your policy, and for tier-3 you made it yourself. Unknown tasks, tasks already `done`, branches that do not name a task, and projects without `kanvas.json` are skipped, so running it twice changes nothing.

## What needs you
`.factory/run needs_you` prints one digest: proposals to approve (including any unread comments waiting for the planner), finished work in `review`, tasks in `doing` with no update for `--stale-days` (default 3, judged from the task's latest timestamp: creation, start, or note), tier-3 PRs, and tier-2 or other factory PRs that are stuck (blocked, failing, conflicting) or stale. It also lists tasks whose agent asked you a question, and tasks the loop stopped (stalled, out of budget, blocked, or needing replan after a second human correction), with the reason and the evidence path (see `loop.md`). With `--exit-nonzero-if-action-needed` it exits 1 when there is something to do, which is how the Orca digest automation decides whether to run.

## Viewing the board
```bash
python3 .agents/skills/kanvas/kanvas.py serve     # or: kanvas serve, after uv tool install kanvas-board
```
To view it from your phone, the Kanvas guide explains how to open it over Tailscale.

## Reacting to your actions

The watcher (`docs/loop.md`, `templates/orca/README.md`) starts the execution automation when you approve, comment on approved work, or send back a task, and starts the planner when you comment on a `proposed` task so it can answer or revise the proposal before approval. A comment on a stopped task unblocks it, and the needs-you digest then shows it as answered by you and waiting for the agent to resume, not as waiting for you.

A human correction — sending a task back from review or adding a correction note — is counted separately from machine failures (`docs/loop.md`). After the first correction, `kanvas_sync actionable` marks the task `needs_check`; the agent must turn the correction into a deterministic check and record it with `attempts record --check` before its passing attempt is accepted. The second correction stops the task with `REWORK` and posts the choices (add a check, split or rewrite the contract, change the approach or model, or abandon); the task stays parked until you reply with the decision or run `.factory/run attempts replan <ID>`. This keeps a review loop from turning into correcting the same agent over and over.
