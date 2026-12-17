# OpenCode, RTK, and Open Code Review

The `templates/opencode/opencode.json` template uses the OpenCode 1.x format (`permission`, `bash`, `agent`), checked against the v1.19.6 documentation. OpenCode 2 renames fields (`permissions` as a list of rules, `shell`, `subagent`); if you upgrade, migrate the template.

## Permissions
Rules are matched by pattern and **the last matching rule wins**, so the catch-all comes first.

- `edit`: allowed except for `.github/`, `.factory/`, `.agents/skills/`, `factory.policy.json`, `opencode.json`, `kanvas.json`, and `.env`.
- `bash`: `ask` by default. Allowed: read-only commands, `make`, Python, tests, `rtk`, `ocr`, `.factory/run`, the Kanvas CLI, local git, `git push` only to `factory/*` branches, and `gh pr create/view/checks/diff`. Denied: force-pushes, pushes to `main`/`master` (so the template works whichever is the default branch), `git reset --hard`, `git clean`, `--no-verify`, `git config`, `gh pr merge`, `gh secret`, `gh auth`, `gh api`, `gh repo`, `rm -rf`, `sudo`, `npm publish`, and `curl | sh`.
- `external_directory`: denied (each agent stays inside its worktree).
- `doom_loop`: denied (the same call three times in a row stops the loop).
- `factory-reviewer` subagent: cannot edit; only `git diff/log/show`, `rg`, `ocr`, and `rtk`.

Note: with `opencode run --auto`, `ask` prompts are approved automatically; only `deny` protects you in unattended mode. That is why everything destructive is `deny`.

## Installation (once per project)
```bash
sh <software-factory>/templates/opencode/setup.sh
```
The script is idempotent:
1. `rtk init -g --opencode`: the global RTK plugin (requires OpenCode 1.18.29+). Check it with `rtk gain`.
2. Installs `ocr` (`npm install -g @alibaba-group/open-code-review`) if missing.
3. Downloads the OCR plugin to `.opencode/plugins/open-code-review.ts` and installs `@opencode-ai/plugin` in `.opencode/`.

Then configure the OCR model (`ocr config provider`, `ocr config model`, `ocr llm test`), or use `/ocr-delegate-review`, which reviews with OpenCode's model and needs no extra credentials.

## RTK and final verification
RTK summarizes long output to save context. For the final verdict (`verify-and-pr`), use `rtk bypass make check` so no detail of a failure is hidden.

## Skills
OpenCode loads skills from the project's `.agents/skills/<name>/SKILL.md`, where `bootstrap` puts `discover-opportunities`, `execute-contract`, and `verify-and-pr`, and `kanvas init` puts the Kanvas skill.
