#!/bin/sh
# Install the factory's native T3 Code workflows (execute, discover, digest, cleanup) for a project.
#
# Workflows are T3 Code server files in ~/.t3/workflows (or T3CODE_WORKFLOWS/T3_WORKFLOWS_DIR).
# They replace the launchd/systemd watcher + t3 thread start path with durable T3 runs:
# - execute: every minute; shell precheck; starts a hidden workflow agent thread only if
#   Kanvas has actionable, contractable or recoverable work and no run of this workflow is active.
# - discover: weekdays at 08:00 server local time.
# - digest: weekdays at 18:00 server local time, only if needs_you reports action needed.
# - cleanup: every hour; prunes this project's clean worktrees for closed or merged PRs.
#
# Requirements: T3 Code with Settings -> Labs -> Workflows enabled; workflows are global
# per T3 server, so each project gets its own generated file and unique workflow names.
#
# Usage: templates/t3/factory-t3-workflows.sh <project-dir> [base-branch]
#   base-branch defaults to the project's current branch or master.
# Environment:
#   T3_WORKFLOWS_DIR  target directory for generated workflows (default: T3CODE_WORKFLOWS or ~/.t3/workflows)
#   DRY_RUN=1         render to stdout instead of writing the file
set -eu

if [ $# -lt 1 ]; then
  echo "usage: $0 <project-dir> [base-branch]" >&2
  exit 2
fi

PROJECT=$(cd "$1" && pwd)
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
TEMPLATE="$SCRIPT_DIR/factory-workflows.ts.tmpl"
PRUNE_SCRIPT=$(CDPATH= cd -- "$SCRIPT_DIR/../.." && pwd)/scripts/prune_closed_worktrees.py
BOARD="$PROJECT/kanvas.json"

if [ ! -f "$BOARD" ]; then
  echo "error: no kanvas.json found at $BOARD" >&2
  exit 2
fi
if [ ! -f "$TEMPLATE" ]; then
  echo "error: template not found: $TEMPLATE" >&2
  exit 2
fi
if [ ! -f "$PRUNE_SCRIPT" ]; then
  echo "error: prune script not found: $PRUNE_SCRIPT" >&2
  exit 2
fi

BASE_BRANCH=${2:-${T3_BASE_BRANCH:-}}
if [ -z "$BASE_BRANCH" ]; then
  BASE_BRANCH=$(git -C "$PROJECT" symbolic-ref --quiet --short HEAD 2>/dev/null || echo master)
fi

WORKFLOWS_DIR=${T3_WORKFLOWS_DIR:-${T3CODE_WORKFLOWS:-$HOME/.t3/workflows}}
SLUG=$(printf '%s' "$(basename "$PROJECT")" | tr '[:upper:]' '[:lower:]' | sed 's/[^a-z0-9_-]/-/g')
OUT="$WORKFLOWS_DIR/factory-$SLUG.ts"

if [ "${DRY_RUN:-0}" = "1" ]; then
  OUT_JSON=$OUT
else
  mkdir -p "$WORKFLOWS_DIR"
  OUT_JSON=$OUT
fi

python3 - "$TEMPLATE" "$OUT_JSON" "$PROJECT" "$BOARD" "$BASE_BRANCH" "$SLUG" "$PRUNE_SCRIPT" "${DRY_RUN:-0}" <<'PY'
import json
import os
import sys
import tempfile

template_path, out_path, project, board, base_branch, slug, prune_script, dry_run = sys.argv[1:9]
text = open(template_path, encoding="utf-8").read()
replacements = {
    "__PROJECT__": json.dumps(project),
    "__BOARD__": json.dumps(board),
    "__BASE_BRANCH__": json.dumps(base_branch),
    "__SLUG__": json.dumps(slug),
    "__PRUNE_SCRIPT__": json.dumps(prune_script),
}
for key, value in replacements.items():
    text = text.replace(key, value)
if dry_run == "1":
    sys.stdout.write(text)
    raise SystemExit(0)
folder = os.path.dirname(os.path.abspath(out_path))
fd, tmp = tempfile.mkstemp(prefix=".factory-workflow-", suffix=".ts", dir=folder)
with os.fdopen(fd, "w", encoding="utf-8") as handle:
    handle.write(text)
os.replace(tmp, out_path)
print(out_path)
PY

if [ "${DRY_RUN:-0}" != "1" ]; then
  echo "installed $OUT" >&2
  echo "T3 Code loads it automatically when Settings -> Labs -> Workflows is on." >&2
fi
