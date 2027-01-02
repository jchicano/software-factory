# The task loop: attempts, stalls, budgets, recovery, and lessons

The human supervises from a panel: the Kanvas board, the needs-you digest, and the ADE (Orca or T3 Code). The loop is
built so that every stop reaches that panel by itself, with a short reason and a link to the
evidence. Nobody has to write a prompt to find out what happened.

## Attempts
The agent records the start and the end of every attempt:

```bash
.factory/run attempts start QA-02
.factory/run attempts record QA-02 --status failed --kind tests --message "test_total fails" --log check.log
.factory/run attempts record QA-02 --status passed --check "tests/test_total.py fails without the fix"
```

The history is stored in `.factory/state/attempts/QA-02.json`, next to the board, so it survives
crashes and is shared by every worktree when `KANVAS_BOARD` points at the main checkout. If
`start` finds an attempt that never ended, the previous session crashed: the same attempt is
resumed instead of counting a new one.

## Stall and budget
- **STALL**: an attempt fails with a failure already seen in the current attempt window: same
  kind and same first line after ignoring numbers, timings, and addresses, even if another
  failure happened in between. A failure repeated after a different one is still the same wall.
- **BUDGET**: the task used its time (`--budget-minutes`, default 90, counted over attempts) or
  its attempts (`--max-attempts`, default 4).
- **BLOCKED**: the agent recorded `--status blocked` because it needs a decision.
- **REWORK** (second human correction): see the next section.

When a task stops, the loop posts the reason on the task. If the task is in progress, it uses the
Kanvas `ask` command, so the board shows the task as "waiting for the human" with the reason and
the evidence path, for example: `STALL: the same failure happened again in this attempt window
(tests: ...). Evidence: .factory/runs/QA-02/a2-...`. `needs_you` lists open questions and
stopped tasks.
Your reply on the board unblocks the task by itself: the next `kanvas_sync actionable` clears the stop and starts a fresh budget and attempt window. `.factory/run attempts reset QA-02` does the same by hand when you want to clear a stop without leaving a note.

Exit codes: 0 continue, 3 stopped, 2 usage or state error.

