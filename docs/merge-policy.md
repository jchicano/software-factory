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
3. Secrets for the second opinion: `OCR_LLM_URL`, `OCR_LLM_TOKEN`, `OCR_LLM_MODEL`, `OCR_USE_ANTHROPIC` (`true` for Anthropic models, `false` for OpenAI-compatible ones), and optionally `OCR_LLM_EXTRA_HEADERS` (e.g. `x-opencode-session={ocr_session_key}` for OpenCode Go). Without them, tier-2 never merges on its own.
4. `factory-gate.yml` uses `pull_request_target`: it only runs once it is on the default branch, and it always uses the base branch's policy.
5. PRs from forks are ignored.

## Human sign-off (tier-3)
The PR gets the `factory:tier-3-human` label and a summary from the `human-signature` job. You review it and merge it yourself; the `sync-kanvas` job then moves the task to `done` in Kanvas. This is the only way migrations, security changes, or changes to the factory itself get in.

## Repositories without auto-merge (private repositories on GitHub Free)

Auto-merge and branch protection are not available for private repositories on GitHub Free, so `allow_auto_merge` stays `false` there. `factory-gate.yml` detects this and uses a direct merge instead:

1. On `pull_request_target`, the gate classifies the PR with the base branch policy, creates the `factory:tier-*` labels if they do not exist, labels the PR, and posts (or updates) a comment with the verdict.
2. When `factory-ci` completes successfully for a pull request, the `direct-merge` job runs from the default branch. It finds the open PR whose head is that commit, checks that the latest `factory-ci` run for the exact head commit succeeded, and re-classifies the diff with the policy of the base branch.
3. `tier-1-auto` is squash-merged with `gh pr merge --squash --match-head-commit <head> --delete-branch`. `tier-2-review` is merged the same way only if the second opinion recorded a successful `factory/second-opinion` status for that commit. `tier-3-human` is never merged by the gate.
4. If the head commit changed, or `factory-ci` failed or is still running, nothing is merged.

Without branch protection, GitHub does not block manual merges of failing PRs; the gate itself only merges commits whose `factory-ci` run is green.

## Post-merge verification
`factory-ci.yml` also runs on pushes to the default branch, so `make check` is the post-merge
smoke: a broken merge shows up on `master`/`main` immediately. More expensive staging QA and
automatic revert PRs are not part of the default policy; add them per project only when the
project has a real staging environment and credentials. Undoing a merge is always a revert PR.

## Kanvas sync after a merge

When a `factory/<TASK-ID>` PR is merged, its task becomes `done` in `kanvas.json` on the default branch, through `.factory/sync-kanvas`:

- A merge by a person triggers the `sync-kanvas` job (`pull_request_target: closed`). It checks out the base branch, never the PR, without persisted credentials.
- Merges made with `GITHUB_TOKEN` do not start workflows, so `direct-merge` and the `second-opinion` merge run the sync themselves. `direct-merge` also catches up the last 30 merged factory PRs, which covers GitHub auto-merge enabled by the gate: those tasks are synced on the next `factory-ci` run.
- The commit is `chore(kanvas): mark <TASK-ID> done after PR #<n> [skip ci]`, pushed with the job's token (in memory only) and retried if the branch moved. Pushes made with `GITHUB_TOKEN` start no workflows, so there is no CI loop.
- Commit identity: the `FACTORY_GIT_NAME` and `FACTORY_GIT_EMAIL` repository variables, or else the repository owner's GitHub noreply address.
- With branch protection that blocks direct pushes to the default branch, the push fails and the job reports it; allow `github-actions` to push, or accept tasks by hand.
