# Working with Kanvas

Kanvas 0.5 stores the plan in `kanvas.json` (format 1) and requires agents to change it through its CLI. States: `proposed -> todo -> doing -> review -> done`. A `todo` task with unfinished dependencies shows as blocked.

| Who | What they can do |
|---|---|
| Agents | Propose, start ready tasks, finish or pause their own tasks, add notes and dependencies |
| You | Approve proposals, change approved tasks, accept (`done`) or send back with feedback, turn on YOLO |

## Contracts on the board
`kanvas_sync propose` turns JSON contracts into proposals through `kanvas.py batch`. The description starts with what you need to decide (goal, deliverable, risk, done criteria) and ends with the `factory-contract` block that agents read.

```bash
python -m factory.kanvas_sync validate                 # kanvas.py check rules + valid contracts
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

## Viewing the board
```bash
python3 .agents/skills/kanvas/kanvas.py serve     # or: kanvas serve, after uv tool install kanvas-board
```
To view it from your phone, the Kanvas guide explains how to open it over Tailscale.
