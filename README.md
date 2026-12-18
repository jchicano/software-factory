# software-factory

A personal, autonomous software factory: it understands one or more projects, proposes changes, and carries them out. You steer at a high level (approve, review, sign off on irreversible work) and stop prompting agents or chasing after them.

## The two parts

1. **This repo**: the reusable machinery. A deterministic engine (`factory/`), agent skills (`skills/`), templates (`templates/`), and a pilot project (`examples/dummy-service/`).
2. **Each target project**: gets the factory through `factory.bootstrap` and keeps its own `kanvas.json`, risk policy, and CI.

| Layer | Tool | Role |
|---|---|---|
| Governance | [Kanvas](https://github.com/XMihura/Kanvas) | `kanvas.json` + CLI + dependency graph in the browser. You approve proposals, review finished work, and use YOLO to release whole chains. |
| Orchestration | [Orca](https://orca.dev/) | Scheduled automations; each run gets its own worktree. |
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

Every correction you give an agent should end up as a deterministic check (a test, a `factory.policy.json` rule, or an architecture rule), not as another line of prose.

## Human governance with Kanvas

Kanvas is where you steer the factory. Agents post proposals, pick up ready tasks, and report back on the board; you approve, release, and review there, and never have to prompt or chase an agent.

![Kanvas dependency graph for the dummy-service pilot: Quality, Features, and Data lanes with dependency arrows, done, ready, blocked, and proposed tasks, and a YOLO badge on QA-03](docs/assets/kanvas-graph.png)

*Dependency graph of the pilot (`examples/dummy-service`). Each lane is a group of tasks, and arrows point from a task to the ones that depend on it. QA-01 is done, so QA-02 is ready (To do). QA-03 is blocked by QA-02 and carries the YOLO badge: once it finishes, the chain stops for your review. FT-01 and DB-01 are proposals (dashed outline) waiting for your approval, and FT-02 stays blocked until FT-01 is approved and done.*

![Kanvas board view for the dummy-service pilot, with columns for Proposed, Blocked, To do, Doing, Review, and Done](docs/assets/kanvas-board.png)

*Board view of the same tasks, grouped by state. **Proposed** holds the tasks waiting for your approval, with an **Approve all** shortcut. **Review** is where finished work that needs your decision ends up: the YOLO milestone task and anything you should check before accepting it.*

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

## Layout

```text
factory/                 engine (Python 3.10+, standard library only)
  contract.py            validates task contracts and generates PROGRESS.md
  risk_gate.py           classifies a diff as tier-1/2/3 with explicit reasons
  kanvas_sync.py         reads/validates kanvas.json, writes through the official Kanvas CLI, marks merged tasks done
  needs_you.py           digest of what waits on you: proposals, reviews, stalled tasks, stuck or stale factory PRs
  attempts.py            attempts, stall detection, time budget, and per-run evidence
  lessons.py             curated lessons captured from repeated failures
  recover.py             crash recovery and idempotent delivery through pull requests
  review_check.py        criterion-by-criterion review verdict, fail-closed
  judge_check.py         tests a PR touches must be able to fail, and must not be weakened
  doctor.py              readiness report for the panel
  architecture.py        layers and forbidden imports as a CI check
  ocr_gate.py            Open Code Review verdict (SARIF) for tier-2
  bootstrap.py           installs the factory into a project
skills/                  discover-opportunities, execute-contract, verify-and-pr
templates/
  project/               AGENTS.md, factory.policy.json, .factory/run launcher, .factory/sync-kanvas
  opencode/              opencode.json (strict permissions + reviewer subagent) and setup.sh (RTK + OCR)
  orca/                  scheduled automations
  github-workflows/      factory-ci.yml and factory-gate.yml
examples/dummy-service/  pilot: an order service with the factory already installed
docs/                    architecture, contract, merge policy, OpenCode, Kanvas, loop, decisions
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

# 4. First run by hand, to see the loop
opencode    # then ask: "Follow the execute-contract skill for the first ready task, then verify-and-pr"

# 5. Automate it with Orca (creates the automations disabled)
sh <path-to-software-factory>/templates/orca/factory-automations.sh <repo-selector> "$PWD/kanvas.json"
```

What you should see: QA-02 moves to `doing` and, when finished, straight to `done` (YOLO); QA-03 unblocks and, once finished, waits in `review` for you. To try the gate on GitHub, push the pilot to a private repo and follow `docs/merge-policy.md`.

## Plug in a real project

```bash
python -m factory.bootstrap ../my-project --name "My project" --kanvas
```

Then: define `make check` in the project (the deterministic gate), adjust `factory.policy.json` (sensitive paths and, if relevant, the `architecture` key), enable auto-merge and branch protection on GitHub, and add the OCR secrets. `--update` refreshes the engine, skills, and `factory-*` workflows without touching anything you customized (`AGENTS.md`, `factory.policy.json`, `kanvas.json`, `opencode.json`); `--check` lets CI detect an outdated copy. Customize behavior through the policy and `make check`, not by editing the `factory-*` workflows, which `--update` overwrites.
