#!/bin/sh
# End-to-end smoke test with the real CLIs, in a temporary project:
# bootstrap -> kanvas init -> proposal -> ready -> start/finish -> risk_gate on a git diff.
set -eu
PY=${PY:-python3}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
export KANVAS_CMD="python3 $ROOT/examples/dummy-service/.agents/skills/kanvas/kanvas.py"
step() { printf '\n== %s\n' "$1"; }

cd "$WORK"
git init -q -b master
git config user.email smoke@example.com
git config user.name smoke

step "bootstrap + kanvas init"
(cd "$ROOT" && "$PY" -m factory.bootstrap "$WORK" --name smoke --kanvas) | tail -3
(cd "$ROOT" && "$PY" -m factory.bootstrap "$WORK" --check)
git add -A && git commit -qm "factory bootstrap"

step "propose a contract"
.factory/run contract template > c.json
.factory/run contract validate c.json
.factory/run kanvas_sync --as smoke propose c.json --group Quality --prefix QA
.factory/run kanvas_sync validate
python3 .agents/skills/kanvas/kanvas.py ready
rm c.json
git commit -qam "plan: propose QA-01"

step "needs_you sees the proposal"
if .factory/run needs_you --no-github --exit-nonzero-if-action-needed; then
  echo "ERROR: needs_you did not report the pending proposal" >&2
  exit 1
fi

step "risk_gate on real branches"
git switch -qc factory/QA-01
mkdir -p docs && echo "# rules" > docs/rules.md
git add -A && git commit -qm "QA-01: docs"
.factory/run risk_gate --base master --fail-on tier-2-review
mkdir -p db/migrations && echo "DROP TABLE orders;" > db/migrations/002.sql
git add -A && git commit -qm "QA-01: migration"
if .factory/run risk_gate --base master --fail-on tier-3-human; then
  echo "ERROR: a destructive migration was not classified as tier-3" >&2
  exit 1
fi

step "OK"