## Human corrections and rework
A human correction is a return from review (`review -> todo`), a human note on a task in
`review`, or a correction note after work started (not an answer to an agent's `Question:`).
Corrections are recorded in the attempt state and counted separately from machine failures.

- **First correction:** accepted. The task is marked `needs_check`, and `kanvas_sync actionable`
  says "human correction: turn it into a check with the correct skill". Follow the `correct`
  skill: identify the mistake class, add the highest-level check that prevents it
  (architecture/policy, types/lint/CI, behavior test), prove it fails on the old code, and record
  it with `attempts record <ID> --status passed --check "<what enforces it and how you proved it>"`.
  The loop rejects a passing attempt without `--check` while a correction is pending. Human
  correction notes are also captured as lesson candidates, so the same class repeating across
  tasks becomes a lesson and later a proposed check.
- **Second correction (`--max-corrections`, default 2):** stops the task with `REWORK` instead of
  starting another blind attempt. The board question lists the choices: turn the correction into
  a deterministic check, split or rewrite the contract, change the approach or model, or abandon.
  The task is not offered to the agent until the human decides. A new human reply on the board or
  `.factory/run attempts replan <ID> [--note "..."]` clears the stop and starts a fresh attempt
  and correction window (the earlier corrections stay in the history). `needs_you` lists the task
  as needing a replan.

## Evidence
Each attempt writes `.factory/runs/<TASK>/a<n>-<time>/`:
- `run.json`: status, timings, branch and commit, kind, message, decision, check added, and the previous failure;
- `output.log`: the command output, when `--log` is given;
- `SUMMARY.md`: a one-screen summary.

Both `.factory/state/` and `.factory/runs/` are ignored by git.

## Crash recovery and delivery idempotency
`.factory/run recover QA-02` compares the task state, the local branch, the remote branch, and
the pull requests for `factory/QA-02`, and prints the next step:

| Next step | Meaning |
|---|---|
| `start` / `continue` | not started, or in progress without a pushed branch |
| `push` | the local branch has commits that are not pushed |
| `open-pr` | the branch is pushed but no PR exists (a crash between push and PR) |
| `finish-task` | the PR is open but the task is still in progress (a crash before `finish`) |
| `wait-for-gate` | the PR is open and the task is in review |
| `sync-board` | the PR is merged but the task is not done |
| `needs-you` | duplicate open PRs, or a PR closed without merging |
| `done` | nothing to do |

`--apply` performs only the steps that are safe to repeat: handing over a task whose PR is open,
marking done a task whose PR is merged, and posting `needs-you` cases on the board. It never
pushes and never opens a PR, so it cannot duplicate either. `recover --all` checks every task in
progress, which suits the start of an automation. A task left in `doing` whose last attempt is `passed` (the session died before the PR or review) is still actionable: `actionable` lists it with `previous attempt passed; delivery unfinished`.

The digest does not wait for anyone to run `recover`: when it reads the open pull requests, it
lists a task that is still in progress while its PR is open, and a task with two open PRs, under
"Deliveries interrupted by a crash", with the PR link.

Pull requests are read with `gh` when it is installed and signed in, otherwise from the GitHub
API with `GITHUB_TOKEN` or `GH_TOKEN`.

## Criterion-by-criterion review
The independent reviewer answers each `done_when` criterion and gives a final verdict:

```text
FACTORY_CRITERION 1: PASS - tests/test_totals.py covers it
FACTORY_CRITERION 2: FAIL - no evidence that the rule is documented
FACTORY_REVIEW: FAIL
```

`.factory/run review_check --contract <contract.json> --review <review.txt> --task QA-02` passes
only if every criterion is answered once and passes, and the final verdict is PASS. Otherwise it
fails, and with `--task` it posts the problems on the board as a question.

## Capped review rounds
Each `review_check` call with `--task` on a task with an open attempt counts one independent
review round on that attempt (`--max-review-rounds` on `attempts start`, default 2). A failed
round below the cap exits 1 and posts the findings so the agent can fix them and run another
round. On the last allowed round, a failed review exits 3, closes the attempt as blocked and
stops the task on the board with the findings; the agent must stop and wait for the human instead
of starting another fix-and-review loop. A passing review exits 0 and keeps the round count in
the attempt evidence (`run.json`, `SUMMARY.md`). Without an open attempt the check is untracked
and keeps the old exit 1 behavior.

## Test integrity
CI runs test integrity on pull requests as its own job, `test-integrity`. It copies the test
files the PR adds or changes onto the base commit and runs `make check` there; if that passes,
the tests do not prove the change and the PR is rejected. Two exceptions and additions:
- Test-only and characterization tasks (the PR changes only test files, or the task contract says
  "Tests only") get a warning instead, because their new tests are meant to pass on existing code.
- Deleted test files, removed assertions, and added skips, xfails, or silencers in test files are
  always rejected.

A rejection makes the `test-integrity` check fail, so the PR is not merged, and `needs_you`
lists it under "Pull requests rejected by test integrity" with a link to the run, whose log ends
with a `TEST-INTEGRITY:` line giving the reason. Other failed checks are listed under "Pull
requests with failing checks".

## Lessons
`.factory/lessons.md` is committed with the project. Each lesson has an id, a status
(`active` or `superseded`, with dates), and evidence. Failed attempts and human review
corrections are captured as candidates automatically; when the same failure or correction class
happens in two different tasks, or three times, it becomes a lesson with all its evidence.
`lessons check-candidates` lists active lessons seen at least three times: those should become a
deterministic check. The `discover-opportunities` and `execute-contract` skills read the lessons,
and `skills/correct/SKILL.md` turns a correction into a check at the highest level that works.

## Verification loop
The verification guide (`docs/VERIFY.md`) records the fast inner loop (targeted tests/lint while
iterating, full `make check` before recording an attempt or opening a PR, and current gate time),
the critical user journeys, the browser QA flow and what to capture, and what must never break.
The `verify-and-pr` skill keeps tests lean (behavior, not implementation-coupled or fake mocks),
fast (measure and fix a slow loop), and robust (browser QA evidence for UI flows, property/fuzz
tests where an invariant fits). `discover-opportunities` proposes closing those gaps from
measurements, and tasks that change tests or tooling carry a time criterion in their contract.
CI (`factory-ci.yml`) runs the gate on pull requests and on pushes to the default branch, so a
broken post-merge change is visible before it grows.

## Doctor
`.factory/run doctor` prints a short readiness report: Python, git, the vendored engine and
whether it is up to date, the board, the lessons file, the workflows, the models, and the tasks
the loop stopped. Four project-readiness checks warn with the concrete file or convention to
add: `principles` (`docs/PRODUCT.md`, `docs/DESIGN.md`, `docs/SECURITY.md`, or matching
`AGENTS.md` headings), `self-check` (`docs/VERIFY.md`, a `Check your work` section in
`AGENTS.md`, or a verify skill), `fresh-copy` (`factory-ci.yml` runs `make check`), and
`upkeep` (scheduled discovery or upkeep documented or automated). Missing readiness pieces
are warnings, never failures. Markdown by default, JSON with `--format json`; exit 1 when
something is broken. When the engine, the board, or the lessons file is broken, `needs_you`
adds a `Doctor:` note to the digest.

## Reacting to the board
`watcher` watches `kanvas.json` and starts the execution automation when you approve a task,
turn YOLO on, send a task back, or leave a note on an approved task, instead of waiting for the
hourly run. A comment on a task that is still `proposed` is not executable work: it starts the
planner (`discover` in T3 Code, the discovery automation in Orca), which answers or revises the
proposal with the `discover-opportunities` skill before you approve it. See
`templates/orca/README.md` (Orca) or `templates/t3/README.md` (T3 Code) for setup. In T3 Code with Workflows enabled, `templates/t3/factory-t3-workflows.sh` can replace the watcher with native durable workflows: `execute` polls every minute, runs the same `kanvas_sync` prechecks, and starts an agent only when there is actionable work; `discover` and `digest` run on weekday schedules. Workflow agent threads stay out of the thread sidebar and there is no launchd service to keep alive.

`kanvas_sync actionable` tells the agent what to do next: tasks ready to start, and tasks ready
to resume because you replied, with your unread notes. `kanvas_sync proposal-feedback` lists
proposals with unread human comments for the planner. A reply on a stopped task (STALL, BUDGET,
BLOCKED) unblocks it: the stop is cleared, the budget and attempt window start again, and the
next failure is not compared with the one before your reply. Every earlier attempt stays in
`.factory/runs/`, and the unblock is recorded in the attempt state. A REWORK stop is the
exception: the correction that triggered it is already handled, so the task stays parked until a
new human reply or `attempts replan <ID>`. The same reply turns the
digest entry from "waiting for your answer" into "Answered by you, waiting for the agent to
resume". Once the agent acknowledges the notes (`kanvas_sync ack <ID>`) or writes a note of its
own, the task leaves that list. The digest also shows unread comments on proposals next to the
proposal waiting for approval, so an unanswered comment is visible even if the watcher is off.

## Models and escalation
Each attempt can use a different coding model, chosen by `model_routing select --role coder --task <ID>` from `factory.policy.json`: the default coder on the first attempt of a tier-1 task, and the escalated coder on tier-2 or tier-3 tasks or after a failed attempt, before the loop gives up with STALL or BUDGET. Planning uses the planner model and the review uses the reviewer model. The model of each attempt is recorded in its evidence. Configuration: `docs/opencode-setup.md`.
