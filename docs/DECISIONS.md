# Decisions

Design decisions of the software factory, why they were made, and where they apply. Each decision
has a status, **current** or **superseded**, and the date it was recorded. Decisions 1 to 16 come
from the first local version of the factory (2026-12-16), translated and reconciled with the
current design; decisions 17 onward record what changed after that.

## 1. Kanvas is the source of truth for the work
- **Status:** current (2026-12-16)
- **Decision:** the board (`kanvas.json`) records what is proposed, approved, executed, and closed. Nobody edits it by hand: agents use the Kanvas CLI, and the factory changes it only through `start`, `pause`, `ask`, `finish`, `note`, and `batch`, or through the project's own Kanvas code for the merge sync.
- **Why:** humans and agents share one state, and the human decides which work is automated. Flow: `proposed -> todo -> doing -> review -> done`.
- **Where:** `factory/kanvas_sync.py`, `docs/kanvas-workflow.md`.

## 2. Orchestration is deterministic code, decisions are deterministic checks
- **Status:** current, adapted (2026-12-17)
- **Decision:** originally a local `factory` CLI selected tasks, ran agents, and applied policy. Today the deterministic parts are the engine modules (`.factory/run <module>`), `make check`, and the GitHub workflows; agents implement, review, or propose by following the skills. Integration decisions are made by CI and the gate, never by a model's judgment.
- **Why:** autonomy cannot depend on an agent remembering the procedure, and a merge decision taken by a model cannot be audited or reproduced.
- **Where:** `factory/`, `.github/workflows/`.

## 3. One worktree and one branch per task
- **Status:** current, adapted (2026-12-17)
- **Decision:** each task runs on a `factory/<TASK-ID>` branch in its own worktree, created by Orca or by hand. The original scheme used one branch per attempt (`factory/<id>-a<n>`); attempts are now tracked in `.factory/state/attempts/` instead.
- **Why:** the main checkout never carries half-done work, and each task leaves an exact diff to review.
- **Where:** `templates/orca/`, `skills/execute-contract/`.

## 4. The task contract lives in the task description
- **Status:** current, format changed (2026-12-17)
- **Decision:** every task carries a contract in its description. The original free-text headings (`Goal`, `Constraints`, `Done when`, `Evidence`, `Risk`) were replaced by a strict JSON block, `factory-contract`, with `goal`, `inputs`, `output`, `constraints`, `done_when` (`cmd:` and `check:`), and `reversibility_tier`.
- **Why:** without observable criteria an agent solves an easier version of the task. A strict schema can be validated in CI, while the text around it stays readable for the human.
- **Where:** `factory/contract.py`, `docs/task-contract.md`.

## 5. The reviewer answers criterion by criterion and fails closed
- **Status:** current (2026-12-18)
- **Decision:** the independent reviewer answers each `done_when` criterion with `FACTORY_CRITERION <n>: PASS|FAIL` and ends with `FACTORY_REVIEW: PASS|FAIL`. `review_check` fails the review if a criterion is missing, answered twice, or failed, if the final verdict is missing, contradictory, or FAIL, or if the reviewer exited with an error. A failed review is posted on the task as a question.
- **Why:** a global verdict is easy to grant; answering criterion by criterion forces the reviewer to look. When in doubt, the change does not go in.
- **Where:** `factory/review_check.py`, `skills/verify-and-pr/`.

## 6. The actor does not edit its judge
- **Status:** current, adapted (2026-12-17)
- **Decision:** agents cannot edit `.github/`, `.factory/`, `factory.policy.json`, `opencode.json`, or the skills (`opencode.json` denies those edits), and touching them is `tier-3-human`. The gate reads the policy and workflows from the base branch, never from the PR. Since 2026-12-18, `judge_check` also rejects deleted test files, removed assertions, and added skips or silencers.
- **Why:** if whoever writes the code can change the rules that judge it, sooner or later it will. A permission is a wall; a sentence of prose is a wish.
- **Where:** `templates/opencode/opencode.json`, `factory/risk_gate.py`, `factory/judge_check.py`, `templates/github-workflows/factory-gate.yml`.

