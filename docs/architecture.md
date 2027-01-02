# Architecture

## Principles
- **CI replaces your manual review.** If a rule matters, it is a deterministic check (a test, a `factory.policy.json` rule, an architecture rule). The prose in `AGENTS.md` is a map, not a law.
- **The loop iterates on real evidence**: tests and runs of the real surface, never the agent's confidence. The agent cannot edit the test that judges its change.
- **Your involvement depends on how hard the change is to undo**, not on how hard it is to make (see `merge-policy.md`).
- **Write to the board only through its CLI.** Kanvas enforces the workflow; the factory never edits `kanvas.json` by hand.

## Pieces
| Piece | Where it lives | Responsibility |
|---|---|---|
| Contract | Kanvas task description (`factory-contract` block) | What to do and how it is proven |
| `kanvas_sync` | `factory/kanvas_sync.py` | Validate the board, list ready tasks, extract contracts, write through the Kanvas CLI, mark merged tasks done |
| `needs_you` | `factory/needs_you.py` | One digest of everything waiting on a human |
| Skills | `skills/` -> the project's `.agents/skills/` | The agent protocol: discover, execute, correct, verify |
| `docs/VERIFY.md` | project docs | Fast inner loop, critical journeys, browser QA and evidence; the verification loop as part of the environment |
| OpenCode | the project's `opencode.json` | Execute with permissions that block destructive actions |
| ADE (Orca or T3 Code) | `templates/orca/` or `templates/t3/` | When work runs and in which worktree (Orca automations/watcher; T3 Code native workflows or thread watcher) |
| `make check` | the project's Makefile | The deterministic gate |
| `risk_gate` | `factory/risk_gate.py` + `factory.policy.json` | The change's tier, with reasons |
| `ocr_gate` | `factory/ocr_gate.py` | Verdict of the second opinion |
| `factory-gate.yml` | the project's `.github/workflows/` | Labeling, second opinion, and auto-merge |
| `attempts` | `factory/attempts.py` | Attempt history, stall detection, time budget, human-correction window (`REWORK`/`replan`, `--check`), per-run evidence, and the read-only outcome report (`attempts report [--format json]`) |
| `lessons` | `factory/lessons.py`, `.factory/lessons.md` | Curated lessons captured from repeated failures and human review corrections |
| `recover` | `factory/recover.py` | Crash recovery and idempotent delivery through pull requests |
| `review_check` | `factory/review_check.py` | Criterion-by-criterion review verdict, fail-closed; counts review rounds per attempt and stops for the human on the last failed round |
| `judge_check` | `factory/judge_check.py` + `factory-ci.yml` | Tests a PR touches must be able to fail, and must not be weakened |
| `doctor` | `factory/doctor.py` | Readiness report for the panel: engine, board, lessons, workflows, models, and project-readiness checks for `principles`, `self-check`, `fresh-copy`, and `upkeep` |
| `watcher` | `factory/watcher.py` | Watches `kanvas.json`, starts the execution automation when the human approves, comments on approved work, or sends a task back, and starts the planner when the human comments on a proposal |
| `model_routing` | `factory/model_routing.py` | Chooses the model and OpenCode profile for planning, coding, and review, escalating the coder on tier or after failures |
| `feedback` | `factory/feedback.py` | Tasks ready to start or resume after human feedback, proposals with unread human comments (`kanvas_sync proposal-feedback`), and unread notes (`kanvas_sync actionable`) |

## Why the engine is vendored
`bootstrap` copies `factory/` into each project's `.factory/factory/` and adds the `.factory/run` launcher. Workflows and agents then need nothing installed and no access to this repo (which is private), and each project's history records the engine version it uses. `bootstrap --check` detects outdated copies.

`bootstrap` also seeds editable project docs (`docs/PRODUCT.md`, `docs/DESIGN.md`, `docs/SECURITY.md`) and links them from `AGENTS.md`. They are not managed: `--update` and `--check` never overwrite or flag a project's edits.

## Engine independence
Contracts, skills, policy, and Kanvas sync do not depend on OpenCode or on a specific ADE: they only show up in `opencode.json` and in `templates/orca/` or `templates/t3/`. Switching ADE or worker means changing those templates.

## Loop security
- The gate uses `pull_request_target` and takes the policy, classifier, and workflow from the base branch, so a PR cannot lower its own risk. It never runs code from the PR.
- Touching `.github/`, `.factory/`, `factory.policy.json`, `opencode.json`, or the skills is `tier-3-human`.
- The token agents push with should not have the `workflows` permission, so they cannot push changes to `.github/workflows/` at all.
- `opencode.json` denies `git push --force`, pushes to `main` or `master`, `gh pr merge`, `gh secret`, `gh api`, `rm -rf`, and edits to the governance files.
