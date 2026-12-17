# Orca: automations and worktrees

Orca runs the factory without you opening terminals: each run of an automation with `--repo` opens its own worktree, so several tasks can move forward in parallel without stepping on each other.

`factory-automations.sh` creates three **disabled** automations:

| Automation | Trigger | What it does |
|---|---|---|
| `factory: discover opportunities` | weekdays 08:00 | Analyzes the repo and proposes up to 5 tasks with contracts in Kanvas. Does not touch code. |
| `factory: execute contracts` | hourly, with a precheck | If `kanvas_sync ready` returns any task, runs one with `execute-contract` and opens a PR with `verify-and-pr`. |
| `factory: needs you digest` | weekdays 18:00, with a precheck | If `needs_you` finds anything waiting on you, posts the digest: proposals to approve, work to review, stalled tasks, tier-3 PRs, and stuck or stale factory PRs. Read-only. |

The digest is also useful by hand: `.factory/run needs_you` (Markdown), `--format json`, `--stale-days N`, or `--no-github` to skip pull requests. It reads pull requests with `gh`; if `gh` is missing or not signed in, it says so and still reports the board.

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
