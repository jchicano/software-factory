#!/bin/sh
# Settle finished factory threads in T3 Code so they leave the Active list.
#
# Only threads titled "factory: ..." are touched, and only when they are completed, not
# waiting for input, and not already settled. A new message reactivates a settled thread;
# failed or running threads stay in Active for the human to see.
#
# Usage: templates/t3/factory-t3-settle.sh <project-dir> [--dry-run]
#
# Environment overrides:
#   T3          T3 CLI binary (default: t3)
#   DRY_RUN=1   print the threads that would be settled without settling them
set -eu

if [ $# -lt 1 ]; then
  echo "usage: $0 <project-dir> [--dry-run]" >&2
  exit 2
fi

PROJECT=$(cd "$1" && pwd)
T3=${T3:-t3}
DRY=${DRY_RUN:-0}
if [ "${2:-}" = "--dry-run" ]; then DRY=1; fi

ids=$("$T3" thread list --project "$PROJECT" --json 2>/dev/null | python3 -c '
import json, sys

try:
    items = json.load(sys.stdin)
except Exception:
    raise SystemExit(0)
for item in items if isinstance(items, list) else []:
    if not isinstance(item, dict):
        continue
    if not str(item.get("title") or "").startswith("factory: "):
        continue
    if item.get("settled") or item.get("waitingForInput") or item.get("blockedOnThreadWait"):
        continue
    if int(item.get("pendingRequestCount") or 0) > 0:
        continue
    if str(item.get("status") or "") != "completed":
        continue
    thread_id = item.get("threadId") or item.get("id")
    if thread_id:
        print(thread_id)
' || true)

if [ -z "$ids" ]; then
  exit 0
fi

status=0
for id in $ids; do
  if [ "$DRY" = "1" ]; then
    printf 'would settle %s\n' "$id"
    continue
  fi
  if output=$("$T3" thread settle "$id" --json 2>&1); then
    printf 'settled %s\n' "$id"
  else
    printf 'error: could not settle %s: %s\n' "$id" "$output" >&2
    status=1
  fi
done
exit $status
