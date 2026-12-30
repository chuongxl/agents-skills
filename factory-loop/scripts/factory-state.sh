#!/bin/bash
# Persistent state, locks/leases, idempotency keys, cursors, and audit log for factory-loop.
# Usage: factory-state.sh <init|show|get|update|cursor|once|forget|lock|unlock|audit> ...
# Env: FACTORY_STATE_DIR (default .factory-loop), FACTORY_DRY_RUN=1 for read-only state checks.
set -uo pipefail

dir=${FACTORY_STATE_DIR:-.factory-loop}
state="$dir/state.json"
audit="$dir/audit.log"
locks="$dir/locks"
dry=${FACTORY_DRY_RUN:-0}
if [ "$dry" = "1" ] || [ "$dry" = "true" ]; then dry=1; else dry=0; fi

die() { echo "error: $*" >&2; exit 1; }
now_iso() { date -u +%Y-%m-%dT%H:%M:%SZ; }
now_epoch() { date -u +%s; }
need_state() { [ -f "$state" ] || die "state not initialized at $state (run init)"; }

state_lock_acquire() {
  local lockdir="$dir/.state.lock" i=0 pid
  while ! mkdir "$lockdir" 2>/dev/null; do
    pid=$(cat "$lockdir/pid" 2>/dev/null || true)
    case "$pid" in
      ''|*[!0-9]*)
        # Writer died before recording its pid; reclaim after ~2s.
        [ "$i" -lt 40 ] || { rm -rf "$lockdir"; continue; }
        ;;
      *)
        if ! kill -0 "$pid" 2>/dev/null; then rm -rf "$lockdir"; continue; fi
        ;;
    esac
    i=$((i + 1))
    [ "$i" -lt 100 ] || die "timed out waiting for state lock"
    sleep 0.05
  done
  echo $$ > "$lockdir/pid"
}
state_lock_release() { rm -rf "$dir/.state.lock" 2>/dev/null || true; }

write_state() {
  # write_state <filter> [jq-args...]
  local filter=$1
  shift
  [ "$dry" = 1 ] && return 0
  state_lock_acquire
  local tmp="$dir/.state.json.$$"
  if ! jq "$@" "$filter" "$state" > "$tmp" 2>/dev/null; then
    rm -f "$tmp"
    state_lock_release
    die "invalid state update"
  fi
  mv "$tmp" "$state" || { rm -f "$tmp"; state_lock_release; die "failed to write state"; }
  state_lock_release
}

cmd=${1:-}
[ -n "$cmd" ] || die "usage: $0 <init|show|get|update|cursor|once|forget|lock|unlock|audit> ..."
shift

