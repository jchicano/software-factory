# Merge policy by reversibility

| Tier | Examples | What the gate does |
|---|---|---|
| `tier-1-auto` | docs, tests, small changes | Auto-merge once the required checks are green |
| `tier-2-review` | production code, dependencies, `AGENTS.md`, deletions, tests with removed assertions or `skip` | Also requires Open Code Review with no `high` or `critical` findings |
| `tier-3-human` | migrations, destructive SQL, auth, security, secrets, payments, CI, the factory itself | Never merges on its own: you review it, merge it, and accept the task in Kanvas |

## How `risk_gate` classifies
1. Each file takes the highest tier among the `path_rules` that match (by the new path and, for renames, the old one too). With no matching rule, `default_tier` applies (`tier-2-review`).
2. `content_rules` inspect added or removed lines: plaintext secrets, private keys, `DROP TABLE`/`DELETE FROM`, removed assertions, `skip`/`type: ignore`/`noqa`.
3. A deleted file is raised to at least `deleted_min_tier`.
4. The change's tier is the highest tier among its files. A tier-1 change that exceeds `tier1_max_files` or `tier1_max_changed_lines` becomes tier-2.
5. The tier declared in the contract is a floor.

Globs follow git style: `**/` crosses directories; `*` and `?` do not cross `/`.

```bash
python -m factory.risk_gate --base origin/master                    # against git
python -m factory.risk_gate --files src/auth/login.py docs/a.md      # paths only
git diff master... | python -m factory.risk_gate --diff-file - --format json
```

Replace `master` with the project's default branch.

## GitHub setup
1. Settings -> General -> **Allow auto-merge**.
2. Protect the default branch (`master` here): require a PR and `factory-ci / check` as a required check. Do not require approvals, or tier-1 auto-merge will wait forever.
3. Secrets for the second opinion: `OCR_LLM_URL`, `OCR_LLM_TOKEN`, `OCR_LLM_MODEL`, and `OCR_USE_ANTHROPIC=true` for Anthropic models. Without them, tier-2 never merges on its own.
4. `factory-gate.yml` uses `pull_request_target`: it only runs once it is on the default branch, and it always uses the base branch's policy.
5. PRs from forks are ignored.

## Human sign-off (tier-3)
The PR gets the `factory:tier-3-human` label and a summary from the `human-signature` job. You review it, merge it yourself, and move the task from `review` to `done` in Kanvas. This is the only way migrations, security changes, or changes to the factory itself get in.
