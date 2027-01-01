# Task contract

A contract contains everything an agent needs to work without asking questions. It travels in the Kanvas task description, inside a `factory-contract` block that `kanvas_sync propose` generates from JSON:

```json
{
  "title": "Percentage discount coupons",
  "goal": "Allow a 1-50% coupon to be applied to a draft order, before VAT",
  "inputs": ["src/dummy_service/domain.py", "src/dummy_service/service.py"],
  "output": "Order.apply_coupon + use case + rounding and limit tests",
  "constraints": ["Amounts stay in integer cents", "One coupon per order"],
  "done_when": ["cmd: make check", "check: a 10.00 EUR order with a 15% coupon totals 10.29 EUR with VAT"],
  "reversibility_tier": "tier-2-review"
}
```

| Field | Rule |
|---|---|
| `goal` | Non-empty text. What changes for the user. |
| `inputs` | List (may be empty) of starting files or data. |
| `output` | Non-empty text. What gets delivered. |
| `constraints` | At least one. What the agent must not do. |
| `done_when` | At least one. Each criterion starts with `cmd:` (a command that must exit 0) or `check:` (an observation on the real surface). At least one must be `cmd:`. |
| `reversibility_tier` | `tier-1-auto`, `tier-2-review`, or `tier-3-human`. It is a floor: `risk_gate` never returns a lower tier. |
| `id`, `title` | Optional. `id` uses the Kanvas format (`QA-03`). `title` is required to propose a task. |

Unknown fields are rejected, and every problem is reported at once.

## Commands
```bash
python -m factory.contract template                     # a valid example
python -m factory.contract validate contracts/*.json
python -m factory.contract progress contract.json -o PROGRESS.md
```

For a task that changes tests, CI, linting, or tooling, add a non-functional time criterion to
`done_when` next to the behavior criterion, for example
`"check: make check finishes in under 60s on this machine (before: 102s; after: 17.5s)"`, and
measure it in `evidence.md`. A slower inner loop needs a measured reason.

## PROGRESS.md
The agent's durable notepad for a task (in `.factory/work/<ID>/`, kept out of git): a contract summary, criteria as a checklist, plan, work done, a table of failed attempts (stall rule: the same failure twice in an attempt window means stop), evidence, and learnings. Learnings that keep coming back should become deterministic checks; a human correction becomes one with the `correct` skill and is recorded with `attempts record --check`.
