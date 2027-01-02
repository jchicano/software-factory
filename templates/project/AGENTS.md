# {{PROJECT}}: map for agents

This file is a map, not a manual. Read only what your task needs.

Plan and track work on the Kanvas board; follow .agents/skills/kanvas/SKILL.md.
Software factory: tasks run as contracts; follow .agents/skills/execute-contract/SKILL.md and factory.policy.json.

## Where things are
- `kanvas.json`: the plan. Change it only with the Kanvas CLI or `.factory/run kanvas_sync`.
- `factory.policy.json`: which changes merge on their own and which need a second opinion or human sign-off.
- `docs/PRODUCT.md`: who the product is for, goals, and what is out of scope.
- `docs/DESIGN.md`: design rules and patterns agents should follow.
- `docs/SECURITY.md`: threat model, trust boundaries, and security rules.
- `docs/VERIFY.md`: how to start the app or CLI and exercise it like a user.
- `.agents/skills/discover-opportunities/`: how to propose new work.
- `.agents/skills/execute-contract/`: how to carry out an approved task.
- `.agents/skills/correct/`: how to turn a human correction into a deterministic check.
- `.agents/skills/verify-and-pr/`: how to verify and open the PR.
- `.factory/run <module>`: deterministic tools (`contract`, `risk_gate`, `kanvas_sync`, `architecture`, `ocr_gate`, `needs_you`, `attempts`, `lessons`, `recover`, `review_check`, `judge_check`, `doctor`).
- `.factory/lessons.md`: curated lessons with evidence; a lesson that keeps coming back should become a deterministic check.

## Starting a session
- Serve the board and keep it running: `python .agents/skills/kanvas/kanvas.py serve` (it attaches to a Kanvas already running for another project).
- If Orca or T3 Code runs the factory automations here, check that the execution trigger and its watcher are running.
- Be proactive: when the board or a watcher is down, say so and offer to start it. Ask before enabling automations, YOLO, or login services.

## Check your work
- Read `docs/VERIFY.md` before verifying a change; it records how to start the real app or CLI and exercise it like a user.
- Exercise the real surface (running CLI, API, or UI), not only unit tests, and capture the evidence it asks for.

## Non-negotiable rules
- `make check` must be green before any PR. If it does not exist, create it before touching anything else.
- Never edit or weaken the test that judges your change; if the test is wrong, stop and note it in Kanvas.
- The same failure twice in an attempt window: stop, leave a note on the task, and wait.
- A human correction becomes a deterministic check (follow the `correct` skill before coding again); record it with `attempts record --check`. A second human correction stops the task for a replan; do not retry blindly.
- Independent review rounds are capped per attempt (default 2, `review_check` exits 3 on the last failed round): stop and ask the human instead of another fix-and-review loop.
- No secrets in the repo, no `git push --force`, and no changes to `.github/` or `factory.policy.json` without an approved tier-3 task.
