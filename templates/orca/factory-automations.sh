#!/bin/sh
# Create the factory's Orca automations for a repo, DISABLED.
# Test them with "orca automations run <id>" and enable them with "orca automations edit <id> --enabled".
#
# Usage: templates/orca/factory-automations.sh <repo-selector> <absolute-path-to-kanvas.json> [timezone]
#   repo-selector: the one from "orca repo list" (e.g. id:abc123 or the name)
#   kanvas.json:   the one in the main checkout; every worktree shares that live board
# On Linux the CLI is called orca-ide: ORCA=orca-ide templates/orca/factory-automations.sh ...
set -eu

if [ $# -lt 2 ]; then
  echo "usage: $0 <repo-selector> <absolute-path-to-kanvas.json> [timezone]" >&2
  exit 2
fi
REPO=$1
BOARD=$2
TZ_NAME=${3:-Europe/Madrid}
ORCA=${ORCA:-orca}

case "$BOARD" in
  /*) ;;
  *) echo "the board path must be absolute: $BOARD" >&2; exit 2 ;;
esac

# Discovery: once per weekday (and when the watcher sees a human comment on a proposal),
# answer proposal comments and propose typed work; nothing runs without your approval.
"$ORCA" automations create \
  --name "factory: discover opportunities" \
  --trigger weekdays --time 08:00 --timezone "$TZ_NAME" \
  --provider opencode --repo "$REPO" --disabled --json \
  --prompt "export KANVAS_BOARD=$BOARD. Planning model for this run: check .factory/run model_routing select --role planner (use the factory-planner profile when available). First run .factory/run kanvas_sync proposal-feedback: answer or revise every proposed task with unread human comments as section 1a of the discover-opportunities skill describes (do not approve or execute proposals), and acknowledge the notes you handled with .factory/run kanvas_sync ack <ID>. Then follow the discover-opportunities skill: analyze the repo, propose at most 5 tasks with contracts in Kanvas using .factory/run kanvas_sync propose, and stop. Do not edit code. This runs unattended: never use interactive question tools."

# Execution: hourly as a safety net, and immediately when the watcher sees the human act on the
# board (see factory-watcher.sh). Runs only if a task is ready to start or to resume.
"$ORCA" automations create \
  --name "factory: execute contracts" \
  --trigger hourly --timezone "$TZ_NAME" \
  --provider opencode --repo "$REPO" --disabled --json \
  --precheck "KANVAS_BOARD=$BOARD .factory/run kanvas_sync runnable" \
  --prompt "export KANVAS_BOARD=$BOARD. First run .factory/run recover --all --apply; if a task in doing still needs continue, push or open-pr, resume it on its factory/<ID> branch before anything else. Then contract the tasks that need one: run .factory/run kanvas_sync needs-contract --state proposed,todo. For each listed task (at most 3 per run), read it and the code it touches, then write or repair its factory-contract (goal, inputs, output, constraints, done_when, reversibility_tier) from the description: for a proposed task revise it with python .agents/skills/kanvas/kanvas.py edit <ID> --desc <text> -m \"Added factory-contract\"; for an approved task add the contract as a note with python .agents/skills/kanvas/kanvas.py --as factory-planner note <ID> --stdin. If the description is too vague to write done_when criteria, note the question on the board and skip it. Then run .factory/run kanvas_sync actionable. Before each attempt, choose the coding model with .factory/run model_routing select --role coder --task <ID> and record it with attempts start --model. If a task is ready to resume, take the first one, read its human notes, and continue it on its existing factory/<ID> branch; otherwise take the first task ready to start. Before changing code, make sure the task is doing: if it is still todo (for example a task the human sent back from review), run .factory/run kanvas_sync --as opencode start <ID> --plan \"Plan: ...\"; if it is already doing or review, keep its state and do not call start again. If the task came back from review or has a human correction note (actionable shows needs_check or a correction reason), follow the correct skill before changing code: turn the correction into a deterministic check, prove it fails without the fix, and pass --check to attempts record when the attempt passes. If a task stops with REWORK/replan, do not retry it: leave it for the human's replan decision. Independent review rounds are capped (review_check exits 3 when the attempt's review rounds are used): stop and leave the findings for the human; do not loop on a third review. Follow the execute-contract skill, then the verify-and-pr skill. Acknowledge the human notes you handled with .factory/run kanvas_sync ack <ID>. Then chain: run this whole flow again with the next ready task, up to 3 tasks per run, and stop early when nothing is ready, when a task stops (stall, budget, blocked) or when you asked the human a question. This runs unattended: never use interactive question tools; ask the human on the Kanvas board and stop."

# Digest: once per weekday, only if something waits on you (needs_you exits 1 when it does).
"$ORCA" automations create \
  --name "factory: needs you digest" \
  --trigger weekdays --time 18:00 --timezone "$TZ_NAME" \
  --provider opencode --repo "$REPO" --disabled --json \
  --precheck "KANVAS_BOARD=$BOARD .factory/run needs_you --exit-nonzero-if-action-needed >/dev/null; test \$? -eq 1" \
  --prompt "export KANVAS_BOARD=$BOARD. Run .factory/run needs_you and reply with its output exactly as printed, adding nothing. Do not change any file, task, or pull request."
