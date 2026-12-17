# Orca: automations and worktrees

Orca runs the factory without you opening terminals: each run of an automation with `--repo` opens its own worktree, so several tasks can move forward in parallel without stepping on each other.

`factory-automations.sh` creates two **disabled** automations:

| Automation | Trigger | What it does |
|---|---|---|
| `factory: discover opportunities` | weekdays 08:00 | Analyzes the repo and proposes up to 5 tasks with contracts in Kanvas. Does not touch code. |
| `factory: execute contracts` | hourly, with a precheck | If `kanvas_sync ready` returns any task, runs one with `execute-contract` and opens a PR with `verify-and-pr`. |

## Why `KANVAS_BOARD`
Each worktree has its own copy of `kanvas.json`. If each agent wrote to its own copy, the board you see in the browser would not know about it. With `KANVAS_BOARD` pointing at the `kanvas.json` in the main checkout, every agent writes to the same live board (the Kanvas CLI uses a lock and atomic writes, so this is safe in parallel).

## Setup
```bash
orca repo list --json                       # copy the repo selector
templates/orca/factory-automations.sh id:<repoId> "$PWD/kanvas.json"
orca automations list --json
orca automations run <automationId> --json  # manual test (skips the precheck)
orca automations edit <automationId> --enabled --json
```

If `--provider opencode` is not available in your version, check with `orca automations create --help`. Automations do not accept permission options as extra arguments: permissions come from `opencode.json`. If an agent gets stuck waiting on an "ask" prompt, you will see it in its Orca terminal.
