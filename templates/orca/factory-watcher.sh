#!/bin/sh
# Watch the live Kanvas board and start the right automation as soon as the human acts:
# approvals, YOLO, returned tasks, and notes on approved tasks run the execution automation;
# comments on proposals run the discovery (planner) automation.
#
# Usage: templates/orca/factory-watcher.sh <project-dir> <execution-automation-id> [interval-seconds|once]
#   project-dir: the main checkout, where the live kanvas.json is
#   interval:    seconds between checks (default 5); use "once" for a single check from cron
#   FACTORY_ORCA_PLAN_AUTOMATION: discovery automation id for comments on proposals (optional;
#                                 without it proposal comments cannot be handled automatically)
#
# The watcher keeps its state in <project-dir>/.factory/state/watcher.json, so a restart never
# fires twice for the same change. Set DRY_RUN=1 to see what it would trigger.
set -eu

if [ $# -lt 2 ]; then
  echo "usage: $0 <project-dir> <execution-automation-id> [interval-seconds|once]" >&2
  exit 2
fi
PROJECT=$1
AUTOMATION=$2
INTERVAL=${3:-5}
ORCA=${ORCA:-orca}

cd "$PROJECT"
TRIGGER="$ORCA automations run $AUTOMATION"
DRY=""
if [ "${DRY_RUN:-}" = "1" ]; then DRY="--dry-run"; fi

run_watcher() {
  if [ -n "${FACTORY_ORCA_PLAN_AUTOMATION:-}" ]; then
    # shellcheck disable=SC2086
    exec .factory/run watcher "$@" --board "$PROJECT/kanvas.json" --trigger "$TRIGGER" \
      --plan-automation "$FACTORY_ORCA_PLAN_AUTOMATION" $DRY
  fi
  # shellcheck disable=SC2086
  exec .factory/run watcher "$@" --board "$PROJECT/kanvas.json" --trigger "$TRIGGER" $DRY
}

if [ "$INTERVAL" = "once" ]; then
  run_watcher --once
fi
run_watcher --interval "$INTERVAL"
