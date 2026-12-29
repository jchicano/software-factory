#!/bin/sh
# Watch the live Kanvas board and start the right T3 Code thread as soon as the human acts:
# approvals, YOLO, returned tasks, and notes on approved tasks start an execution thread;
# notes on proposed tasks start a discovery (planner) thread.
#
# Usage: templates/t3/factory-watcher.sh <project-dir> [interval-seconds|once]
#   project-dir: the main checkout, where the live kanvas.json is
#   interval:    seconds between checks (default 5); use "once" for a single check from cron
#
# The watcher keeps its state in <project-dir>/.factory/state/watcher.json, so a restart never
# fires twice for the same change. Set DRY_RUN=1 to see what it would trigger.
set -eu

if [ $# -lt 1 ]; then
  echo "usage: $0 <project-dir> [interval-seconds|once]" >&2
  exit 2
fi

PROJECT=$(cd "$1" && pwd)
INTERVAL=${2:-5}
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
RUNNER=${FACTORY_T3_RUNNER:-"$SCRIPT_DIR/factory-t3-run.sh"}

cd "$PROJECT"
DRY=""
if [ "${DRY_RUN:-}" = "1" ]; then DRY="--dry-run"; fi

run_watcher() {
  if [ -x "$PROJECT/.factory/run" ]; then
    exec "$PROJECT/.factory/run" watcher "$@"
  else
    exec python3 -m factory.watcher "$@"
  fi
}

if [ "$INTERVAL" = "once" ]; then
  # shellcheck disable=SC2086
  run_watcher --once --ade t3 --board "$PROJECT/kanvas.json" --runner "$RUNNER" $DRY
fi
# shellcheck disable=SC2086
run_watcher --interval "$INTERVAL" --ade t3 --board "$PROJECT/kanvas.json" --runner "$RUNNER" $DRY
