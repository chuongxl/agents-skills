#!/bin/bash
# Self-test for factory-state.sh: state, cursors, idempotency, locks, audit, dry-run, concurrency.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export FACTORY_STATE_DIR="$tmp/state"
unset FACTORY_DRY_RUN
state="$here/factory-state.sh"

bash "$state" init acme/app APP >/dev/null
[ -f "$FACTORY_STATE_DIR/state.json" ]
jq -e '.repo=="acme/app" and .jiraProject=="APP" and .version==1' "$FACTORY_STATE_DIR/state.json" >/dev/null

# Existing state rejects a different repo/project, accepts the same one.
! bash "$state" init acme/other APP >/dev/null 2>&1
! bash "$state" init acme/app OTHER >/dev/null 2>&1
bash "$state" init acme/app APP >/dev/null

# Empty missing-repo argument fails.
! bash "$state" init >/dev/null 2>&1

# get/update and cursor.
[ "$(bash "$state" get .repo)" = "acme/app" ]
bash "$state" update '.prs["7"] = $obj' --argjson obj '{"fixAttempts":1}'
[ "$(bash "$state" get '.prs["7"].fixAttempts')" = "1" ]
[ -z "$(bash "$state" cursor get mergedSince)" ]
bash "$state" cursor set mergedSince 2026-12-29T00:00:00Z
[ "$(bash "$state" cursor get mergedSince)" = "2026-12-29T00:00:00Z" ]

# Idempotency: first once succeeds, second fails, forget allows it again.
bash "$state" once "review:7:abc1234"
! bash "$state" once "review:7:abc1234"
bash "$state" forget "review:7:abc1234"
bash "$state" once "review:7:abc1234"

# Locks: active lock blocks another owner; wrong owner cannot unlock; expiry reclaims.
bash "$state" lock "pr:7" owner1 60
! bash "$state" lock "pr:7" owner2 60
! bash "$state" unlock "pr:7" owner2
bash "$state" unlock "pr:7" owner1
bash "$state" lock "pr:7" owner2 0
bash "$state" lock "pr:7" owner1 60
bash "$state" unlock "pr:7" owner1

# A stale state lock left by a dead writer is reclaimed.
mkdir -p "$FACTORY_STATE_DIR/.state.lock"
echo 999999 > "$FACTORY_STATE_DIR/.state.lock/pid"
bash "$state" update '.staleRecovered = true'
[ "$(bash "$state" get .staleRecovered)" = "true" ]
[ ! -d "$FACTORY_STATE_DIR/.state.lock" ]

# Audit log records JSON lines.
bash "$state" audit review "pr 7 sha abc1234"
jq -e '.action=="review" and (.detail|contains("abc1234"))' "$FACTORY_STATE_DIR/audit.log" >/dev/null

# Concurrent updates are serialized and do not lose writes.
bash "$state" update '.counter = 0'
for i in 1 2 3 4 5 6; do
  bash "$state" update '.counter += 1' &
done
wait
[ "$(bash "$state" get .counter)" = "6" ]

# Dry-run: no state mutation, no idempotency/lease recording, audit goes to stderr only.
before=$(cat "$FACTORY_STATE_DIR/state.json")
before_audit=$(wc -l < "$FACTORY_STATE_DIR/audit.log")
export FACTORY_DRY_RUN=1
bash "$state" update '.counter = 99'
[ "$(bash "$state" get .counter)" = "6" ]
bash "$state" once "dry:key"
bash "$state" lock "dry:lock" owner1 60
[ ! -d "$FACTORY_STATE_DIR/locks/dry_lock" ]
bash "$state" audit dry "no log" 2>/dev/null
[ "$(cat "$FACTORY_STATE_DIR/state.json")" = "$before" ]
[ "$(wc -l < "$FACTORY_STATE_DIR/audit.log")" = "$before_audit" ]
unset FACTORY_DRY_RUN
# Key was not recorded in dry-run, so a real once still succeeds.
bash "$state" once "dry:key"

echo "factory-state self-test passed"
