#!/bin/sh
# Watch the live Kanvas board and start the execution automation as soon as the human acts:
# approves a proposal, turns YOLO on, sends a task back, or leaves a note on a task.
#
# Usage: templates/orca/factory-watcher.sh <project-dir> <execution-automation-id> [interval-seconds]
#   project-dir: the main checkout, where the live kanvas.json is
#   interval:    seconds between checks (default 5); use "once" for a single check from cron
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

if [ "$INTERVAL" = "once" ]; then
  # shellcheck disable=SC2086
  exec .factory/run watcher --once --board "$PROJECT/kanvas.json" --trigger "$TRIGGER" $DRY
fi
# shellcheck disable=SC2086
exec .factory/run watcher --interval "$INTERVAL" --board "$PROJECT/kanvas.json" --trigger "$TRIGGER" $DRY
