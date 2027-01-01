# Verification guide

Fill this for this project; if missing, say so instead of inventing commands or behavior. This
is where agents learn how to start the real app or CLI and exercise it like a user. If a section
does not apply, write `Not applicable` and a short reason.

## How to run it
- App or CLI entry point: ...
- Setup, dependencies, or test data: ...
- Local URL or authentication notes: ...

## Fast inner loop
The agent runs checks on every turn, so keep the quick loop small and the full gate trustworthy.
- Quick targeted commands while iterating (one test file, one lint/type check): ...
- Full gate before recording an attempt or opening a PR: `make check`
- Typical `make check` time on a developer machine and target maximum (for example under 60 s): ...
- If the loop gets slow, the fix is part of the environment: caching, splitting tests, parallel
  runs, or a faster tool. Measure before and after when changing tests or tooling.

## User journeys or feature map
| Journey or feature | Steps to exercise it | What good looks like |
|---|---|---|
| ... | ... | ... |

## Browser QA (UI projects)
- Command to serve the app on a free port (do not collide with the main checkout): ...
- Critical journeys to drive in a headless browser before a PR, and what to capture
  (screenshots or a short recording): ...
- Existing helpers (for example a screenshot script): ...

## What must never break
- ...

## Evidence to capture
- Commands run and key output, screenshots or recordings for UI changes, API responses, or log
  snippets that show the real behavior. Save them under `.factory/work/<ID>/` and reference them
  in the PR.