## 7. Retry with memory, not blindly
- **Status:** current, made deterministic (2026-12-18)
- **Decision:** every failed attempt is recorded with `attempts record`. If an attempt fails with the same kind and the same normalized message as the one before, the task stops with STALL. Each task has a time budget (`--budget-minutes`, default 90) and an attempt limit (`--max-attempts`, default 4); when either runs out the task stops with BUDGET. The stop is posted on the board as a question with the evidence path.
- **Why:** repeating the same prompt after the same failure only spends tokens. Stopping and asking costs less than a third identical attempt. The original rule was prose for the agent; now the loop decides it from persisted state.
- **Where:** `factory/attempts.py`, `skills/execute-contract/`.

## 8. Risk decides what is automated
- **Status:** superseded (2026-12-17) by decision 19
- **Decision:** originally the contract declared the risk (`low`, `medium`, `high`), and that decided automatic merge and deploy.
- **Why it changed:** a declared risk is written by whoever proposes or implements the task. Risk is now computed from the diff.
- **Where:** `factory/risk_gate.py`.

## 9. Side effects are idempotent and reversible
- **Status:** current, adapted (2026-12-18)
- **Decision:** delivery goes through GitHub pull requests. `recover` looks at the branch, the remote branch, the PRs, and the task state, and reports the next step without repeating anything: it never opens a second PR, and with `--apply` it only finishes a task whose PR is open or marks a task done whose PR is merged. The original local merge, deploy, and `git reset --keep` rollback were not carried over: GitHub keeps the history, and undoing a merge is a revert PR.
- **Why:** a session can die between a side effect and the board update; resuming must not duplicate the effect.
- **Where:** `factory/recover.py`, `templates/project/sync-kanvas`.

## 10. Every run leaves readable traces and lessons
- **Status:** current, lessons curated (2026-12-18)
- **Decision:** each attempt writes `.factory/runs/<TASK>/<attempt>-<time>/` with `run.json`, the output, and `SUMMARY.md`. Failures are collected as lesson candidates; a failure that repeats becomes a lesson in the committed `.factory/lessons.md`, with evidence, status, and dates.
- **Why:** a run can be audited in a minute without opening full logs, and one task's failure helps the next. Curated lessons stay readable; free-form logs do not.
- **Where:** `factory/attempts.py`, `factory/lessons.py`.

## 11. Discovery proposes; it never approves or implements
- **Status:** current, adapted (2026-12-17)
- **Decision:** the `discover-opportunities` skill proposes at most 5 tasks with contracts. The original proposer CLI (`factory propose`) was not carried over. Approval is the human's.
- **Why:** the factory can generate its own work without any agent assigning tasks to itself.
- **Where:** `skills/discover-opportunities/`.

## 12. Every change carries a structured identity
- **Status:** superseded (2026-12-17)
- **Decision:** originally every note, run, and merge commit carried `agent=... role=... ade=... model=...`.
- **Why it changed:** the requirement today is simpler: every commit is authored only by `jchicano <36838479+jchicano@users.noreply.github.com>`, with no trailers. Kanvas notes record the agent name passed with `--as`.

## 13. Publishing is an explicit decision of the project
- **Status:** current, adapted (2026-12-17)
- **Decision:** what merges on its own is decided by `factory.policy.json` and the repository settings, not by the agent. Tier-3 always waits for a human. Deployment is out of scope for now.
- **Why:** automating integration must be a conscious choice of each project.
- **Where:** `docs/merge-policy.md`.

## 14. `AGENTS.md` is a map, not a manual
- **Status:** current (2026-12-16)
- **Decision:** `AGENTS.md` only says where things are and lists the non-negotiable rules. Details live in `docs/`.
- **Why:** context is attention budget.
- **Where:** `AGENTS.md`, `templates/project/AGENTS.md`.

