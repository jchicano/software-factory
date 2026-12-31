# Orca: automations and worktrees

Orca runs the factory without you opening terminals: each run of an automation with `--repo` opens its own worktree, so several tasks can move forward in parallel without stepping on each other.

Use Orca **or** T3 Code for a project, not both: running Orca automations next to the T3 Code workflows (or the thread watcher) makes two orchestrators start work on the same board. If you switch a project, disable its Orca automations (`orca automations edit <id> --disabled`) or remove them.

`factory-automations.sh` creates three **disabled** automations:

| Automation | Trigger | What it does |
|---|---|---|
| `factory: discover opportunities` | weekdays 08:00 | First answers or revises proposals with unread human comments, then analyzes the repo and proposes up to 5 tasks with contracts in Kanvas. Does not touch code. |
| `factory: execute contracts` | hourly, with a precheck | Runs `recover --all --apply` first, then if `kanvas_sync actionable` has a task or `needs-contract` has one in `proposed`/`todo`, contracts the missing ones (a note signed `factory-planner` when Kanvas does not let agents edit the task) and runs `execute-contract` + `verify-and-pr`, chaining up to 3 ready tasks per run and stopping when one stalls or asks the human. Before each attempt it chooses the role model with `model_routing select`. |
| `factory: needs you digest` | weekdays 18:00, with a precheck | If `needs_you` finds anything waiting on you, posts the digest: proposals to approve (with unread comments), work to review, stalled tasks, tier-3 PRs, and stuck or stale factory PRs. Read-only. |

Schedules versus watcher: `execute contracts` reacts to your board actions through the watcher (approve, comment on approved work, send back, YOLO) and keeps its hourly run as a safety net. Comments on a `proposed` task start the discovery automation so the planner answers or revises the proposal before approval; discovery keeps its weekday cron for proactive proposals, and the digest stays on its weekday cron on purpose (it is an end-of-day summary, and `needs_you --exit-nonzero-if-action-needed` already skips the run when nothing waits on you). Run any of them by hand with `orca automations run <automationId>`.

Model routing: OpenCode's role profiles live in `opencode.json` (`factory-planner`, `factory-coder`, `factory-coder-escalated`, `factory-reviewer`), and `model_routing select` records the intended role model in attempt evidence. Orca project automations launch OpenCode with its default agent and model; to use a role profile interactively, launch OpenCode with `--agent factory-coder` (or configure `default_agent` and `model` in `opencode.json`). Orca only accepts `--model`/`--agent` on bot automations.

The digest is also useful by hand: `.factory/run needs_you` (Markdown), `--format json`, `--stale-days N`, or `--no-github` to skip pull requests. Besides proposals, reviews, and stuck pull requests, it lists open questions, tasks the loop stopped, interrupted deliveries, and pull requests rejected by test integrity. It reads pull requests with `gh` when it is installed and signed in, otherwise from the GitHub API with `GITHUB_TOKEN` or `GH_TOKEN`.

## First run after cloning or starting a project

When you clone software-factory or bootstrap the factory into a new project, an agent starts the
moving parts and asks the human about the rest. It never enables automations, YOLO, or login
services silently.

1. **Serve the board and keep it open.** In each project: `python .agents/skills/kanvas/kanvas.py serve`.
   One Kanvas server holds every board; running `serve` from another project adds its board to the
   server already running (switch with "Open boards" in the board menu).
2. **Create the automations** (they are created disabled):
   `templates/orca/factory-automations.sh id:<repoId> "$PWD/kanvas.json"` (see Setup below).
3. **Ask the human what to enable** with `orca automations list --json`. At minimum, "factory:
   execute contracts" makes the loop react; discovery and the digest are optional.
4. **Enable the chosen ones:** `orca automations edit <automationId> --enabled --json`.
5. **Start the watcher** so the board reacts immediately instead of waiting for the hourly run:
   `FACTORY_ORCA_PLAN_AUTOMATION=<discovery-automation-id> templates/orca/factory-watcher.sh "$PWD" <execution-automation-id>`
   in the background, or the launchd/systemd unit below (fill in the placeholders first). Without
   the discovery id, comments on proposals still show in `needs_you` but no planner runs for them.
6. **Confirm and report:** `orca automations list --json` and `pgrep -fl factory-watcher`. Tell the
   human what is running and what still needs them (proposals to approve, YOLO, the plist).

If any of this is already running, do not duplicate it: attach to the existing Kanvas server, list
the automations, and check the watcher process first.

## Reacting to the board without waiting for the hourly run

The execution automation still runs hourly as a safety net. To react as soon as you act on the
board, run the watcher next to the main checkout, where the live `kanvas.json` is:

```bash
orca automations list --json     # copy the ids of "factory: execute contracts" and "factory: discover opportunities"
templates/orca/factory-watcher.sh "$PWD" <execution-automation-id>        # foreground, checks every 5 s
templates/orca/factory-watcher.sh "$PWD" <execution-automation-id> once  # one check, for cron
DRY_RUN=1 templates/orca/factory-watcher.sh "$PWD" <execution-automation-id> once
```

Set `FACTORY_ORCA_PLAN_AUTOMATION=<discovery-automation-id>` (or pass `--plan-automation` when
calling `.factory/run watcher` directly) so comments on proposals start the planner; the
execution automation still handles approvals and comments on approved work. The watcher starts
the execution automation when a task becomes ready (you approved a proposal, turned YOLO on, a
dependency finished, or you sent a task back from review) or when you add a note to a task in
progress, in review, or stopped, and starts the discovery automation when you comment on a
`proposed` task. Only notes with `"by": "human"` count, so notes written by agents never trigger
a run. It waits until the board has been unchanged for 10 seconds (`--debounce`), leaves at
least 60 seconds between two triggers (`--cooldown`), and remembers the last board it acted on
in `.factory/state/watcher.json`, so the same change never fires twice and a restart does not
replay old changes. The first run only records the board.

To keep it running, use `templates/orca/com.factory.watcher.plist` (macOS launchd, one check
every 10 seconds) or `templates/orca/factory-watcher.service` (systemd user service). Replace
the placeholders in those files first. On Linux the Orca CLI is `orca-ide`.

The execution automation's precheck and prompt use `.factory/run kanvas_sync actionable`, which
lists tasks ready to start and tasks ready to resume because you replied, with your unread
notes. The discovery automation also runs `.factory/run kanvas_sync proposal-feedback`, which
lists proposed tasks with unread human comments for the planner to answer or revise.

## Why `KANVAS_BOARD`
Each worktree has its own copy of `kanvas.json`. If each agent wrote to its own copy, the board you see in the browser would not know about it. With `KANVAS_BOARD` pointing at the `kanvas.json` in the main checkout, every agent writes to the same live board (the Kanvas CLI uses a lock and atomic writes, so this is safe in parallel).

## Setup
```bash
orca repo list --json                       # copy the repo selector
templates/orca/factory-automations.sh id:<repoId> "$PWD/kanvas.json"
orca automations list --json
orca automations run <automationId> --json  # manual test (skips the precheck)
orca automations edit <automationId> --enabled --json   # repeat per automation you want
```

If `--provider opencode` is not available in your version, check with `orca automations create --help`. Automations do not accept permission options as extra arguments: permissions come from `opencode.json`. If an agent gets stuck waiting on an "ask" prompt, you will see it in its Orca terminal.