case "$cmd" in
  init)
    repo=${1:-}
    jira=${2:-}
    [ -n "$repo" ] && [ -n "$jira" ] || die "usage: $0 init <owner/repo> <jira_project>"
    mkdir -p "$dir" "$locks" || die "failed to create state directory $dir"
    if [ -f "$state" ]; then
      old_repo=$(jq -r '.repo // empty' "$state" 2>/dev/null || true)
      old_jira=$(jq -r '.jiraProject // empty' "$state" 2>/dev/null || true)
      if [ "$old_repo" != "$repo" ] || [ "$old_jira" != "$jira" ]; then
        die "state $state belongs to $old_repo/$old_jira, not $repo/$jira"
      fi
      echo "state exists: $state"
      exit 0
    fi
    tmp="$dir/.state.json.$$"
    jq -n --arg repo "$repo" --arg jira "$jira" --arg now "$(now_iso)" '{
      version: 1,
      repo: $repo,
      jiraProject: $jira,
      createdAt: $now,
      cursor: {lastSweepAt: null, mergedSince: null},
      prs: {},
      tickets: {},
      idempotency: {}
    }' > "$tmp" || { rm -f "$tmp"; die "failed to write initial state"; }
    mv "$tmp" "$state" || { rm -f "$tmp"; die "failed to save state"; }
    touch "$audit"
    echo "initialized: $state"
    ;;

  show)
    need_state
    cat "$state"
    ;;

  get)
    need_state
    expr=${1:-}
    [ -n "$expr" ] || die "usage: $0 get <jq-expression>"
    jq -r "$expr" "$state"
    ;;

  update)
    need_state
    filter=${1:-}
    [ -n "$filter" ] || die "usage: $0 update <jq-filter> [jq-args...]"
    shift
    write_state "$filter" "$@"
    ;;

  cursor)
    need_state
    action=${1:-}
    name=${2:-}
    [ -n "$action" ] && [ -n "$name" ] || die "usage: $0 cursor <get|set> <name> [value]"
    case "$action" in
      get) jq -r --arg k "$name" '.cursor[$k] // empty' "$state" ;;
      set)
        value=${3:-}
        [ -n "$value" ] || die "usage: $0 cursor set <name> <value>"
        write_state '.cursor[$k] = $v' --arg k "$name" --arg v "$value"
        ;;
      *) die "unknown cursor action: $action" ;;
    esac
    ;;

  once)
    need_state
    key=${1:-}
    [ -n "$key" ] || die "usage: $0 once <key>"
    if jq -e --arg k "$key" '.idempotency[$k] != null' "$state" >/dev/null 2>&1; then
      exit 1
    fi
    [ "$dry" = 1 ] && exit 0
    state_lock_acquire
    if jq -e --arg k "$key" '.idempotency[$k] != null' "$state" >/dev/null 2>&1; then
      state_lock_release
      exit 1
    fi
    tmp="$dir/.state.json.$$"
    if ! jq --arg k "$key" --arg now "$(now_iso)" '.idempotency[$k] = $now' "$state" > "$tmp" 2>/dev/null; then
      rm -f "$tmp"
      state_lock_release
      die "failed to record idempotency key"
    fi
    mv "$tmp" "$state" || { rm -f "$tmp"; state_lock_release; die "failed to save state"; }
    state_lock_release
    exit 0
    ;;

  forget)
    need_state
    key=${1:-}
    [ -n "$key" ] || die "usage: $0 forget <key>"
    write_state 'del(.idempotency[$k])' --arg k "$key"
    ;;

  lock)
    need_state
    key=${1:-}
    owner=${2:-}
    ttl=${3:-3600}
    [ -n "$key" ] && [ -n "$owner" ] || die "usage: $0 lock <key> <owner> [ttl-seconds]"
    case "$ttl" in ''|*[!0-9]*) die "ttl must be seconds" ;; esac
    safe=$(printf '%s' "$key" | tr -c 'A-Za-z0-9._-' '_')
    lockdir="$locks/$safe"
    if [ -d "$lockdir" ]; then
      exp=$(jq -r '.expiresEpoch // 0' "$lockdir/lock.json" 2>/dev/null || echo 0)
      if [ "$exp" -gt "$(now_epoch)" ]; then
        echo "error: lock $key held by $(jq -r '.owner // "unknown"' "$lockdir/lock.json" 2>/dev/null || echo unknown)" >&2
        exit 1
      fi
      if [ "$dry" = 1 ]; then
        echo "dry-run: expired lock $key would be reclaimed" >&2
      else
        rm -rf "$lockdir"
      fi
    fi
    [ "$dry" = 1 ] && exit 0
    mkdir -p "$locks" || die "failed to create locks directory"
    if ! mkdir "$lockdir" 2>/dev/null; then
      echo "error: lock $key contention" >&2
      exit 1
    fi
    epoch=$(now_epoch)
    expires=$((epoch + ttl))
    if ! jq -n -c --arg k "$key" --arg o "$owner" --arg at "$(now_iso)" \
      --argjson exp "$expires" --argjson ttl "$ttl" \
      '{key:$k, owner:$o, acquiredAt:$at, expiresEpoch:$exp, ttlSeconds:$ttl}' > "$lockdir/lock.json"; then
      rm -rf "$lockdir"
      die "failed to write lock"
    fi
    ;;

  unlock)
    need_state
    key=${1:-}
    owner=${2:-}
    [ -n "$key" ] && [ -n "$owner" ] || die "usage: $0 unlock <key> <owner>"
    [ "$dry" = 1 ] && exit 0
    safe=$(printf '%s' "$key" | tr -c 'A-Za-z0-9._-' '_')
    lockdir="$locks/$safe"
    [ -d "$lockdir" ] || exit 0
    held=$(jq -r '.owner // empty' "$lockdir/lock.json" 2>/dev/null || true)
    if [ "$held" != "$owner" ]; then
      die "lock $key is held by ${held:-unknown}, not $owner"
    fi
    rm -rf "$lockdir"
    ;;

  audit)
    need_state
    action=${1:-}
    detail=${2:-}
    [ -n "$action" ] || die "usage: $0 audit <action> <detail>"
    if [ "$dry" = 1 ]; then
      echo "[dry-run] audit $action: $detail" >&2
      exit 0
    fi
    jq -n -c --arg at "$(now_iso)" --arg action "$action" --arg detail "$detail" \
      '{at:$at, action:$action, detail:$detail}' >> "$audit" || die "failed to write audit log"
    ;;

  *)
    die "unknown command: $cmd"
    ;;
esac
