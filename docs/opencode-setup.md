# OpenCode, RTK, and Open Code Review

The `templates/opencode/opencode.json` template uses the **OpenCode v2** format (`permissions` as an ordered array of `{action, resource, effect}` rules, `shell`, `subagent`, `agents`, `system`, `update: "disable"`), verified against the official schema (`https://opencode.ai/v2/config.json`) and OpenCode v2 documentation (`https://opencode.ai/v2/docs/permissions`, `https://opencode.ai/v2/docs/agents`). Both Orca and T3 Code use this same v2 template.

Do not mix OpenCode 1.x and 2.x on the same machine: OpenCode 2 converts its shared database on first run. `.factory/run doctor` compares the installed `opencode --version` with `opencode.json` and warns on a format/version mismatch (skipping the version check when `opencode` is not installed).

## Permissions
Rules are matched by pattern and **the last matching rule wins**, so the catch-all comes first.

- `edit`: allowed except for `.github/`, `.factory/`, `.agents/skills/`, `factory.policy.json`, `opencode.json`, `kanvas.json`, and `.env`.
- `shell`: allowed by default (the catch-all is `allow`), with explicit denies below. Allowed: read-only commands, `make`, Python, tests, `rtk`, `ocr`, `.factory/run`, the Kanvas CLI, local git, `git push` only to `factory/*` branches, and `gh pr create/view/checks/diff`. Denied: force-pushes, pushes to `main`/`master` (so the template works whichever is the default branch), `git reset --hard`, `git clean`, `--no-verify`, `git config`, `gh pr merge`, `gh secret`, `gh auth`, `gh api`, `gh repo`, `rm -rf`, `sudo`, `npm publish`, and `curl | sh`.
- `webfetch` and `websearch`: allowed.
- `external_directory`: denied (each agent stays inside its worktree).
- Loop protection: `doom_loop` is not a v2 Core permission action; runaway retries are stopped by the factory's own deterministic stall detection and attempt budget (`factory/attempts.py`), and you can also set `steps` on an agent profile.
- `question`: denied, so unattended agents cannot block on interactive questions; they ask the human on the Kanvas board and stop.
- `factory-reviewer` subagent: cannot edit; can inspect the diff with `git diff/log/show`, `rg`, `ocr`, `rtk`, and run read-only verification commands (tests, typecheck, lint, build). It never asks interactive questions: unverifiable evidence is a FAIL.

Only `deny` protects you in unattended mode; everything destructive is `deny`.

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


## Models by role

Choose which model plans, codes, and reviews in the optional `models` section of `factory.policy.json`. Replace the example ids with model ids available in your OpenCode installation (`opencode models` lists them):

```json
"models": {
  "planner": "zai/glm-4.6",
  "coder": "opencode/<free-coding-model>",
  "coder_escalated": "deepseek/deepseek-chat",
  "reviewer": "deepseek/deepseek-chat",
  "escalate_on_tiers": ["tier-2-review", "tier-3-human"],
  "escalate_after_failures": 1
}
```

- `planner`: discovery and contract planning.
- `coder`: the first attempt of a tier-1 task.
- `coder_escalated`: tier-2 and tier-3 tasks, and any attempt after a failed one.
- `reviewer`: the independent second opinion. Use a model different from `coder`.
- `escalate_on_tiers` defaults to `["tier-2-review", "tier-3-human"]`; `escalate_after_failures` defaults to `1`.

If the section is missing, or a model is an empty string, that role uses the OpenCode default model, so existing projects keep working. A `models` object in `opencode.json` overrides the policy for that project.

Then copy the models into the OpenCode agent profiles, which keeps permissions and the rest of `opencode.json` as they are:

```bash
.factory/run model_routing validate        # schema, and a warning if reviewer equals coder
.factory/run model_routing sync-opencode   # writes model on factory-planner, factory-coder, factory-coder-escalated, factory-reviewer
.factory/run model_routing sync-opencode --check
```

`bootstrap --update` runs the same sync. The profiles are `factory-planner`, `factory-coder`, and `factory-coder-escalated` (primary agents) and `factory-reviewer` (subagent, which cannot edit). They keep the global permissions, including `shell` `*` `allow` with explicit denies. `model_routing sync-opencode` writes under `agents` on v2 files and still supports legacy v1 files that only define `agent`.

`.factory/run model_routing select --role coder --task QA-02` prints the model, the profile, and the reason, for example `role=coder tier=tier-1-auto attempt=2 -> escalated: 1 prior failed attempt`. Add `--format json` for scripts. The agent records the model with `attempts start <ID> --model <model>`, and `run.json` and `SUMMARY.md` of the attempt show it. `doctor` lists the configured models and warns when `opencode.json` is out of sync.

Orca project automations launch OpenCode with its default agent and model; Orca's CLI accepts `--model`/`--agent` only for bot automations. Use `factory-planner`/`factory-coder` profiles interactively (`opencode run --agent factory-coder ...`) when you need the profile's model and prompt; `model_routing select` in unattended runs records the intended role model in attempt evidence.
