#!/bin/sh
# Watch the live Kanvas board and start the right T3 Code thread as soon as the human acts:
# approvals, YOLO, returned tasks, and notes on approved tasks start an execution thread;
# notes on proposed tasks start a discovery (planner) thread.
#
# Finished factory threads (title "factory: ...", status completed) are settled automatically
# so they leave T3 Code's Active list; running, failed, or waiting threads stay visible.
#
# Usage: templates/t3/factory-watcher.sh <project-dir> [interval-seconds|once]
#   project-dir: the main checkout, where the live kanvas.json is
#   interval:    seconds between checks (default 5); use "once" for a single check from cron
#
# Environment overrides:
#   FACTORY_T3_AUTOSETTLE=0       disable automatic settling of completed factory threads
#   FACTORY_T3_SETTLE_INTERVAL    seconds between automatic settle sweeps (default 30)
#
# The watcher keeps its state in <project-dir>/.factory/state/watcher.json, so a restart never
# fires twice for the same change. Set DRY_RUN=1 to see what it would trigger without settling.
set -eu

if [ $# -lt 1 ]; then
  echo "usage: $0 <project-dir> [interval-seconds|once]" >&2
  exit 2
fi

PROJECT=$(cd "$1" && pwd)
INTERVAL=${2:-5}
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
RUNNER=${FACTORY_T3_RUNNER:-"$SCRIPT_DIR/factory-t3-run.sh"}
SETTLER="$SCRIPT_DIR/factory-t3-settle.sh"
SETTLE_INTERVAL=${FACTORY_T3_SETTLE_INTERVAL:-30}

cd "$PROJECT"
DRY=""
if [ "${DRY_RUN:-}" = "1" ]; then DRY="--dry-run"; fi

run_watcher() {
  if [ -x "$PROJECT/.factory/run" ]; then
    "$PROJECT/.factory/run" watcher "$@"
  else
    python3 -m factory.watcher "$@"
  fi
}

settle_finished() {
  if [ "${DRY_RUN:-}" = "1" ] || [ "${FACTORY_T3_AUTOSETTLE:-1}" = "0" ]; then
    return 0
  fi
  if [ -x "$SETTLER" ]; then
    "$SETTLER" "$PROJECT" >/dev/null 2>&1 || true
  fi
}

if [ "$INTERVAL" = "once" ]; then
  status=0
  # shellcheck disable=SC2086
  run_watcher --once --ade t3 --board "$PROJECT/kanvas.json" --runner "$RUNNER" $DRY || status=$?
  settle_finished
  exit "$status"
fi

settle_finished
if [ "${DRY_RUN:-}" != "1" ] && [ "${FACTORY_T3_AUTOSETTLE:-1}" != "0" ] && [ -x "$SETTLER" ]; then
  (
    while :; do
      sleep "$SETTLE_INTERVAL"
      "$SETTLER" "$PROJECT" >/dev/null 2>&1 || true
    done
  ) &
  SETTLER_PID=$!
  cleanup() {
    kill "$SETTLER_PID" 2>/dev/null || true
  }
  trap cleanup EXIT
  trap 'cleanup; exit 130' INT
  trap 'cleanup; exit 143' TERM
fi
# shellcheck disable=SC2086
run_watcher --interval "$INTERVAL" --ade t3 --board "$PROJECT/kanvas.json" --runner "$RUNNER" $DRY
