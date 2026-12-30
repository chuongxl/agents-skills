#!/bin/bash
# Send one deduped notification per key.
# Usage: notify.sh <dedupe-key> <message>
# Env: FACTORY_STATE_DIR, FACTORY_NOTIFY_CMD (reads message on stdin), FACTORY_NOTIFY_LEVEL,
#      FACTORY_DRY_RUN=1 (print only, do not run command or record key).
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
key=${1:-}
message=${2:-}
if [ -z "$key" ] || [ -z "$message" ]; then
  echo "usage: $0 <dedupe-key> <message>" >&2
  exit 2
fi

dry=${FACTORY_DRY_RUN:-0}
if [ "$dry" = "1" ] || [ "$dry" = "true" ]; then dry=1; else dry=0; fi
level=${FACTORY_NOTIFY_LEVEL:-info}

if [ "$dry" = 1 ]; then
  printf '[dry-run][notify:%s] %s\n' "$level" "$message" >&2
  exit 0
fi

if ! bash "$here/factory-state.sh" once "notify:$key"; then
  echo "notify: skipped duplicate $key" >&2
  exit 0
fi

if [ -n "${FACTORY_NOTIFY_CMD:-}" ]; then
  if ! printf '%s\n' "$message" | FACTORY_NOTIFY_KEY="$key" FACTORY_NOTIFY_LEVEL="$level" \
    bash -c "$FACTORY_NOTIFY_CMD"; then
    bash "$here/factory-state.sh" forget "notify:$key" >/dev/null 2>&1 || true
    echo "notify: command failed for $key" >&2
    exit 1
  fi
else
  printf '[factory-loop][%s] %s: %s\n' "$level" "$key" "$message" >&2
fi

bash "$here/factory-state.sh" audit notify "$key ($level)" >/dev/null 2>&1 || true
