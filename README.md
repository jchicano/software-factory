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
    D[discover-opportunities] -- proposals with contracts --> K[(Kanvas)]
    H((You)) -- approve / YOLO --> K
    K -- kanvas_sync ready --> O[Orca: worktree + OpenCode]
    O -- execute-contract --> V[verify-and-pr]
    V -- PR + evidence --> G{factory-gate}
    G -- tier-1 --> M[auto-merge on green CI]
    G -- tier-2 --> R[OCR with no high findings] --> M
    G -- tier-3 --> H
```

1. **Discover**: an agent scans the repo and proposes tasks on the Kanvas board, each with a contract (`goal`, `inputs`, `output`, `constraints`, `done_when`, `reversibility_tier`).
2. **Approve**: you approve tasks on the board, or turn on YOLO for the last task of a chain so everything before it moves forward without stopping for you.
3. **Execute**: Orca starts OpenCode in an isolated worktree. The agent writes a failing test first, iterates on real evidence, never touches the test that judges its change, and stops if the same failure happens twice.
4. **Verify**: unfiltered `make check` (`rtk bypass`), `risk_gate`, a second opinion from `ocr`, and a PR with evidence.
5. **Merge**: `factory-gate` labels the PR and enables auto-merge for tier-1 and tier-2 (if OCR finds nothing serious). Tier-3 waits for your sign-off.

Every correction you give an agent should end up as a deterministic check (a test, a `factory.policy.json` rule, or an architecture rule), not as another line of prose.

## Layout

```text
factory/                 engine (Python 3.10+, standard library only)
  contract.py            validates task contracts and generates PROGRESS.md
  risk_gate.py           classifies a diff as tier-1/2/3 with explicit reasons
  kanvas_sync.py         reads/validates kanvas.json and writes through the official Kanvas CLI
  architecture.py        layers and forbidden imports as a CI check
  ocr_gate.py            Open Code Review verdict (SARIF) for tier-2
  bootstrap.py           installs the factory into a project
skills/                  discover-opportunities, execute-contract, verify-and-pr
templates/
  project/               AGENTS.md, factory.policy.json, .factory/run launcher
  opencode/              opencode.json (strict permissions + reviewer subagent) and setup.sh (RTK + OCR)
  orca/                  scheduled automations
  github-workflows/      factory-ci.yml and factory-gate.yml
examples/dummy-service/  pilot: an order service with the factory already installed
docs/                    architecture, contract, merge policy, OpenCode, Kanvas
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

Then: define `make check` in the project (the deterministic gate), adjust `factory.policy.json` (sensitive paths and, if relevant, the `architecture` key), enable auto-merge and branch protection on GitHub, and add the OCR secrets. `--update` refreshes the engine and skills without touching anything you customized; `--check` lets CI detect an outdated copy.
