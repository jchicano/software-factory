# software-factory

A personal, autonomous software factory: it understands one or more projects, proposes changes, and carries them out. You do not write prompts. You supervise from a panel: the Kanvas board, the needs-you digest, and your ADE (Orca or T3 Code). A reactive watcher, or native T3 Code workflows where enabled, starts the work from the board.

## The two parts

1. **This repo**: the reusable machinery. A deterministic engine (`factory/`), agent skills (`skills/`), templates (`templates/`), and a pilot project (`examples/dummy-service/`).
2. **Each target project**: gets the factory through `factory.bootstrap` and keeps its own `kanvas.json`, risk policy, and CI.

| Layer | Tool | Role |
|---|---|---|
| Governance | [Kanvas](https://github.com/XMihura/Kanvas) | `kanvas.json` + CLI + dependency graph in the browser. You approve proposals, review finished work, and use YOLO to release whole chains. |
| Orchestration | [Orca](https://orca.dev/) or [T3 Code](https://t3.codes/) | Scheduled runs and isolated worktrees (ADE-agnostic engine). |
| Execution | [OpenCode](https://opencode.ai/) + [RTK](https://github.com/rtk-ai/rtk) | The agent works under strict permissions; RTK compresses command output. |
| Quality | Deterministic CI + [Open Code Review](https://github.com/alibaba/open-code-review) | `make check` replaces your manual review; OCR provides the second opinion. |
| Merge | `factory-gate` | Decides based on how hard the change is to undo. |

## The loop

```mermaid
flowchart LR
    D[Discovery:<br/>discover-opportunities] -- proposals with contracts --> K[(Kanvas board)]
    H((You)) -- approve / YOLO --> K
    K -- ready tasks --> O[Orca worktree:<br/>OpenCode + RTK]
    O -- execute-contract --> V[verify-and-pr]
    V -- PR + evidence --> C[Deterministic CI<br/>+ Open Code Review]
    C --> G{Risk Gate}
    G -- tier-1 / tier-2 --> M[Auto-merge]
    G -- tier-3 --> S[Human sign-off]
```

1. **Discover**: an agent scans the repo and proposes tasks on the Kanvas board, each with a contract (`goal`, `inputs`, `output`, `constraints`, `done_when`, `reversibility_tier`).
2. **Approve**: you approve tasks on the board, or turn on YOLO for the last task of a chain so everything before it moves forward without stopping for you.
3. **Execute**: Orca starts OpenCode in an isolated worktree. The agent writes a failing test first, iterates on real evidence, never touches the test that judges its change, and stops if the same failure happens twice.
4. **Verify**: unfiltered `make check` (`rtk bypass`), `risk_gate`, a second opinion from `ocr`, and a PR with evidence.
5. **Merge**: `factory-gate` labels the PR and enables auto-merge for tier-1 and tier-2 (if OCR finds nothing serious). Tier-3 waits for your sign-off.
6. **Close the loop**: when a `factory/<TASK-ID>` PR is merged, the gate marks the task done in `kanvas.json` with a `[skip ci]` commit, so the board always matches what shipped. `.factory/run needs_you` tells you, in one digest, everything that is waiting on you.
7. **Stops come back to the panel**: a stall, an exhausted budget, a blocked task, a failed criterion review, a crash that left a delivery half done, or a test-integrity rejection is posted on the task as a Kanvas question, with a short reason and the evidence path. The digest lists it. Your reply on the board unblocks the task, and the watcher starts the execution automation. A comment on a proposal starts the planner to answer or revise it before you approve. Details are in `docs/loop.md`.

Every correction you give an agent should end up as a deterministic check (a test, a `factory.policy.json` rule, or an architecture rule), not as another line of prose.

## Human governance with Kanvas

Kanvas is where you steer the factory. Agents post proposals, pick up ready tasks, and report back on the board; you approve, release, and review there, and never have to prompt or chase an agent.

![Kanvas dependency graph for the dummy-service pilot: Quality, Features, and Data lanes with dependency arrows, done, ready, blocked, and proposed tasks, and a YOLO badge on QA-03](docs/assets/kanvas-graph.png)

*Dependency graph of the pilot (`examples/dummy-service`). Each lane is a group of tasks, and arrows point from a task to the ones that depend on it. QA-01 is done, so QA-02 is ready (To do). QA-03 is blocked by QA-02 and carries the YOLO badge: once it finishes, the chain stops for your review. FT-01 and DB-01 are proposals (dashed outline) waiting for your approval, and FT-02 stays blocked until FT-01 is approved and done.*

![Kanvas board view for the dummy-service pilot, with columns for Proposed, Blocked, To do, Doing, Review, and Done](docs/assets/kanvas-board.png)

*Board view of the same tasks, grouped by state. **Proposed** holds the tasks waiting for your approval, with an **Approve all** shortcut. **Review** is where finished work that needs your decision ends up: the YOLO milestone task and anything you should check before accepting it.*

![Kanvas board view of the pilot after the loop stopped QA-02: the Doing column shows QA-02 with a Waiting for you badge and the stall reason](docs/assets/kanvas-waiting.png)

*The same pilot, captured from a copy of its board after the loop stopped QA-02. The agent asked a question on the task, so the board marks it **Waiting for you** and shows the start of the short reason (here, a stall). Opening the task shows the full reason and the evidence path. The bell in the header counts the agents waiting for your reply. Your answer on the board unblocks the task; you do not need to prompt anyone.*

![Kanvas dependency graph of the same waiting state: QA-02 in progress with the Waiting for you badge](docs/assets/kanvas-waiting-graph.png)

*Dependency graph of that waiting state. Proposals, the YOLO chain, and the stopped task are visible together, which is the view you use to decide what needs you.*

You step in only when it matters:

- **Proposals**: approve or reject what discovery suggests.
- **YOLO and milestones**: YOLO lets a chain run unattended until its milestone task, which then waits for you in Review.
- **Tier-3 work**: irreversible changes always wait for your sign-off, both on the PR and on the board.

See `docs/kanvas-workflow.md` for the board states and CLI commands.

## Reversibility tiers

The gate decides by how hard a change is to undo. The full rules are in `docs/merge-policy.md`.

| Tier | Typical changes | What happens |
|---|---|---|
| `tier-1-auto` | Docs, tests, small local changes | Auto-merge once the deterministic CI is green |
| `tier-2-review` | Production code, shared helpers, dependencies | Auto-merge once CI is green and Open Code Review reports no high or critical findings |
| `tier-3-human` | Migrations, auth, security, secrets, CI, the factory itself | Never merges on its own; waits for your sign-off |

## Quick commands

| Command | What it does |
|---|---|
| `python -m factory.bootstrap ../my-project --name "My project" --kanvas` | Installs the factory (engine, skills, templates, board) into a project |
| `make check` | Runs the full deterministic gate: lint, format, strict mypy, architecture rules, tests with coverage, and smoke |
| `python3 .agents/skills/kanvas/kanvas.py serve` | Opens the Kanvas board of a project in the browser (run it inside the project) |
| `.factory/run needs_you` | Prints the digest of everything that waits on you |
| `.factory/run doctor` | Prints a short readiness report for the panel |
| `.factory/run attempts report [--format json]` | Summarises recorded attempts by outcome, stop reason, model, and task tier (read-only) |

## Quickstart

1. **Install.** `python -m factory.bootstrap ../my-project --name "My project" --kanvas`. The project gets the engine under `.factory/`, the skills, `factory.policy.json`, the Kanvas board, and the `factory-*` workflows.
2. **Choose models.** Optionally add a `models` section to `factory.policy.json` (planner, coder, escalated coder, reviewer), then run `.factory/run model_routing validate` and `.factory/run model_routing sync-opencode`. `bootstrap --update` runs the same sync on an existing `opencode.json`. See [docs/opencode-setup.md](docs/opencode-setup.md).
3. **Automate (choose Orca or T3 Code).** For Orca, create the automations with `templates/orca/factory-automations.sh` and run `templates/orca/factory-watcher.sh` ([templates/orca/README.md](templates/orca/README.md)). For T3 Code, the recommended path with **Settings -> Labs -> Workflows** enabled is `templates/t3/factory-t3-workflows.sh "$PWD"` ([templates/t3/README.md](templates/t3/README.md)): native durable workflows run execute every minute and discover/digest on weekdays, without launchd watchers or factory threads in the sidebar. The thread-based alternative is `templates/t3/factory-t3-run.sh`, `templates/t3/factory-watcher.sh`, and optional `templates/t3/t3.json`. Either way, work starts from the board without you writing a prompt, and a comment on a proposal starts the planner to answer it.
4. **Check readiness.** `.factory/run doctor` reports the engine, the board, the lessons file, the workflows, and the tasks the loop stopped. `needs_you` adds a `Doctor:` note when the engine, the board, or the lessons file is broken.

## Continuous integration

This repository's `ci` workflow runs `factory` (Python 3.10 and 3.13, `make check`), `test-integrity` on pull requests, and `standalone pilot`.

A target project gets two workflows:

- `factory-ci.yml`: the `check` job and the `test-integrity` job. Test integrity is its own check, so a rejection is visible by name and `needs_you` can list it.
- `factory-gate.yml`: classification by tier, the second opinion, auto-merge or the direct-merge fallback, `human-signature` for tier-3, and `sync-kanvas`, which marks the task done after a merge.

## Documentation

- [Architecture](docs/architecture.md)
- [Working with Kanvas](docs/kanvas-workflow.md)
- [The task loop](docs/loop.md)
- [Merge policy](docs/merge-policy.md)
- [OpenCode, RTK, and Open Code Review](docs/opencode-setup.md)
- [Task contract](docs/task-contract.md)
- [Decisions](docs/DECISIONS.md)
- [Orca automations and the watcher](templates/orca/README.md)
- [T3 Code threads, scheduling, and the watcher](templates/t3/README.md)

## Layout

```text
factory/                 engine (Python 3.10+, standard library only)
  contract.py            validates task contracts and generates PROGRESS.md
  risk_gate.py           classifies a diff as tier-1/2/3 with explicit reasons
  kanvas_sync.py         reads/validates kanvas.json, writes through the official Kanvas CLI, marks merged tasks done, lists actionable work
  needs_you.py           digest of what waits on you: proposals, reviews, questions, stopped tasks, stuck or stale factory PRs
  loop_common.py         shared helpers for the task loop
  attempts.py            attempts, stall detection, time budget, per-run evidence, and outcome reports
  lessons.py             curated lessons captured from repeated failures
  recover.py             crash recovery and idempotent delivery through pull requests
  review_check.py        criterion-by-criterion review verdict, fail-closed
  judge_check.py         tests a PR touches must be able to fail, and must not be weakened
  doctor.py              readiness report for the panel
  feedback.py            tasks ready to start or resume after your reply, with your unread notes
  watcher.py             starts the execution automation (or the planner for comments on proposals) when you act on the board
  model_routing.py       chooses the model and OpenCode profile for each role, and escalates the coder
  architecture.py        layers and forbidden imports as a CI check
  ocr_gate.py            Open Code Review verdict (SARIF) for tier-2
  bootstrap.py           installs the factory into a project
skills/                  discover-opportunities, execute-contract, verify-and-pr
templates/
  project/               AGENTS.md, factory.policy.json, .factory/run launcher, .factory/sync-kanvas
  opencode/              opencode.json (strict permissions + reviewer subagent) and setup.sh (RTK + OCR)
  orca/                  scheduled automations and the reactive watcher (Orca)
  t3/                    native T3 workflows, thread runner, reactive watcher, and t3.json (T3 Code)
  github-workflows/      factory-ci.yml and factory-gate.yml
examples/dummy-service/  pilot: an order service with the factory already installed
docs/                    architecture, contract, merge policy, OpenCode, Kanvas, loop, decisions, and screenshots
```

The default branch of this repo is `master`. Target projects may use `master` or `main`; the OpenCode permissions deny pushes to both.

## Development

```bash
make venv     # .venv with pytest, ruff, and mypy
make check    # lint + format + strict mypy + architecture + tests (coverage >= 90%) + smoke
```

## Try the pilot on your Mac

Requirements: Python 3.10+, git, [uv](https://docs.astral.sh/uv/), Node.js, OpenCode, RTK, and Orca.

```bash
# 1. The pilot as its own repo
cp -R examples/dummy-service ~/code/dummy-service && cd ~/code/dummy-service
git init -b master && git add -A && git commit -m "Initial pilot"
python3 -m venv .venv && .venv/bin/pip install pytest pytest-cov ruff mypy
make check PY=.venv/bin/python

# 2. The board
python3 .agents/skills/kanvas/kanvas.py serve      # QA-02 ready, QA-03 under YOLO, FT-01 and DB-01 awaiting approval

# 3. OpenCode + RTK + Open Code Review (once per project)
sh <path-to-software-factory>/templates/opencode/setup.sh
ocr config provider && ocr config model            # or use /ocr-delegate-review with OpenCode's model

# 4. See the loop without writing a prompt
# QA-02 is already ready. Start the execution automation from Orca.
# To inspect what it would pick up:
.factory/run kanvas_sync actionable

# 5. Automate it with Orca (creates the automations disabled)
sh <path-to-software-factory>/templates/orca/factory-automations.sh <repo-selector> "$PWD/kanvas.json"
```

What you should see: QA-02 moves to `doing` and, when finished, straight to `done` (YOLO); QA-03 unblocks and, once finished, waits in `review` for you. To try the gate on GitHub, push the pilot to a private repo and follow `docs/merge-policy.md`.

## Plug in a real project

```bash
python -m factory.bootstrap ../my-project --name "My project" --kanvas
```

Then: define `make check` in the project (the deterministic gate), adjust `factory.policy.json` (sensitive paths and, if relevant, the `architecture` key), enable auto-merge and branch protection on GitHub, and add the OCR secrets. `--update` refreshes the engine, skills, and `factory-*` workflows without touching anything you customized (`AGENTS.md`, `factory.policy.json`, `kanvas.json`). It leaves `opencode.json` alone except for copying the models from the policy into the factory agent profiles; `--check` lets CI detect an outdated copy. Customize behavior through the policy and `make check`, not by editing the `factory-*` workflows, which `--update` overwrites.
