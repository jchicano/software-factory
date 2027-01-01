# T3 Code: threads, worktrees, and the reactive watcher

[T3 Code](https://t3.codes/) is an alternative ADE / control plane to Orca. The factory engine stays ADE-agnostic: T3 Code starts isolated git worktree threads on your host and drives the installed OpenCode CLI, while Kanvas, contracts, `make check`, and `factory-gate` stay identical.

## Prerequisites

1. **T3 Code** installed on the host machine (`curl -fsSL https://t3.codes/install.sh | sh` or `npx t3@latest`), with the server running (`t3 serve` or `t3 service install`).
2. **OpenCode 2.0.18+** installed and authenticated (`opencode auth login`), enabled under **Settings -> Providers** in T3 Code.
   - Do not mix OpenCode 1.x and 2.x on the same machine: OpenCode 2 converts the shared database on first run.
   - Run `.factory/run doctor` to check that the installed `opencode --version` matches the project's `opencode.json` (v2).
3. **Full access permission mode** for unattended runs:
   - In T3 Code, OpenCode's **Auto** mode behaves like **Supervised** and pauses for approval.
   - Keep **Full access** enabled for factory threads (**Settings -> Threads -> New threads -> Permissions**).
   - Safety in unattended mode comes from the explicit `deny` rules in `opencode.json` (v2) — no force-push, no push to `main`/`master`, no `gh pr merge`, no `rm -rf`, no edits to `.github/`, `.factory/`, `factory.policy.json`, `opencode.json`, or `kanvas.json`.

## Running a role on demand

`templates/t3/factory-t3-run.sh` drives `t3 thread start` for all three factory roles:

```sh
templates/t3/factory-t3-run.sh "$PWD" execute          # prechecks runnable, picks coder model, chains up to 3 tasks
templates/t3/factory-t3-run.sh "$PWD" discover         # picks planner model, proposes up to 5 contracts
templates/t3/factory-t3-run.sh "$PWD" digest           # runs needs_you; opens a local thread only when action is needed
DRY_RUN=1 templates/t3/factory-t3-run.sh "$PWD" execute
```

- `discover` first runs `kanvas_sync proposal-feedback` and answers or revises every proposed task with unread human comments, then proposes new tasks as usual.
- `execute` and `discover` pass `--worktree <base-branch>` (defaults to the current HEAD branch or `master`). T3 Code creates its worktree on a `t3/...` branch; the `execute-contract` skill creates and pushes `factory/<TASK-ID>` itself.
- `digest` is read-only and omits `--worktree`, so it runs in the project folder and does not create a worktree.
- `--provider` and `--model` are passed together only when `model_routing select` returns a model for the role; otherwise both are omitted so T3 Code uses the OpenCode default model.
- `KANVAS_BOARD` is passed inside the prompt pointing at `$PWD/kanvas.json` in the main checkout, so every worktree writes to the same live board.
- Set `T3_WAIT=1` to pass `--wait` and block until the thread finishes (exit `1` on failure/stop, `2` when waiting for input).

## Native T3 Code workflows (recommended when Workflows is on)

With **Settings -> Labs -> Workflows** enabled, T3 Code can run the factory as durable server workflows with no launchd watcher and no factory threads in the sidebar:

```sh
templates/t3/factory-t3-workflows.sh "$PWD"            # installs ~/.t3/workflows/factory-<project>.ts
t3 workflow list                                       # inspect runs
t3 workflow show <run-id>                              # steps, agent thread id, result
```

Each project gets its own generated file and unique workflow names (`factory-<slug>-execute`, `-discover`, `-digest`, `-cleanup`). The file is a template (`templates/t3/factory-workflows.ts.tmpl`) rendered with the project path, board path, base branch, and the path to `scripts/prune_closed_worktrees.py`:

- `execute` runs **every minute**: a shell step gathers actionable tasks (`kanvas_sync actionable --json`), contractable tasks (`kanvas_sync needs-contract --state proposed,todo --json`), and recoverable `doing` tasks (`recover --all --format json`, steps `continue`, `push`, `open-pr`, `finish-task`) and selects the coder model with `model_routing`. A task still in `todo` is marked `doing` (`kanvas.py start`, without adding a note) before the agent launches, so the board shows it in progress while it runs; it starts a `full-access` agent in a new worktree only when work is ready and no other run of that workflow is active. A 5-minute cooldown skips a task whose previous run ended moments ago. The agent step uses `returns` + `t3_submit_output` and a `quiet` window so a turn that ends while a reviewer subagent or CI is pending does not finish the step early; if the task still needs work after the submission, the workflow continues the same thread up to twice. Nothing ready or already running ends as `skipped` and stays out of run lists. The agent thread is `workflow:<hash>`: visible and steerable from **Workflows**, hidden from the thread sidebar.
- `discover` runs weekdays at **08:00** server local time with the planner model and a worktree.
- `digest` runs weekdays at **18:00**, only when `needs_you --exit-nonzero-if-action-needed` reports something for the human; it runs locally (no worktree).
- `cleanup` runs **every hour**: `scripts/prune_closed_worktrees.py --project <project>` removes clean worktrees whose PR is closed or merged, deletes the merged branch when `git branch -d` accepts it, and reports dirty worktrees and worktrees with open PRs without touching them.

Before switching a project to workflows, remove its old launchd/systemd watcher (for example `launchctl bootout gui/$UID/com.factory.watcher.<project>`) and disable any Orca automations for that project (`orca automations edit <id> --disabled`) so only one orchestrator starts work from the board. Workflows need the T3 server running (install `t3 service` if you want it headless), and the workflow files live in T3 home (`T3_WORKFLOWS_DIR`, `T3CODE_WORKFLOWS`, or `~/.t3/workflows`) rather than in the project repo.

## Reacting to the board (watcher)

Run the watcher next to the main checkout so approvals, YOLO changes, comments on approved work, and tasks returned from review start a T3 Code execution thread immediately, and comments on a `proposed` task start a discovery (planner) thread instead (the planner answers or revises the proposal before you approve it):

```sh
templates/t3/factory-watcher.sh "$PWD"        # foreground, checks every 5 s
templates/t3/factory-watcher.sh "$PWD" once   # one check, for cron
DRY_RUN=1 templates/t3/factory-watcher.sh "$PWD" once
```

Or call the engine directly with `--ade t3` (or `FACTORY_ADE=t3`):

```sh
.factory/run watcher --once --ade t3 --board "$PWD/kanvas.json" --runner "<path-to-software-factory>/templates/t3/factory-t3-run.sh"
```

The `--ade t3` preset runs `discover` for unread comments on proposals and `execute` for approved work. If both change in the same board update, it starts both threads.

Finished factory threads are **settled automatically** so the sidebar stays clean: `templates/t3/factory-t3-settle.sh` settles threads titled `factory: ...` only when they are `completed`, not waiting for input, and not already settled. Running, failed, or waiting threads stay in Active. `factory-watcher.sh` runs a settle sweep after each `once` check and every 30 seconds while watching continuously. To run it by hand:

```sh
templates/t3/factory-t3-settle.sh "$PWD"
DRY_RUN=1 templates/t3/factory-t3-settle.sh "$PWD"
```

Set `FACTORY_T3_AUTOSETTLE=0` to disable automatic settling, or `FACTORY_T3_SETTLE_INTERVAL` to change the sweep interval. A settled thread is still searchable in T3's Settled section, and a new message brings it back to Active.

To keep it running at login, use `templates/t3/com.factory.t3-watcher.plist` (macOS launchd, every 10 seconds) or `templates/t3/factory-t3-watcher.service` (Linux systemd user service). Replace `PROJECT` and `FACTORY_DIR` first, and ask before installing login services.

## Scheduling discovery and the digest

You have two options for scheduled runs (discovery weekdays at 08:00, digest weekdays at 18:00, and an optional hourly `execute` safety net):

1. **T3 Code Scheduled tasks** (**Settings -> Scheduled tasks**): create one task per role targeting your project with the OpenCode provider and the same prompts used in `templates/t3/factory-t3-run.sh`.
2. **Host cron / launchd** calling `factory-t3-run.sh` directly (works on any headless server):

```cron
0 8  * * 1-5  /path/to/software-factory/templates/t3/factory-t3-run.sh /path/to/project discover
0 *  * * *    /path/to/software-factory/templates/t3/factory-t3-run.sh /path/to/project execute
0 18 * * 1-5  /path/to/software-factory/templates/t3/factory-t3-run.sh /path/to/project digest
```

## Optional project actions (`t3.json`)

Copy `templates/t3/t3.json` to a target project's root (never put secrets in it). It sets `defaultThreadEnvMode: "worktree"` and adds one-click scripts in T3 Code's scripts menu for **Factory doctor**, **Needs you digest**, **Kanvas board**, and **Run make check** (validated against `https://t3.codes/schema/t3.json`).

Add a setup script with `runOnWorktreeCreate: true` and `async: false` so a new thread's worktree installs its dependencies before the agent starts (T3 Code supports this natively in `t3.json`):

```json
{
  "name": "Setup worktree",
  "command": "npm ci",
  "icon": "configure",
  "runOnWorktreeCreate": true,
  "async": false
}
```

Use the project's install command: `npm ci` for Node projects and `make venv` for Python projects. `async: false` makes T3 Code hold the agent until the install finishes; without it the agent can run tests against a worktree with no dependencies. T3 Code skips worktree setup scripts for agent-initiated worktrees below **Full access** permission mode, so keep that mode enabled for factory threads.

## Limitations and notes

- T3 Code's **Durable Workflows** (`~/.t3/workflows/*.ts`) are a Labs feature; enable them in **Settings -> Labs -> Workflows** before installing `factory-t3-workflows.sh`. On a server without the desktop app, `t3 workflow` requires the server to be running. The workflow prototype was verified against T3 Code on 2026-12-30 (durable steps, `spawnSync` prechecks, agent steps in worktrees, hidden `workflow:` threads).
- `t3 thread start` flags and `t3.json` fields were verified against the official `pingdotgg/t3code` user documentation and `https://t3.codes/schema/t3.json`.
