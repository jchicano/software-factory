#!/bin/sh
# Start a T3 Code thread for a factory role (execute, discover, or digest).
#
# Usage: templates/t3/factory-t3-run.sh <project-dir> [execute|discover|digest] [base-branch]
#
# Environment overrides:
#   T3              T3 CLI binary (default: t3)
#   T3_PROVIDER     provider passed to t3 thread start (default: opencode)
#   T3_BASE_BRANCH  base branch for --worktree (default: current HEAD branch or master)
#   T3_WAIT         set to 1 to pass --wait and block until the turn finishes
#   DRY_RUN         set to 1 to print the t3 command without starting a thread
set -eu

if [ $# -lt 1 ]; then
  echo "usage: $0 <project-dir> [execute|discover|digest] [base-branch]" >&2
  exit 2
fi

PROJECT=$(cd "$1" && pwd)
MODE=${2:-execute}
BASE_BRANCH=${3:-${T3_BASE_BRANCH:-}}
T3=${T3:-t3}
PROVIDER=${T3_PROVIDER:-opencode}
BOARD="$PROJECT/kanvas.json"

if [ ! -f "$BOARD" ]; then
  echo "error: no kanvas.json found at $BOARD" >&2
  exit 2
fi

if [ -z "$BASE_BRANCH" ]; then
  BASE_BRANCH=$(git -C "$PROJECT" symbolic-ref --quiet --short HEAD 2>/dev/null || echo master)
fi

run_factory() {
  if [ -x "$PROJECT/.factory/run" ]; then
    KANVAS_BOARD="$BOARD" "$PROJECT/.factory/run" "$@"
  else
    mod=$1; shift
    PYTHONPATH="$PROJECT" KANVAS_BOARD="$BOARD" python3 -m "factory.$mod" "$@"
  fi
}

select_model() {
  role=$1
  task=${2:-}
  if [ -n "$task" ]; then
    json=$(run_factory model_routing select --role "$role" --task "$task" --format json 2>/dev/null || true)
  else
    json=$(run_factory model_routing select --role "$role" --format json 2>/dev/null || true)
  fi
  printf '%s' "$json" | python3 -c 'import json,sys
try:
    d=json.load(sys.stdin)
    print(d.get("model") or "")
except Exception:
    pass'
}

first_actionable_task() {
  run_factory kanvas_sync actionable --json 2>/dev/null | python3 -c 'import json,sys
try:
    d=json.load(sys.stdin)
    items=(d.get("resume") or []) + (d.get("start") or [])
    print(items[0]["id"] if items else "")
except Exception:
    pass'
}

run_t3() {
  if [ "${DRY_RUN:-0}" = "1" ]; then
    printf 'DRY_RUN:'
    for arg in "$@"; do
      printf ' %s' "$(printf '%s' "$arg" | sed "s/'/'\\''/g; s/^/'/; s/$/'/")"
    done
    printf '\n'
    return 0
  fi
  exec "$@"
}

WAIT_FLAG=""
if [ "${T3_WAIT:-0}" = "1" ]; then
  WAIT_FLAG="--wait"
fi

case "$MODE" in
  execute)
    if ! run_factory kanvas_sync runnable >/dev/null 2>&1; then
      exit 0
    fi
    TASK=$(first_actionable_task)
    MODEL=$(select_model coder "$TASK")
    PROMPT="export KANVAS_BOARD=$BOARD. First run .factory/run recover --all --apply; if a task in doing still needs continue, push or open-pr, resume it on its factory/<ID> branch before anything else. Then contract the tasks that need one: run .factory/run kanvas_sync needs-contract --state proposed,todo. For each listed task (at most 3 per run), read it and the code it touches, then write or repair its factory-contract (goal, inputs, output, constraints, done_when, reversibility_tier) from the description: for a proposed task revise it with python .agents/skills/kanvas/kanvas.py edit <ID> --desc <text> -m \"Added factory-contract\"; for an approved task add the contract as a note with python .agents/skills/kanvas/kanvas.py --as factory-planner note <ID> --stdin. If the description is too vague to write done_when criteria, note the question on the board and skip it. Then run .factory/run kanvas_sync actionable. Before each attempt, choose the coding model with .factory/run model_routing select --role coder --task <ID> and record it with attempts start --model. If a task is ready to resume, take the first one, read its human notes, and continue it on its existing factory/<ID> branch; otherwise take the first task ready to start. Follow the execute-contract skill, then the verify-and-pr skill. Acknowledge the human notes you handled with .factory/run kanvas_sync ack <ID>. Then chain: run this whole flow again with the next ready task, up to 3 tasks per run, and stop early when nothing is ready, when a task stops (stall, budget, blocked) or when you asked the human a question. This runs unattended: never use interactive question tools; ask the human on the Kanvas board and stop."
    set -- "$T3" thread start "$PROJECT" "$PROMPT" --worktree "$BASE_BRANCH" --provider "$PROVIDER" --title "factory: execute contracts"
    if [ -n "$MODEL" ]; then set -- "$@" --model "$MODEL"; fi
    if [ -n "$WAIT_FLAG" ]; then set -- "$@" "$WAIT_FLAG"; fi
    run_t3 "$@"
    ;;
  discover)
    MODEL=$(select_model planner)
    PROMPT="export KANVAS_BOARD=$BOARD. Planning model for this run: check .factory/run model_routing select --role planner (use the factory-planner profile when available). First run .factory/run kanvas_sync proposal-feedback: answer or revise every proposed task with unread human comments as section 1a of the discover-opportunities skill describes (do not approve or execute proposals), and acknowledge the notes you handled with .factory/run kanvas_sync ack <ID>. Then follow the discover-opportunities skill: analyze the repo, propose at most 5 tasks with contracts in Kanvas using .factory/run kanvas_sync propose, and stop. Do not edit code. This runs unattended: never use interactive question tools."
    set -- "$T3" thread start "$PROJECT" "$PROMPT" --worktree "$BASE_BRANCH" --provider "$PROVIDER" --title "factory: discover opportunities"
    if [ -n "$MODEL" ]; then set -- "$@" --model "$MODEL"; fi
    if [ -n "$WAIT_FLAG" ]; then set -- "$@" "$WAIT_FLAG"; fi
    run_t3 "$@"
    ;;
  digest)
    set +e
    run_factory needs_you --exit-nonzero-if-action-needed >/dev/null 2>&1
    rc=$?
    set -e
    if [ "$rc" -ne 1 ]; then
      exit 0
    fi
    PROMPT="export KANVAS_BOARD=$BOARD. Run .factory/run needs_you and reply with its output exactly as printed, adding nothing. Do not change any file, task, or pull request."
    set -- "$T3" thread start "$PROJECT" "$PROMPT" --local --provider "$PROVIDER" --title "factory: needs you digest"
    if [ -n "$WAIT_FLAG" ]; then set -- "$@" "$WAIT_FLAG"; fi
    run_t3 "$@"
    ;;
  *)
    echo "error: unknown mode '$MODE' (expected execute, discover, or digest)" >&2
    exit 2
    ;;
esac
