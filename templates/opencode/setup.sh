#!/bin/sh
# Set up OpenCode for the factory in a project already initialized with factory.bootstrap.
# Run it from the project root, on your Mac. It is idempotent.
#   - RTK: global OpenCode plugin that compresses command output.
#   - Open Code Review: ocr CLI + project plugin (/ocr-review, /ocr-delegate-review).
set -eu

need() { command -v "$1" >/dev/null 2>&1 || { echo "missing '$1': $2" >&2; exit 1; }; }
need opencode "https://opencode.ai/docs (e.g. brew install opencode)"
need npm "install Node.js"
need rtk "brew install rtk"

# RTK for OpenCode (requires OpenCode 1.18.29+).
rtk init -g --opencode

# Open Code Review: CLI + project plugin.
command -v ocr >/dev/null 2>&1 || npm install -g @alibaba-group/open-code-review
mkdir -p .opencode/plugins
curl -fsSL https://raw.githubusercontent.com/alibaba/open-code-review/main/plugins/open-code-review/opencode/open-code-review.ts \
  -o .opencode/plugins/open-code-review.ts
if [ ! -f .opencode/package.json ]; then
  printf '{\n  "private": true\n}\n' > .opencode/package.json
fi
(cd .opencode && npm install --silent @opencode-ai/plugin)

echo "Done. One-time follow-up: 'ocr config provider' and 'ocr config model' (or use /ocr-delegate-review with OpenCode's model)."
echo "Check with: rtk gain  |  ocr llm test  |  opencode (then type /ocr-health)"
