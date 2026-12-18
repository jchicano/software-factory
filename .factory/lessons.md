# Lessons

Curated memory of the factory, versioned with the repository. Each lesson cites its evidence (a
PR, a CI run, a task, or a run folder) and is `active` or `superseded` (with the date). A
lesson that keeps coming back should become a deterministic check: a test, a
`factory.policy.json` rule, or a lint.

## L-001
- Status: active
- Created: 2026-12-17
- Evidence: sandbox PR #2, PR #3, PR #4 (gate runs on 2026-12-17); commit d77ba8e
- Lesson: With `persist-credentials: false`, every later git fetch in a workflow must authenticate explicitly; on a private repository an unauthenticated fetch fails with "could not read Username", and the gate silently lost labels, comments, and merges.

## L-002
- Status: active
- Created: 2026-12-17
- Evidence: sandbox factory-ci on the first push; commit f0fedff
- Lesson: A clean CI runner has none of the project's development tools. The workflow must install them (requirements-dev.txt, the dev extra, or the default toolchain) before `make check`.

## L-003
- Status: active
- Created: 2026-12-17
- Evidence: end-to-end battery on the sandbox, 2026-12-17; commit e7ef9d2
- Lesson: Files that bootstrap copies into a project but does not manage drift silently: the workflows were not propagated by `bootstrap --update`. Everything the factory owns in a project must be managed and checked by `--check`.

## L-004
- Status: active
- Created: 2026-12-17
- Evidence: end-to-end battery on the sandbox, 2026-12-17; commit e7ef9d2
- Lesson: A gate that reads a report must fail closed when the report is empty or malformed: `ocr_gate` accepted a SARIF file with no runs as "no findings".

## L-005
- Status: active
- Created: 2026-12-17
- Evidence: sandbox PR #1 (merge commit 3a5d1f3)
- Lesson: Merging a `factory/<TASK-ID>` pull request left its Kanvas task open, so the board no longer matched what shipped. Delivery is only finished when the board says so; the gate now syncs the board after every merge.
