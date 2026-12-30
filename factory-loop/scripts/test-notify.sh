#!/bin/bash
# Self-test for notify.sh: dedupe, failed-send retry, dry-run.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export FACTORY_STATE_DIR="$tmp/state"
unset FACTORY_DRY_RUN
bash "$here/factory-state.sh" init acme/app APP >/dev/null
outfile="$tmp/notified"

FACTORY_NOTIFY_CMD="cat >> '$outfile'" bash "$here/notify.sh" key1 "first message"
[ "$(wc -l < "$outfile" | tr -d ' ')" = "1" ]
grep -q "first message" "$outfile"

# Duplicate key is skipped without calling the command again.
FACTORY_NOTIFY_CMD="cat >> '$outfile'" bash "$here/notify.sh" key1 "first message" 2>/dev/null
[ "$(wc -l < "$outfile" | tr -d ' ')" = "1" ]

# New key sends again.
FACTORY_NOTIFY_CMD="cat >> '$outfile'" bash "$here/notify.sh" key2 "second message"
[ "$(wc -l < "$outfile" | tr -d ' ')" = "2" ]

# Failed command forgets the key so the next pass retries.
if FACTORY_NOTIFY_CMD='exit 1' bash "$here/notify.sh" key3 "retry me" >/dev/null 2>&1; then
  echo "expected notify command failure" >&2
  exit 1
fi
FACTORY_NOTIFY_CMD="cat >> '$outfile'" bash "$here/notify.sh" key3 "retry me"
grep -q "retry me" "$outfile"
[ "$(wc -l < "$outfile" | tr -d ' ')" = "3" ]

# Dry-run prints only, does not call the command or record the key.
rm -f "$outfile"
FACTORY_DRY_RUN=1 FACTORY_NOTIFY_CMD="cat >> '$outfile'" \
  bash "$here/notify.sh" key4 "dry message" 2>"$tmp/dry.err"
[ ! -f "$outfile" ]
grep -q "dry-run" "$tmp/dry.err"
FACTORY_NOTIFY_CMD="cat >> '$outfile'" bash "$here/notify.sh" key4 "real message"
grep -q "real message" "$outfile"

# Missing arguments fail with usage.
if bash "$here/notify.sh" keyonly >/dev/null 2>&1; then
  echo "expected missing message to fail" >&2
  exit 1
fi
echo "notify self-test passed"
