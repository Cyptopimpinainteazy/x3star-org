#!/usr/bin/env bash
set -euo pipefail
COMPANION_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export X3_WORKSPACE_URL="${X3_WORKSPACE_URL:-http://127.0.0.1:8010/workspace}"
if [[ -x "$COMPANION_ROOT/release/X3Star-linux-x64/X3Star" ]]; then
  exec "$COMPANION_ROOT/release/X3Star-linux-x64/X3Star" "$@"
fi
if [[ -x "$COMPANION_ROOT/node_modules/.bin/electron" ]]; then
  exec "$COMPANION_ROOT/node_modules/.bin/electron" "$COMPANION_ROOT" "$@"
fi
printf '%s\n' 'Install the companion dependencies first: cd desktop && npm ci && npm run build' >&2
exit 1