## 15. Orca and Rex trigger; they do not orchestrate
- **Status:** current for Orca (2026-12-17); Rex not used
- **Decision:** Orca automations start agents that follow the skills, each in its own worktree. They are created disabled. Rex is not part of the current setup.
- **Where:** `templates/orca/`.

## 16. Environment before prose
- **Status:** current (2026-12-16)
- **Decision:** every recurring correction becomes a test or a guard before another rule is added. The engine tests run without models.
- **Why:** agents copy the patterns they find in the repo, and a check cannot be ignored; a line of prose can.
- **Where:** `tests/`, `AGENTS.md`.

## 17. Two repositories: the engine and the connected projects
- **Status:** current (2026-12-17)
- **Decision:** `software-factory` holds the reusable engine, skills, templates, and workflows. Each connected project gets a vendored copy in `.factory/` through `bootstrap`; `--update` refreshes managed files and `--check` detects drift. The pilot is `examples/dummy-service`, and `software-factory-sandbox` is the private repository for live tests.
- **Why:** projects need nothing installed and no access to the private engine repository, and their history records the engine version they use.

## 18. OpenCode is the execution engine
- **Status:** current (2026-12-17)
- **Decision:** OpenCode runs the agents, with strict permissions in `opencode.json`. The engine modules do not depend on it, so another worker could replace it by changing two templates.
- **Why:** it supports per-command permissions, subagents, and Orca.

## 19. A three-tier gate computed from the diff
- **Status:** current (2026-12-17)
- **Decision:** `risk_gate` classifies each PR from its diff and `factory.policy.json`: `tier-1-auto` merges on green CI, `tier-2-review` also needs an Open Code Review second opinion without serious findings, and `tier-3-human` always waits for a human. The gate never lowers a tier declared in the contract.
- **Why:** the price of undoing a change, measured on what actually changed.

## 20. Direct-merge fallback on GitHub Free
- **Status:** current (2026-12-17)
- **Decision:** private repositories on GitHub Free have no auto-merge and no branch protection. When auto-merge is disabled, the `direct-merge` job merges eligible PRs after green CI, re-classifying with the base branch policy.
- **Why:** the factory must work on the repositories it actually runs on.

## 21. The board follows merges
- **Status:** current (2026-12-17)
- **Decision:** when a `factory/<TASK-ID>` PR is merged, its task is marked done in `kanvas.json` by `.factory/sync-kanvas`, with a `[skip ci]` commit.

## 22. The human supervises from a panel
- **Status:** current (2026-12-18)
- **Decision:** the human no longer writes prompts; they supervise from the Kanvas board, the needs-you digest, and Orca. Every stop (STALL, BUDGET, blocked, failed review, recovery that needs a decision) is posted on the task as a Kanvas question with a short reason and the evidence path, and `needs_you` lists open questions and stopped tasks.
- **Why:** anything that needs a prompt from the human is a failure of the factory.

## 23. Rejected options
- **Status:** current (2026-12-18)
- **harness2 (Google Research):** not adopted as the harness. Its ideas informed the loop (evidence, stall exit), but the factory keeps its own small standard-library engine.
- **Obsidian boards:** not adopted. Kanvas stores the board in `kanvas.json` and enforces the workflow through its CLI; Kanvas can import old Obsidian `.canvas` boards.
- **Choosing work by an LLM judge:** not adopted. Selection of ready tasks follows the board (approved tasks with finished dependencies), and merge decisions follow deterministic checks and the computed tier.

## 24. Models by role, with escalation on tier and retries
- **Status:** current (2026-12-18)
- **Decision:** the optional `models` section of `factory.policy.json` names a model for planning, coding, escalated coding, and review. `model_routing select` picks the model deterministically: the escalated coder is used when the contract tier is in `escalate_on_tiers` (tier-2 and tier-3 by default) or after `escalate_after_failures` failed attempts (1 by default). Unset models mean the OpenCode default. `model_routing sync-opencode` and `bootstrap --update` copy the models into the `factory-planner`, `factory-coder`, `factory-coder-escalated`, and `factory-reviewer` profiles without changing permissions.
- **Why:** Jay wants to choose models per role, for example a stronger model for planning and review and a free model for coding, and to spend a stronger coding model only when a task is riskier or an attempt failed, while still supervising only from the panel.

## 25. T3 Code alongside Orca, and OpenCode v2 as the config format
- **Status:** current (2026-12-29)
- **Decision:** support [T3 Code](https://t3.codes/) as an alternative ADE next to Orca under `templates/t3/`, with `watcher --ade t3` and an optional `t3.json` for project scripts. Migrate `templates/opencode/opencode.json`, `model_routing sync-opencode`, and `doctor` to the OpenCode v2 config schema (`permissions` rule array, `shell`, `agents`, `system`, `update: "disable"`) shared by both ADEs, while keeping `sync-opencode` compatible with legacy v1 files.
- **Why:** the ADE is a trigger and worktree host, not an orchestrator (Decision 15). Keeping the engine ADE-agnostic lets projects run on Orca or T3 Code without duplicating skills or policy, and T3 Code's OpenCode provider requires OpenCode 2.0.18+.

## 26. Comments on proposals go to the planner
- **Status:** current (2026-12-29)
- **Decision:** unread human notes on a task in `proposed` are planner work, not execution work. `kanvas_sync proposal-feedback` lists them, `discover-opportunities` answers or revises the proposal and acknowledges the notes, the watcher triggers the planner (`discover` in T3 Code, the discovery automation in Orca) instead of `execute`, and `needs_you` shows unread comments next to the proposal waiting for approval. Approving with an unanswered comment still starts `execute`, which reads the note as part of the contract.
- **Why:** a comment on an unapproved proposal asks about the plan; running `execute` would bypass the human approval gate, while ignoring the comment leaves the human without an answer until the next scheduled discovery.


## 27. Native T3 Code workflows for the T3 orchestration path
- **Status:** current (2026-12-30)
- **Decision:** when T3 Code has Settings -> Labs -> Workflows enabled, `templates/t3/factory-t3-workflows.sh` installs one generated workflow file per project in T3 home (`~/.t3/workflows/factory-<slug>.ts`). `execute` polls every minute with a `step` precheck (`kanvas_sync runnable`, `kanvas_sync actionable --json`, `model_routing select`) and starts a `full-access` agent in a worktree only when work is ready and no run of that workflow is active; `discover` and `digest` run weekdays at 08:00 and 18:00 server local time. Workflow agent threads are `workflow:<hash>` and stay out of the T3 thread sidebar. Replace the launchd/systemd watcher for that project when installing the workflows.
- **Why:** native T3 workflows are durable, survive restarts, deduplicate with skip-on-no-work runs, and remove the launchd dependency and sidebar noise of `t3 thread start`, while keeping the engine ADE-agnostic and the board as the source of truth.
- **Where:** `templates/t3/factory-workflows.ts.tmpl`, `templates/t3/factory-t3-workflows.sh`, `templates/t3/README.md`, `scripts/prune_closed_worktrees.py` (the hourly per-project cleanup workflow).

## 28. Never correct an agent twice without changing the environment
- **Status:** current (2027-01-02)
- **Decision:** human corrections (a return from review, a note in review, or a correction note after work started) are counted in the attempt state, separately from machine failures. The first correction is accepted, marks the task `needs_check`, and requires the `correct` skill: turn the mistake class into a check at the highest level that works (architecture/policy, types/lint/CI, then a behavior test, prose last), prove it fails on the old code, and record it with `attempts record --status passed --check "<check and proof>"`; the loop rejects a passing attempt without it. Correction notes become lesson candidates automatically. The second correction (`--max-corrections`, default 2) stops the task with `REWORK` for a replan instead of starting another blind attempt; a new human reply or `attempts replan <ID>` restarts the attempt and correction window. Prompt and skill updates can be copied, corrected and forgotten; the deterministic check and the stop are in the engine.
- **Why:** repeated correction is the expensive failure mode, not the first mistake. A rule in prose can be skipped and the agent repeats the same mistake; a check in code cannot. The repo's existing guardrails (contracts, `judge_check`, risk tiers) protect a single change; they did not limit repeated human rework or force the correction into a check. A failed attempt also stalls when its signature was already seen in this attempt window, even after a different failure, so alternating failures cannot loop around the stall rule.
- **Where:** `factory/attempts.py` (correction window, `REWORK`/`replan`, `--check`), `factory/feedback.py` (`needs_check` and replan gating in `actionable`), `factory/needs_you.py`, `skills/correct/SKILL.md`, `skills/execute-contract/SKILL.md`, `factory/lessons.py`.

## 29. Verification is part of the environment: lean, fast, robust
- **Status:** current (2027-01-02)
- **Decision:** the agent's verification loop is part of the environment the factory maintains, following the [Warp verification-loop guide](https://www.warp.dev/blog/fix-your-agent-verification-loop) and the same environment-before-prose principle as Decision 16. `docs/VERIFY.md` records quick targeted commands for iteration, the full `make check` gate and its time budget, critical journeys, browser QA steps and evidence, and what must never break. `verify-and-pr` requires full uncompressed verification plus behavior tests (no implementation-coupled or invented mocks), browser QA evidence for UI changes, and property/fuzz tests for invariants when the project has the tool or the contract approves it. `discover-opportunities` proposes speeding up a slow loop, gardening brittle/low-value tests (only after covering critical flows and proving the suite still catches bugs), adding property tests, and closing browser QA gaps; contracts for test/CI/tooling changes carry a measured time criterion. CI runs `make check` on pull requests and on pushes to the default branch, so post-merge breakage shows up immediately; staging QA and automatic revert PRs stay out of scope until a project has a real staging environment.
- **Why:** agents re-run tests and linters on every turn, and they copy the testing patterns they find. A slow or noisy suite causes repeated human corrections and makes the inner loop unusable; a lean, fast, trustworthy suite is the prerequisite for automating more work (Decision 28). The gate stays the same `make check`; the guide tells agents what to run while iterating and where the real-surface evidence lives.
- **Where:** `templates/project/docs/VERIFY.md`, `skills/verify-and-pr/SKILL.md`, `skills/discover-opportunities/SKILL.md`, `skills/execute-contract/SKILL.md`, `docs/loop.md`, `docs/task-contract.md`.

## 30. Cap the internal review loop
- **Status:** current (2027-01-02)
- **Decision:** each independent review call (`review_check` with `--task`) counts one review round on the open attempt (`attempts start --max-review-rounds`, default 2). Failed rounds below the cap keep returning failure so the agent fixes the findings and re-runs verification; the last failed round closes the attempt as blocked and stops the task on the board with the findings, and `review_check` exits 3 so the agent escalates to the human instead of fixing again. The count is persisted in the attempt evidence; a passing review keeps it, a new attempt resets it, and a human reply unblocks as usual.
- **Why:** capping human corrections (Decision 28) is not enough if the agent can loop indefinitely against its own independent reviewer inside one attempt; only the 90-minute budget stopped it before. A bounded number of fix-and-review rounds keeps the value of an independent second opinion without turning it into an endless loop, and matches the same "stop and ask the human" rule used for corrections.
- **Where:** `factory/attempts.py` (`review_round`, `--max-review-rounds`), `factory/review_check.py`, `skills/verify-and-pr/SKILL.md`, `templates/project/AGENTS.md`, T3/Orca execute prompts, `docs/loop.md`.
