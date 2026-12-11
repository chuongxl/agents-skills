#!/usr/bin/env bash
# run-scan.sh — Generic security scanner for any team/repo workspace.
#
# Usage:
#   run-scan.sh [--config path/to/repository.md] [--repo REPO_NAME] [--scanner SCANNER]
#               [--profile quick|standard|deep] [--since GIT_REF] [--audit] [--budget N] [--baseline FILE]
#
# Flags:
#   --config   Path to repository.md config file (default: auto-discover)
#   --repo     Scan one repo by name only (default: all active repos)
#   --scanner  Run one scanner only: gitleaks|trivy|semgrep|hadolint|osv|sbom|advisories|trufflehog|dast|audit|all
#              (`audit` prepares the agent-driven deep audit; `all` does not include it - add --audit)
#   --profile  quick    = Gitleaks (working tree only), OSV; nothing queued for verification
#              standard = every scanner; CRITICAL+HIGH queued for verification (default)
#              deep     = every scanner, Trivy also reports LOW; CRITICAL+HIGH+MEDIUM queued
#              --scanner still picks one scanner and overrides the profile's list.
#   --audit    Also prepare the deep audit (SKILL.md Phase 10) for each repo; --profile and --since scope it too
#   --budget   Deep audit: maximum number of agent invocations
#   --baseline Accepted-findings file (default: security-baseline.json next to the config, if present)
#   --since    Report only findings in files changed since GIT_REF (committed REF...HEAD plus working-tree
#              changes). A partial run: no "fixed" list. Repos that are not git repos keep full scope.
#
# Reads all team/repo config from repository.md — no hardcoded values.
#
# Output: every run writes ./security-run-YYYYMMDD-HHMMSS/ in the folder it is run from, holding
# SUMMARY.md, security-report.{md,json,html}, findings/ (JSON shards) and each tool's raw output.
# Caches live outside the workspace: $JOB_SECURITY_SCAN_CACHE > cache-dir: > (deprecated) output-dir:
# > ${XDG_CACHE_HOME:-$HOME/.cache}/job-security-scan.  SECURITY_RUN_ROOT moves the run folders (CI, tests).
# This script only reports: it never changes any scanned repo.

set -uo pipefail

# ─── Argument parsing ──────────────────────────────────────────────────────
SCANNER="all"
SCANNER_SET=0
PROFILE="standard"
SINCE=""
AUDIT_MODE=0
AUDIT_BUDGET=""
BASELINE_PATH=""
REPO_FILTER=""
CONFIG_PATH=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --config)   CONFIG_PATH="$2"; shift 2 ;;
    --repo)     REPO_FILTER="$2"; shift 2 ;;
    --scanner)  SCANNER="$2"; SCANNER_SET=1; shift 2 ;;
    -s)         SCANNER="$2"; SCANNER_SET=1; shift 2 ;;
    -r)         REPO_FILTER="$2"; shift 2 ;;
    --profile)  [[ $# -ge 2 ]] || { echo "--profile needs quick, standard or deep"; exit 1; }
                PROFILE="$2"; shift 2 ;;
    --since)    [[ $# -ge 2 ]] || { echo "--since needs a git ref"; exit 1; }
                SINCE="$2"; shift 2 ;;
    --audit)    AUDIT_MODE=1;     shift ;;
    --budget)   [[ $# -ge 2 ]] || { echo "--budget needs a positive integer"; exit 1; }
                AUDIT_BUDGET="$2"; shift 2 ;;
    --baseline) [[ $# -ge 2 ]] || { echo "--baseline needs a file"; exit 1; }
                BASELINE_PATH="$2"; shift 2 ;;
    *)          echo "Unknown arg: $1"; exit 1 ;;
  esac
done

# --repo becomes a directory under monorepo-root and under the run folder: same rule as config repo names.
if [[ -n "$REPO_FILTER" && ! "$REPO_FILTER" =~ ^[A-Za-z0-9_][A-Za-z0-9._-]{0,99}$ ]]; then
  echo "Invalid --repo: $REPO_FILTER (letters, digits, '.', '_', '-'; no '/' and no leading '.' or '-')"
  exit 1
fi

# ─── Locate skill root & config ────────────────────────────────────────────
SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [[ -z "$CONFIG_PATH" ]]; then
  CONFIG_PATH="$SKILL_DIR/assets/repository.md"
fi

if [[ ! -f "$CONFIG_PATH" ]]; then
  echo "❌ Config not found: $CONFIG_PATH"
  echo "   Create one by copying: $SKILL_DIR/assets/repository.md"
  exit 1
fi

# ─── Load config ──────────────────────────────────────────────────────────
CONFIG_SH="$(python3 -I "$SKILL_DIR/scripts/parse-config.py" "$CONFIG_PATH")" || { echo "❌ Invalid config: $CONFIG_PATH"; exit 1; }
eval "$CONFIG_SH"   # values are shell-quoted by parse-config.py

WORKSPACE="${MONOREPO_ROOT:-.}"
# Shared advisory cache - never in the workspace by default.
CACHE_BASE="${JOB_SECURITY_SCAN_CACHE:-${CACHE_DIR:-${OUTPUT_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/job-security-scan}}}"
# The run folder is created in MAIN, once the arguments are known to be valid.
OUTPUT_BASE=""

ASSET_DIR="$SKILL_DIR/assets"
ZAP_IMAGE_REPOSITORY="ghcr.io/zaproxy/zaproxy:stable"
ZAP_IMAGE_DIGEST="$(awk -v a="$ZAP_IMAGE_REPOSITORY" '$1 !~ /^#/ && NF==2 && $2==a {print $1; exit}' "$ASSET_DIR/tool-checksums.txt")"
ZAP_IMAGE="${ZAP_IMAGE_REPOSITORY}@sha256:${ZAP_IMAGE_DIGEST}"

# ─── Determine repos to scan ───────────────────────────────────────────────
declare -a REPOS_TO_SCAN
if [[ -n "$REPO_FILTER" ]]; then
  REPOS_TO_SCAN=("$REPO_FILTER")
else
  REPOS_TO_SCAN=("${ACTIVE_REPOS[@]}")
fi

# A scanned repo may carry its own .git/config (core.fsmonitor, sshCommand, pager ...). Force safe values through
# the environment so every git process we or the scanners start ignores them (scripts/lib/safegit.py).
while IFS='=' read -r _k _v; do export "$_k=$_v"; done < <(python3 -I -c '
import os, sys
sys.path.insert(0, sys.argv[1])
import safegit
e = safegit.env({})
for k in sorted(e):
    print("%s=%s" % (k, e[k]))' "$SKILL_DIR/scripts/lib")
unset _k _v

# ─── Helpers ──────────────────────────────────────────────────────────────
GLOBAL_EXIT=0

_log()  { echo "  [$1] $2: $3"; }
_pass() { echo "  ✅ [$1] $2: $3"; }
_warn() { echo "  🟡 [$1] $2: $3"; [[ $GLOBAL_EXIT -lt 1 ]] && GLOBAL_EXIT=1; }
_fail() { echo "  🔴 [$1] $2: $3"; GLOBAL_EXIT=2; }
_skip() { echo "  ⏭️  [$1] $2: $3 — skipped"; }

# A tool is usable when it is on PATH - except the Trivy releases that shipped malware (GHSA-69fq-xp46-6x23):
# those are never run, whoever installed them.
TRIVY_STATE=""
has_tool() {
  command -v "$1" &>/dev/null || return 1
  [[ "$1" == "trivy" ]] || return 0
  if [[ -z "$TRIVY_STATE" ]]; then
    TRIVY_STATE="ok"
    if trivy --version 2>&1 | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -n1 | grep -qE '^0\.69\.[456]$'; then
      TRIVY_STATE="malicious"
      echo "  🔴 [trivy] the installed Trivy is a known-malicious release (0.69.4-0.69.6) - NOT run. Remove it," \
           "install the pinned version (scripts/install-tools.sh) and rotate any secret it could reach."
      GLOBAL_EXIT=2
    fi
  fi
  [[ "$TRIVY_STATE" == "ok" ]]
}

# osv-scanner flag names changed across v2 releases (--output -> --output-file, --sbom -> -L).
OSV_OUT_FLAG=""
osv_out_flag() {
  if [[ -z "$OSV_OUT_FLAG" ]]; then
    if osv-scanner scan source --help 2>&1 | grep -q -- '--output-file'; then OSV_OUT_FLAG="--output-file"; else OSV_OUT_FLAG="--output"; fi
  fi
  echo "$OSV_OUT_FLAG"
}

# Ecosystem detection (descriptors in ecosystems/*.json).
detect_cached() {  # detect_cached <path> <format>  -> prints detection output
  python3 -I "$SKILL_DIR/scripts/detect-ecosystems.py" "$1" --format "$2" \
    || echo "  ⚠️  ecosystem detection failed for $1 (see error above) - results may be incomplete" >&2
}

iso_now() {
  date -u +"%Y-%m-%dT%H:%M:%SZ"
}

dast_mode_for_profile() {
  if [[ "$PROFILE" == "deep" ]]; then echo "full"; else echo "baseline"; fi
}

write_dast_meta() {
  local repo="$1" mode="$2" service="$3" port="$4" started="$5" ended="$6"
  local urls="$7" auth_used="$8" status="$9" reason="${10:-}"
  local out="$OUTPUT_BASE/$repo/dast-meta.json"
  mkdir -p "$(dirname "$out")"
  python3 -I - "$out" "$mode" "$service" "$port" "$started" "$ended" "$urls" "$auth_used" "$status" "$reason" <<'PY'
import json
import sys
from pathlib import Path

out, mode, service, port, started, ended, urls, auth_used, status, reason = sys.argv[1:]
payload = {
    "mode": mode,
    "service": service,
    "port": int(port or 0),
    "started_at": started,
    "ended_at": ended,
    "urls_crawled": int(urls or 0),
    "auth_used": auth_used == "true",
    "status": status,
}
if reason:
    payload["reason"] = reason[:500]
Path(out).write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
PY
}

dast_compose() {
  local env_args=(env -i "PATH=$PATH" "HOME=$HOME")
  local key setting
  for key in DOCKER_HOST DOCKER_CONTEXT DOCKER_TLS_VERIFY DOCKER_CERT_PATH DOCKER_CONFIG; do
    if setting="$(printenv "$key")"; then env_args+=("$key=$setting"); fi
  done
  "${env_args[@]}" docker compose "$@"
}

dast_copy_into_zap() {
  local source="$1" destination="$2"
  docker exec -i "$DAST_ZAP_CONTAINER" sh -c 'umask 077; cat > "$1"' sh "$destination" <"$source"
}

DAST_ACTIVE=0
DAST_KIND=""
DAST_NETWORK=""
DAST_PROJECT=""
DAST_COMPOSE_FILE=""
DAST_OVERRIDE=""
DAST_TARGET_CONTAINER=""
DAST_ZAP_CONTAINER=""
DAST_CURRENT_REPO=""
DAST_CURRENT_MODE=""
DAST_CURRENT_SERVICE=""
DAST_CURRENT_PORT=0
DAST_CURRENT_STARTED=""
DAST_CURRENT_AUTH=false
DAST_CURRENT_OUT=""

dast_cleanup() {
  trap - RETURN
  [[ $DAST_ACTIVE -eq 1 ]] || return 0
  if [[ "$DAST_KIND" == "compose-started" ]]; then
    local id owner="label=com.docker.compose.project=$DAST_PROJECT"
    while IFS= read -r id; do [[ -z "$id" ]] || docker rm -fv "$id"; done < <(docker ps -aq --filter "$owner")
    while IFS= read -r id; do [[ -z "$id" ]] || docker volume rm "$id"; done < <(docker volume ls -q --filter "$owner")
    while IFS= read -r id; do [[ -z "$id" ]] || docker network rm "$id"; done < <(docker network ls -q --filter "$owner")
  elif [[ -n "${DAST_TARGET_ID:-}" ]]; then
    docker rm -f "$DAST_TARGET_ID" >/dev/null 2>&1 || true
  fi
  [[ -n "${DAST_ZAP_ID:-}" ]] && docker rm -f "$DAST_ZAP_ID" >/dev/null 2>&1 || true
  [[ -n "$DAST_NETWORK" ]] && docker network rm "$DAST_NETWORK" >/dev/null 2>&1 || true
  if [[ -n "$DAST_CURRENT_OUT" ]]; then
    rm -f "$DAST_CURRENT_OUT/dast-services.json" "$DAST_CURRENT_OUT/dast-services-only.json" \
      "$DAST_CURRENT_OUT/dast-compose.json" "$DAST_CURRENT_OUT/dast-containers.json" \
      "$DAST_CURRENT_OUT/dast-network.json" "$DAST_CURRENT_OUT/dast-compose.override.json"
  fi
  DAST_ACTIVE=0
}

dast_on_interrupt() {
  trap - INT TERM
  write_dast_meta "$DAST_CURRENT_REPO" "$DAST_CURRENT_MODE" "$DAST_CURRENT_SERVICE" "$DAST_CURRENT_PORT" \
    "$DAST_CURRENT_STARTED" "$(iso_now)" 0 "$DAST_CURRENT_AUTH" "scanner error" "interrupted"
  dast_cleanup
  exit 130
}

# ─── SCANNERS ─────────────────────────────────────────────────────────────

run_gitleaks() {
  local repo="$1" path="$2"
  local out="$OUTPUT_BASE/$repo/gitleaks.json" err="$OUTPUT_BASE/$repo/gitleaks.err"
  mkdir -p "$(dirname "$out")"

  if ! has_tool gitleaks; then _skip gitleaks "$repo" "tool not installed"; return; fi

  local scope=(--log-opts "--all")
  if [[ "$PROFILE" == "quick" ]]; then
    scope=(--no-git)
    _log gitleaks "$repo" "Scanning the working tree for secrets (quick profile: no git history)..."
  else
    _log gitleaks "$repo" "Scanning full git history for secrets..."
  fi
  gitleaks detect \
    --source "$path" \
    "${scope[@]}" \
    --config "$ASSET_DIR/gitleaks.toml" \
    --report-format json \
    --report-path "$out" \
    --no-banner \
    --redact \
    --exit-code 1 \
    2>"$err"
  local rc=$?
  if [[ $rc -eq 0 ]]; then
    _pass gitleaks "$repo" "No secrets found"
    return
  fi
  local count
  count=$(python3 -I -c 'import json, sys; print(len(json.load(open(sys.argv[1]))))' "$out" 2>/dev/null)
  if [[ -z "$count" ]]; then
    rm -f "$out"
    _fail gitleaks "$repo" "scanner error (exit $rc), no report written: $(sed -e 's/\x1b\[[0-9;]*m//g' "$err" | grep -m1 -E 'FTL|ERR|fatal' | cut -c1-200) - see $err"
  else
    _fail gitleaks "$repo" "$count secret(s) — see $out (values masked in report)"
  fi
}

run_trivy() {
  local repo="$1" path="$2"
  local out_table="$OUTPUT_BASE/$repo/trivy.txt"
  local out_sarif="$OUTPUT_BASE/$repo/trivy.sarif"
  local out_json="$OUTPUT_BASE/$repo/trivy.json"
  mkdir -p "$(dirname "$out_table")"

  if ! has_tool trivy; then _skip trivy "$repo" "tool not installed"; return; fi

  _log trivy "$repo" "Scanning dependencies, Dockerfile, secrets..."

  # Ensure DB is cached (skip re-download if already present)
  trivy image --download-db-only \
    --db-repository ghcr.io/aquasecurity/trivy-db \
    --quiet 2>/dev/null || \
  trivy image --download-db-only --quiet 2>/dev/null || true

  local sev="${FAIL_ON_SEVERITY:-HIGH},CRITICAL"
  [[ "$sev" != *"MEDIUM"* ]] && sev="MEDIUM,$sev"
  [[ "$PROFILE" == "deep" && "$sev" != *"LOW"* ]] && sev="LOW,$sev"

  trivy fs "$path" \
    --scanners vuln,secret,misconfig \
    --severity "$sev" \
    --skip-db-update \
    --ignorefile "$ASSET_DIR/.trivyignore" \
    --format table --no-progress --quiet \
    2>/dev/null > "$out_table" || true

  trivy fs "$path" \
    --scanners vuln,secret,misconfig \
    --severity "$sev" \
    --skip-db-update \
    --ignorefile "$ASSET_DIR/.trivyignore" \
    --format json --output "$out_json" \
    --no-progress --quiet \
    2>/dev/null || true

  trivy fs "$path" \
    --scanners vuln,secret,misconfig \
    --severity "$sev" \
    --skip-db-update \
    --ignorefile "$ASSET_DIR/.trivyignore" \
    --format sarif --output "$out_sarif" \
    --no-progress --quiet \
    2>/dev/null || true

  [[ -s "$out_json" ]] && { python3 -I "$SKILL_DIR/scripts/lib/sanitize.py" trivy "$out_json" >/dev/null 2>&1 || : > "$out_json"; }

  local crits highs
  crits=$(grep -c "CRITICAL" "$out_table" 2>/dev/null || true)
  highs=$(grep -c "HIGH"     "$out_table" 2>/dev/null || true)
  crits=${crits:-0}
  highs=${highs:-0}

  if [[ "$crits" -gt 0 ]]; then
    _fail  trivy "$repo" "CRITICAL=$crits HIGH=$highs — see $out_table"
  elif [[ "$highs" -gt 0 ]]; then
    _warn  trivy "$repo" "HIGH=$highs (no CRITICAL) — see $out_table"
  else
    _pass  trivy "$repo" "No CRITICAL/HIGH vulnerabilities"
  fi
}

run_semgrep() {
  local repo="$1" path="$2"
  local out="$OUTPUT_BASE/$repo/semgrep.json"
  mkdir -p "$(dirname "$out")"

  if ! has_tool semgrep; then _skip semgrep "$repo" "tool not installed"; return; fi

  # Rulesets = base set from config + rulesets of every detected language, de-duplicated.
  local rulesets=()
  while IFS= read -r r; do [[ -n "$r" ]] && rulesets+=("$r"); done < <(
    { printf '%s\n' "${SEMGREP_RULESETS[@]}"; detect_cached "$path" semgrep; } | sort -u)

  _log semgrep "$repo" "Running SAST (${#rulesets[@]} rulesets: ${rulesets[*]})..."

  # Registry rulesets (p/...) are downloaded on every run and are not pinned. JOB_SECURITY_SCAN_SEMGREP_RULES=<dir>
  # replaces them with a reviewed, vendored rules directory (no registry fetch).
  local config_args=()
  if [[ -n "${JOB_SECURITY_SCAN_SEMGREP_RULES:-}" ]]; then
    [[ -d "$JOB_SECURITY_SCAN_SEMGREP_RULES" ]] || { _fail semgrep "$repo" "JOB_SECURITY_SCAN_SEMGREP_RULES is not a directory"; return; }
    config_args=(--config "$JOB_SECURITY_SCAN_SEMGREP_RULES" --disable-version-check)
  else
    for r in "${rulesets[@]}"; do
      config_args+=(--config "$r")
    done
  fi

  semgrep scan \
    "${config_args[@]}" \
    --json --output "$out" \
    --metrics=off \
    --no-rewrite-rule-ids --quiet \
    "$path" 2>"$OUTPUT_BASE/$repo/semgrep.err" || true

  # Secret-rule matches carry the secret itself in extra.lines/metavars: blank them before the file stays on disk.
  [[ -s "$out" ]] && { python3 -I "$SKILL_DIR/scripts/lib/sanitize.py" semgrep "$out" >/dev/null 2>&1 || rm -f "$out"; }

  local count
  count=$(python3 -I -c \
    'import json, sys; d=json.load(open(sys.argv[1])); print(len(d.get("results",[])))' "$out" \
    2>/dev/null || echo "x")

  # No readable output means semgrep did not run (e.g. registry rulesets unreachable) - never report that as clean.
  if [[ "$count" == "x" ]]; then
    rm -f "$out"
    _fail semgrep "$repo" "semgrep produced no results file (rulesets unreachable?) - NOT scanned; see $OUTPUT_BASE/$repo/semgrep.err"
  elif [[ "$count" -eq 0 ]]; then
    _pass semgrep "$repo" "No findings"
  else
    _warn semgrep "$repo" "$count finding(s) — see $out"
  fi
}

run_hadolint() {
  local repo="$1" path="$2"
  local dockerfile="$path/Dockerfile"

  if [[ ! -f "$dockerfile" ]]; then _skip hadolint "$repo" "no Dockerfile"; return; fi
  if ! has_tool hadolint;      then _skip hadolint "$repo" "tool not installed"; return; fi

  local out="$OUTPUT_BASE/$repo/hadolint.txt"
  mkdir -p "$(dirname "$out")"

  _log hadolint "$repo" "Linting Dockerfile..."
  hadolint --config "$ASSET_DIR/hadolint.yaml" --format tty "$dockerfile" > "$out" 2>&1 || true

  local count
  count=$(wc -l < "$out" 2>/dev/null | tr -d '[:space:]')
  count=${count:-0}

  if [[ "$count" -eq 0 ]]; then
    _pass hadolint "$repo" "Dockerfile clean"
  else
    _warn hadolint "$repo" "$count issue(s) — see $out"
  fi
}

run_osv() {
  local repo="$1" path="$2"
  local out="$OUTPUT_BASE/$repo/osv.json"

  local lockfiles=()
  while IFS= read -r lf; do [[ -n "$lf" ]] && lockfiles+=("$lf"); done < <(detect_cached "$path" lockfiles)

  if [[ ${#lockfiles[@]} -eq 0 ]]; then _skip osv "$repo" "no supported lockfile found"; return; fi
  if ! has_tool osv-scanner; then _skip osv "$repo" "tool not installed"; return; fi

  mkdir -p "$(dirname "$out")"
  _log osv "$repo" "Scanning ${#lockfiles[@]} lockfile(s) via OSV.dev: ${lockfiles[*]}"

  # osv-scanner v2: `scan source -L <file>` (repeatable); the parser is chosen from the file name.
  local args=()
  for lf in "${lockfiles[@]}"; do args+=(-L "$path/$lf"); done
  osv-scanner scan source "${args[@]}" --format json "$(osv_out_flag)" "$out" 2>"$OUTPUT_BASE/$repo/osv.stderr"
  local rc=$?
  # exit 0 = clean, 1 = vulnerabilities found; anything else is a scanner error
  if [[ $rc -gt 1 || ! -s "$out" ]]; then
    _warn osv "$repo" "osv-scanner failed (exit $rc) - see $OUTPUT_BASE/$repo/osv.stderr"
    return
  fi

  local count
  count=$(python3 -I -c \
    'import json, sys; d=json.load(open(sys.argv[1])); print(sum(len(r.get("packages",[])) for r in d.get("results",[])))' "$out" \
    2>/dev/null || echo 0)

  if [[ "$count" -eq 0 ]]; then
    _pass osv "$repo" "No OSV vulnerabilities"
  else
    _warn osv "$repo" "$count package(s) with CVEs - see $out"
  fi
}

run_sbom() {
  local repo="$1" path="$2"

  if [[ "$(detect_cached "$path" needs-sbom)" != "true" ]]; then
    _skip sbom "$repo" "every detected ecosystem has a lockfile"; return
  fi
  if ! has_tool trivy; then _skip sbom "$repo" "tool not installed"; return; fi

  local sbom="$OUTPUT_BASE/$repo/sbom.cdx.json"
  local out="$OUTPUT_BASE/$repo/osv-sbom.json"
  mkdir -p "$(dirname "$sbom")"

  _log sbom "$repo" "Unmapped or lockfile-less stack - generating CycloneDX SBOM..."
  trivy fs "$path" --scanners license --format cyclonedx --output "$sbom" --no-progress --quiet 2>"$OUTPUT_BASE/$repo/sbom.stderr" || true
  if [[ ! -s "$sbom" ]]; then _warn sbom "$repo" "could not generate SBOM - see $OUTPUT_BASE/$repo/sbom.stderr"; return; fi

  local comps
  comps=$(python3 -I -c 'import json, sys; print(len(json.load(open(sys.argv[1])).get("components",[])))' "$sbom" 2>/dev/null || echo 0)
  if [[ "$comps" -eq 0 ]]; then _skip sbom "$repo" "SBOM has no components"; return; fi

  if ! has_tool osv-scanner; then _pass sbom "$repo" "SBOM written ($comps components) - osv-scanner missing, not matched"; return; fi

  # Newer osv-scanner reads an SBOM with -L; older v2 releases only know --sbom.
  osv-scanner scan source -L "$sbom" --format json "$(osv_out_flag)" "$out" 2>"$OUTPUT_BASE/$repo/osv-sbom.stderr"
  local rc=$?
  if [[ $rc -gt 1 ]]; then
    osv-scanner scan source --sbom "$sbom" --format json "$(osv_out_flag)" "$out" 2>"$OUTPUT_BASE/$repo/osv-sbom.stderr"
    rc=$?
  fi
  if [[ $rc -gt 1 || ! -s "$out" ]]; then
    _warn sbom "$repo" "SBOM match failed (exit $rc) - see $OUTPUT_BASE/$repo/osv-sbom.stderr"; return
  fi
  local count
  count=$(python3 -I -c \
    'import json, sys; d=json.load(open(sys.argv[1])); print(sum(len(r.get("packages",[])) for r in d.get("results",[])))' "$out" \
    2>/dev/null || echo 0)
  if [[ "$count" -eq 0 ]]; then
    _pass sbom "$repo" "SBOM ($comps components) - no OSV vulnerabilities"
  else
    _warn sbom "$repo" "SBOM ($comps components): $count package(s) with CVEs - see $out"
  fi
}

# Vendor-first advisory engine: fetch once per run, then match every repo against the cache.
ADVISORY_CACHE=""
fetch_advisories_once() {
  [[ -n "$ADVISORY_CACHE" ]] && return
  ADVISORY_CACHE="$CACHE_BASE/advisories"
  mkdir -p "$ADVISORY_CACHE"
  [[ -n "${ADVISORY_OFFLINE:-}" ]] && return   # use committed advisories only (tests, air-gapped runs)
  # Network trouble must not break the scan: committed advisories (assets/advisories) still apply.
  python3 -I "$SKILL_DIR/scripts/fetch-advisories.py" --out "$ADVISORY_CACHE" \
    --only nodejs nextjs go cisa-kev endoflife ghsa \
    >"$OUTPUT_BASE/advisory-fetch.log" 2>&1 \
    || echo "  🟡 [advisories] some sources could not be fetched - see $OUTPUT_BASE/advisory-fetch.log"
}

run_advisories() {
  local repo="$1" path="$2"
  local out="$OUTPUT_BASE/$repo/advisories.json"
  mkdir -p "$(dirname "$out")"

  fetch_advisories_once

  local args=(--repo "$path" --cache "$ADVISORY_CACHE" --output "$out" --fail-on none)
  # What the Dockerfile base images really ship. Opt-in: it pulls and runs the image a scanned repo names,
  # so it only runs when JOB_SECURITY_SCAN_PROBE_IMAGES=1 (sandboxed: no network, read-only, no caps).
  local probed="$OUTPUT_BASE/$repo/runtime-probe.json"
  rm -f "$probed"
  if [[ "${JOB_SECURITY_SCAN_PROBE_IMAGES:-}" == "1" ]]; then
    python3 -I "$SKILL_DIR/scripts/probe-runtime.py" --repo "$path" --output "$probed" 2>&1 | sed 's/^/  /' || true
  else
    echo "  [advisories] $repo: Dockerfile base images not probed (set JOB_SECURITY_SCAN_PROBE_IMAGES=1 to run them, sandboxed)"
  fi
  [[ -s "$probed" ]] && args+=(--inventory "$probed")
  if has_tool trivy; then
    local sbom="$OUTPUT_BASE/$repo/advisories-sbom.cdx.json"
    trivy fs "$path" --scanners license --format cyclonedx --output "$sbom" --no-progress --quiet 2>/dev/null || true
    [[ -s "$sbom" ]] && args+=(--sbom "$sbom")
  fi

  _log advisories "$repo" "Matching vendor and aggregator advisories..."
  python3 -I "$SKILL_DIR/scripts/match.py" "${args[@]}" >"$OUTPUT_BASE/$repo/advisories.txt" 2>&1
  local rc=$?
  if [[ $rc -ne 0 ]]; then
    _warn advisories "$repo" "advisory matching failed - see $OUTPUT_BASE/$repo/advisories.txt"; return
  fi

  local crit_high actionable
  read -r crit_high actionable < <(python3 -I -c '
import json, sys
d = json.load(open(sys.argv[1]))
act = [f for f in d["findings"] if f["state"] != "pending"]
hard = ("affected", "affected-end-of-life", "end-of-life", "affected-if-condition-holds", "possibly-affected")
print(sum(1 for f in act if f["state"] in hard and f["severity"] in ("critical", "high")), len(act))
' "$out" 2>/dev/null || echo "0 0")
  if [[ "${crit_high:-0}" -gt 0 ]]; then
    _fail advisories "$repo" "$crit_high critical/high of $actionable applicable advisory(ies) - see $OUTPUT_BASE/$repo/advisories.txt"
  elif [[ "${actionable:-0}" -gt 0 ]]; then
    _warn advisories "$repo" "$actionable applicable advisory(ies) - see $OUTPUT_BASE/$repo/advisories.txt"
  else
    _pass advisories "$repo" "No applicable advisories"
  fi
}

run_trufflehog() {
  local repo="$1" path="$2"
  local out="$OUTPUT_BASE/$repo/trufflehog.json"
  mkdir -p "$(dirname "$out")"

  if ! has_tool trufflehog; then _skip trufflehog "$repo" "tool not installed"; return; fi

  # Verification sends each found credential to the vendor API it belongs to, and some detectors contact hosts
  # named in the scanned repo - so a hostile repo could make this machine issue requests. Off by default.
  local verify_args=(--no-verification)
  if [[ "${JOB_SECURITY_SCAN_VERIFY_SECRETS:-}" == "1" ]]; then
    verify_args=()
    _log trufflehog "$repo" "Scanning git history - VERIFYING credentials against live APIs (JOB_SECURITY_SCAN_VERIFY_SECRETS=1)..."
  else
    _log trufflehog "$repo" "Scanning git history (credentials not verified live; set JOB_SECURITY_SCAN_VERIFY_SECRETS=1 to verify)..."
  fi
  trufflehog git "file://$path" \
    --json --no-update ${verify_args[@]+"${verify_args[@]}"} \
    2>/dev/null | grep -v "^$" > "$out.raw" || true
  # TruffleHog has no redact flag: drop the secret values; the unsanitized file is never kept as $out.
  python3 -I "$SKILL_DIR/scripts/lib/sanitize.py" trufflehog "$out.raw" >/dev/null 2>&1 \
    && mv -f "$out.raw" "$out" || { rm -f "$out.raw"; : > "$out"; }

  local count verified
  # Use wc for total line count and tolerate grep's non-zero exit on zero matches.
  count=$(wc -l < "$out" 2>/dev/null | tr -d '[:space:]')
  count=${count:-0}
  verified=$(grep -ci '"verified": *true' "$out" 2>/dev/null || true)
  verified=${verified:-0}

  if [[ "$count" -eq 0 ]]; then
    _pass trufflehog "$repo" "No secrets detected"
  elif [[ "$verified" -gt 0 ]]; then
    _fail trufflehog "$repo" "$count secret(s) — $verified VERIFIED ACTIVE — see $out (values masked)"
  else
    _warn trufflehog "$repo" "$count unverified secret(s) — see $out"
  fi
}

run_dast() {
  local repo="$1" path="$2"
  local mode service="" port=0 started ended auth_used=false
  local config_json compose_file="" health_path="/" openapi="" timeout_minutes="" exclusions_json="[]"
  mode="$(dast_mode_for_profile)"
  started="$(iso_now)"
  mkdir -p "$OUTPUT_BASE/$repo"

  if [[ "${JOB_SECURITY_SCAN_DAST:-}" != "1" ]]; then
    write_dast_meta "$repo" "$mode" "$service" "$port" "$started" "$(iso_now)" 0 false "opt-in required" \
      "set JOB_SECURITY_SCAN_DAST=1 to run local target code"
    _warn dast "$repo" "NOT scanned: opt-in required"
    return
  fi

  config_json="$(python3 -I "$SKILL_DIR/scripts/parse-config.py" "$CONFIG_PATH" --dast-json "$repo" --repo-path "$path" 2>"$OUTPUT_BASE/$repo/dast-config.err")"
  if [[ $? -ne 0 ]]; then
    write_dast_meta "$repo" "$mode" "$service" "$port" "$started" "$(iso_now)" 0 false "unsafe compose" \
      "invalid DAST configuration"
    _warn dast "$repo" "NOT scanned: invalid DAST configuration"
    return
  fi
  if [[ "$config_json" == "null" ]]; then
    write_dast_meta "$repo" "$mode" "$service" "$port" "$started" "$(iso_now)" 0 false "not configured" \
      "repository has no dast configuration"
    _warn dast "$repo" "NOT scanned: not configured"
    return
  fi

  eval "$(python3 -I - "$config_json" <<'PY'
import json
import shlex
import sys

d = json.loads(sys.argv[1])
values = {
    "compose_file": d.get("compose-file", ""),
    "health_path": d.get("health-path", "/"),
    "service": d.get("service", ""),
    "port": d.get("port", 0),
    "openapi": d.get("openapi", ""),
    "timeout_minutes": d.get("timeout-minutes", ""),
    "exclusions_json": json.dumps(d.get("exclude-paths", [])),
}
for key, value in values.items():
    print("%s=%s" % (key, shlex.quote(str(value))))
PY
)"
  if [[ ! "$port" =~ ^[1-9][0-9]*$ ]]; then
    write_dast_meta "$repo" "$mode" "$service" 0 "$started" "$(iso_now)" 0 false "unsafe compose" "port is required"
    _warn dast "$repo" "NOT scanned: DAST port is required"
    return
  fi
  [[ -n "$service" ]] || service="$repo"

  if ! command -v docker >/dev/null 2>&1; then
    write_dast_meta "$repo" "$mode" "$service" "$port" "$started" "$(iso_now)" 0 false "docker missing" \
      "docker not available"
    _warn dast "$repo" "NOT scanned: Docker is not available"
    return
  fi
  if [[ ! "$ZAP_IMAGE_DIGEST" =~ ^[0-9a-f]{64}$ ]]; then
    write_dast_meta "$repo" "$mode" "$service" "$port" "$started" "$(iso_now)" 0 false "scanner error" \
      "invalid pinned ZAP image digest"
    _warn dast "$repo" "NOT scanned: invalid pinned ZAP image digest"
    return
  fi

  if [[ -n "$compose_file" ]]; then
    local compose_version
    compose_version="$(dast_compose version --short 2>/dev/null || true)"
    if ! python3 -I - "$compose_version" <<'PY'
import re
import sys
parts = [int(x) for x in re.findall(r"\d+", sys.argv[1])[:3]]
parts += [0] * (3 - len(parts))
raise SystemExit(0 if tuple(parts) >= (2, 24, 4) else 1)
PY
    then
      write_dast_meta "$repo" "$mode" "$service" "$port" "$started" "$(iso_now)" 0 false "docker missing" \
        "compose >= 2.24.4 required"
      _warn dast "$repo" "NOT scanned: Docker Compose >= 2.24.4 is required"
      return
    fi
  fi

  local run_id network project repo_out
  run_id="$(basename "$OUTPUT_BASE" | tr -cd 'A-Za-z0-9_.-')"
  network="jss-dast-${run_id}-${repo}-$(python3 -I -c 'import secrets; print(secrets.token_hex(8))')"
  project="$network"
  repo_out="$OUTPUT_BASE/$repo"
  mkdir -p "$repo_out"

  DAST_ACTIVE=1
  DAST_KIND=""
  DAST_NETWORK=""
  DAST_ZAP_ID=""
  DAST_TARGET_ID=""
  DAST_PROJECT="$project"
  DAST_COMPOSE_FILE=""
  DAST_OVERRIDE="$repo_out/dast-compose.override.yml"
  DAST_TARGET_CONTAINER=""
  DAST_ZAP_CONTAINER="${project}-zap"
  DAST_CURRENT_REPO="$repo"
  DAST_CURRENT_MODE="$mode"
  DAST_CURRENT_SERVICE="$service"
  DAST_CURRENT_PORT="$port"
  DAST_CURRENT_STARTED="$started"
  DAST_CURRENT_AUTH=false
  DAST_CURRENT_OUT="$repo_out"
  trap dast_cleanup RETURN
  trap dast_on_interrupt INT TERM

  if ! DAST_NETWORK="$(docker network create --internal "$network" 2>/dev/null)"; then
    write_dast_meta "$repo" "$mode" "$service" "$port" "$started" "$(iso_now)" 0 false "docker missing" \
      "could not create internal Docker network"
    dast_cleanup
    trap - INT TERM
    _warn dast "$repo" "NOT scanned: could not create internal network"
    return
  fi

  local ids=()
  local network_json="$repo_out/dast-network.json"
  if [[ -n "$compose_file" ]]; then
    DAST_KIND="compose"
    DAST_COMPOSE_FILE="$path/$compose_file"
    if ! dast_compose --project-directory "$path" -p "$project" -f "$DAST_COMPOSE_FILE" config \
      --no-env-resolution --no-normalize --no-consistency --format json 2>/dev/null \
      | python3 -I "$SKILL_DIR/scripts/dast-preflight.py" source-services --repo-root "$path" \
        >"$repo_out/dast-services-only.json" 2>/dev/null; then
      write_dast_meta "$repo" "$mode" "$service" "$port" "$started" "$(iso_now)" 0 false "unsafe compose" \
        "compose config failed"
      dast_cleanup; trap - INT TERM
      _warn dast "$repo" "NOT scanned: compose config failed"
      return
    fi
    local override_json="$repo_out/dast-compose.override.json"
    if ! python3 -I "$SKILL_DIR/scripts/dast-preflight.py" override \
      --services-json "$repo_out/dast-services-only.json" --network "$network" --output "$override_json" \
      || ! python3 -I - "$override_json" "$DAST_OVERRIDE" <<'PY'
import json
import sys
from pathlib import Path

override = json.load(open(sys.argv[1], encoding="utf-8"))
lines = ["services:"]
for name, service in override["services"].items():
    lines.append("  %s:" % json.dumps(name))
    lines.append("    ports: !reset []")
    if service.get("networks"):
        lines.append("    networks: !reset [default]")
network = override["networks"]["default"]["name"]
lines.extend([
    "networks:",
    "  default:",
    "    external: true",
    "    name: %s" % json.dumps(network),
])
Path(sys.argv[2]).write_text("\n".join(lines) + "\n", encoding="utf-8")
PY
    then
      write_dast_meta "$repo" "$mode" "$service" "$port" "$started" "$(iso_now)" 0 false "unsafe compose" \
        "could not generate isolation override"
      dast_cleanup; trap - INT TERM
      _warn dast "$repo" "NOT scanned: could not generate isolation override"
      return
    fi
    if ! dast_compose --project-directory "$path" -p "$project" -f "$DAST_COMPOSE_FILE" -f "$DAST_OVERRIDE" \
      config --no-env-resolution --format json 2>/dev/null \
      | python3 -I "$SKILL_DIR/scripts/dast-preflight.py" check-config \
        --input - --network "$network" --repo-root "$path" 2>/dev/null; then
      write_dast_meta "$repo" "$mode" "$service" "$port" "$started" "$(iso_now)" 0 false "unsafe compose" \
        "merged compose configuration failed isolation checks"
      dast_cleanup; trap - INT TERM
      _warn dast "$repo" "NOT scanned: unsafe compose configuration"
      return
    fi
    DAST_KIND="compose-started"
    if ! dast_compose --project-directory "$path" -p "$project" -f "$DAST_COMPOSE_FILE" -f "$DAST_OVERRIDE" \
      up -d "$service" >"$repo_out/dast-start.log" 2>&1; then
      write_dast_meta "$repo" "$mode" "$service" "$port" "$started" "$(iso_now)" 0 false "app not ready" \
        "compose up failed"
      dast_cleanup; trap - INT TERM
      _warn dast "$repo" "NOT scanned: target failed to start"
      return
    fi
    while IFS= read -r id; do [[ -n "$id" ]] && ids+=("$id"); done < <(
      dast_compose --project-directory "$path" -p "$project" -f "$DAST_COMPOSE_FILE" -f "$DAST_OVERRIDE" ps -q
    )
    if [[ ${#ids[@]} -eq 0 ]]; then
      write_dast_meta "$repo" "$mode" "$service" "$port" "$started" "$(iso_now)" 0 false "app not ready" \
        "target containers were not found"
      dast_cleanup; trap - INT TERM
      _warn dast "$repo" "NOT scanned: target containers were not found"
      return
    fi
  else
    DAST_KIND="docker"
    DAST_TARGET_CONTAINER="${project}-target"
    service="$DAST_TARGET_CONTAINER"
    DAST_CURRENT_SERVICE="$service"
    local target_image="${project}-target"
    if [[ ! -f "$path/Dockerfile" ]] || ! docker build -t "$target_image" "$path" >"$repo_out/dast-build.log" 2>&1 \
      || ! docker run -d --name "$DAST_TARGET_CONTAINER" --network "$network" --cap-drop ALL \
        --security-opt no-new-privileges --cpus 1 --memory 1g --pids-limit 256 "$target_image" \
        >"$repo_out/dast-start.log" 2>&1; then
      write_dast_meta "$repo" "$mode" "$service" "$port" "$started" "$(iso_now)" 0 false "app not ready" \
        "Dockerfile target failed to build or start"
      dast_cleanup; trap - INT TERM
      _warn dast "$repo" "NOT scanned: Dockerfile target failed to start"
      return
    fi
    DAST_TARGET_ID="$(head -1 "$repo_out/dast-start.log")"
    ids=("$DAST_TARGET_CONTAINER")
  fi

  if ! docker network inspect "$network" >"$network_json" 2>/dev/null \
    || ! docker inspect "${ids[@]}" 2>/dev/null | python3 -I "$SKILL_DIR/scripts/dast-preflight.py" check-runtime \
      --containers - --network-json "$network_json" --network "$network" \
      2>"$repo_out/dast-runtime.err"; then
    write_dast_meta "$repo" "$mode" "$service" "$port" "$started" "$(iso_now)" 0 false "unsafe compose" \
      "running target failed isolation checks"
    dast_cleanup; trap - INT TERM
    _warn dast "$repo" "NOT scanned: running target failed isolation checks"
    return
  fi

  local target_url="http://${service}:${port}${health_path}"
  local ready=false code attempt
  local ready_deadline=$((SECONDS + 180))
  for attempt in $(seq 1 180); do
    (( SECONDS < ready_deadline )) || break
    code="$(python3 -I -c 'import subprocess, sys
try:
    subprocess.run(sys.argv[2:], timeout=max(0, int(sys.argv[1])), check=True)
except (subprocess.SubprocessError, OSError):
    sys.exit(1)' "$((ready_deadline - SECONDS))" docker run --rm --network "$network" "$ZAP_IMAGE" \
      curl -sS -o /dev/null -w '%{http_code}' --max-time 5 "$target_url" 2>/dev/null || true)"
    if (( SECONDS < ready_deadline )) && [[ "$code" =~ ^[1-4][0-9][0-9]$ ]]; then ready=true; break; fi
    sleep 1
  done
  if [[ "$ready" != "true" ]]; then
    if [[ "$DAST_KIND" == "compose-started" ]]; then
      dast_compose --project-directory "$path" -p "$project" -f "$DAST_COMPOSE_FILE" -f "$DAST_OVERRIDE" \
        logs --tail 50 "$service" 2>&1 | python3 -I "$SKILL_DIR/scripts/dast-preflight.py" redact-stream \
          >"$repo_out/dast-target.log" || true
    else
      docker logs --tail 50 "$DAST_TARGET_CONTAINER" 2>&1 | python3 -I "$SKILL_DIR/scripts/dast-preflight.py" \
        redact-stream >"$repo_out/dast-target.log" || true
    fi
    write_dast_meta "$repo" "$mode" "$service" "$port" "$started" "$(iso_now)" 0 false "app not ready" \
      "readiness probe timed out"
    dast_cleanup; trap - INT TERM
    _warn dast "$repo" "NOT scanned: app did not become ready"
    return
  fi

  local scan_script="zap-baseline.py"
  local scan_target="$target_url"
  if [[ "$PROFILE" != "deep" ]]; then scan_target="http://${service}:${port}/"; fi
  local scan_format=()
  if [[ "$PROFILE" == "deep" ]]; then
    scan_script="zap-full-scan.py"
    if [[ -n "$openapi" ]]; then
      local openapi_name="openapi"
      [[ "$openapi" == *.* ]] && openapi_name="openapi.${openapi##*.}"
      cp "$path/$openapi" "$repo_out/$openapi_name"
      scan_script="zap-api-scan.py"
      mode="api"
      DAST_CURRENT_MODE="$mode"
      scan_target="/zap/wrk/$openapi_name"
      scan_format=(-f openapi)
    fi
  fi
  if [[ -z "$timeout_minutes" ]]; then
    if [[ "$PROFILE" == "deep" ]]; then timeout_minutes=20; else timeout_minutes=5; fi
  fi
  local zap_args=("$scan_script" -t "$scan_target" ${scan_format[@]+"${scan_format[@]}"} -J zap.json -r zap.html)
  if [[ "$scan_script" == "zap-api-scan.py" ]]; then
    zap_args+=(-T "$timeout_minutes")
  else
    zap_args+=(-m "$timeout_minutes")
  fi
  local zap_config="-addonupdate false"
  zap_args+=(-z "$zap_config")

  local auth_header="" auth_value=""
  if [[ -n "${JOB_SECURITY_SCAN_DAST_AUTH_HEADER:-}" && -n "${JOB_SECURITY_SCAN_DAST_AUTH_VALUE:-}" ]]; then
    auth_used=true
    DAST_CURRENT_AUTH=true
    auth_header="$JOB_SECURITY_SCAN_DAST_AUTH_HEADER"
    auth_value="$JOB_SECURITY_SCAN_DAST_AUTH_VALUE"
  fi

  local zap_runner="$SKILL_DIR/scripts/dast-zap-runner.py"
  local zap_hook="$SKILL_DIR/scripts/dast-zap-hooks.py"
  zap_args+=(--hook /zap/wrk/dast-zap-hooks.py)

  if ! DAST_ZAP_ID="$(docker create --name "$DAST_ZAP_CONTAINER" --network "$network" \
    --tmpfs /zap/wrk:rw,noexec,nosuid,nodev,size=256m "$ZAP_IMAGE" sleep 86400 \
    2>"$repo_out/dast-zap-create.log")" \
    || ! docker start "$DAST_ZAP_CONTAINER" >/dev/null 2>&1 \
    || ! dast_copy_into_zap "$zap_runner" /zap/wrk/dast-zap-runner.py \
    || ! docker exec "$DAST_ZAP_CONTAINER" mkdir -p /zap/wrk/lib \
    || ! dast_copy_into_zap "$SKILL_DIR/scripts/lib/dast_artifacts.py" /zap/wrk/lib/dast_artifacts.py \
    || ! dast_copy_into_zap "$zap_hook" /zap/wrk/dast-zap-hooks.py; then
    write_dast_meta "$repo" "$mode" "$service" "$port" "$started" "$(iso_now)" 0 "$auth_used" "scanner error" \
      "could not create isolated ZAP container"
    dast_cleanup; trap - INT TERM
    _warn dast "$repo" "NOT scanned: could not create isolated ZAP container"
    return
  fi
  if [[ "$mode" == "api" ]] && ! dast_copy_into_zap "$repo_out/$openapi_name" \
    "/zap/wrk/$openapi_name"; then
    write_dast_meta "$repo" "$mode" "$service" "$port" "$started" "$(iso_now)" 0 "$auth_used" "scanner error" \
      "could not copy OpenAPI document into ZAP container"
    dast_cleanup; trap - INT TERM
    _warn dast "$repo" "NOT scanned: could not prepare OpenAPI scan"
    return
  fi

  _log dast "$repo" "Running ZAP $mode scan against local Docker target..."
  printf '%s\0%s\0%s\0' "$auth_header" "$auth_value" "$service" \
    | docker exec -i -e "DAST_DEADLINE_SECONDS=$((timeout_minutes * 60))" -e "DAST_EXCLUDE_PATHS=$exclusions_json" \
        -e "DAST_ORIGIN=http://${service}:${port}" "$DAST_ZAP_CONTAINER" python3 /zap/wrk/dast-zap-runner.py "${zap_args[@]}" 2>&1 \
    | python3 -I "$SKILL_DIR/scripts/dast-preflight.py" redact-stream \
      >"$repo_out/dast-zap-exec.log.partial"
  local pipe_rc=("${PIPESTATUS[@]}")
  local exec_rc="${pipe_rc[1]:-1}" redact_rc="${pipe_rc[2]:-1}"
  if [[ $redact_rc -ne 0 ]]; then
    rm -f "$repo_out/dast-zap-exec.log.partial" "$repo_out/zap.json" "$repo_out/zap.html" "$repo_out/zap-output.log"
    write_dast_meta "$repo" "$mode" "$service" "$port" "$started" "$(iso_now)" 0 "$auth_used" "scanner error" \
      "artifact redaction failed"
    dast_cleanup; trap - INT TERM
    _warn dast "$repo" "NOT scanned: artifact redaction failed"
    return
  fi
  mv "$repo_out/dast-zap-exec.log.partial" "$repo_out/dast-zap-exec.log"
  if [[ $exec_rc -ne 0 ]]; then
    write_dast_meta "$repo" "$mode" "$service" "$port" "$started" "$(iso_now)" 0 "$auth_used" "scanner error" \
      "isolated ZAP execution failed"
    dast_cleanup; trap - INT TERM
    _warn dast "$repo" "NOT scanned: isolated ZAP execution failed"
    return
  fi

  local zap_result
  zap_result="$(docker exec "$DAST_ZAP_CONTAINER" cat /zap/wrk/result.json 2>/dev/null || true)"
  local zap_rc redaction_ok report_exists urls_crawled zap_error
  read -r zap_rc redaction_ok report_exists urls_crawled zap_error < <(python3 -I - "$zap_result" <<'PY'
import json
import sys
try:
    data = json.loads(sys.argv[1])
    print(
        int(data.get("zap_rc", 3)),
        "true" if data.get("redaction_ok") else "false",
        "true" if data.get("report_exists") else "false",
        max(0, int(data.get("urls_crawled", 0))),
        data["error"] if data.get("error") in {
            step + ":" + err for step in ("scan", "zap.json", "zap.html", "zap-output.log", "coverage")
            for err in ("TimeoutExpired", "FileNotFoundError", "ValueError", "UnicodeDecodeError", "JSONDecodeError")
        } else "invalid-output",
    )
except (TypeError, ValueError, json.JSONDecodeError):
    print("3 false false 0")
PY
)
  if [[ "$redaction_ok" != "true" ]]; then
    rm -f "$repo_out/zap.json" "$repo_out/zap.html" "$repo_out/zap-output.log"
    write_dast_meta "$repo" "$mode" "$service" "$port" "$started" "$(iso_now)" 0 "$auth_used" "scanner error" \
      "isolated scan or artifact validation failed ($zap_error)"
    dast_cleanup; trap - INT TERM
    _warn dast "$repo" "NOT scanned: isolated scan or artifact validation failed ($zap_error)"
    return
  fi
  if [[ $zap_rc -lt 0 || $zap_rc -gt 2 || "$report_exists" != "true" || $urls_crawled -lt 1 ]]; then
    write_dast_meta "$repo" "$mode" "$service" "$port" "$started" "$(iso_now)" 0 "$auth_used" "scanner error" \
      "ZAP failed or did not write zap.json"
    dast_cleanup; trap - INT TERM
    _warn dast "$repo" "NOT scanned: ZAP scanner error"
    return
  fi

  local artifact extract_rc stream_rc
  for artifact in zap.json zap.html zap-output.log; do
    docker exec "$DAST_ZAP_CONTAINER" cat "/zap/wrk/$artifact" 2>/dev/null \
      | python3 -I "$SKILL_DIR/scripts/dast-preflight.py" redact-stream --artifact "$artifact" \
        >"$repo_out/$artifact.partial"
    pipe_rc=("${PIPESTATUS[@]}")
    extract_rc="${pipe_rc[0]:-1}"
    stream_rc="${pipe_rc[1]:-1}"
    if [[ $extract_rc -ne 0 || $stream_rc -ne 0 ]]; then
      rm -f "$repo_out/"zap.json{,.partial} "$repo_out/"zap.html{,.partial} \
        "$repo_out/"zap-output.log{,.partial}
      write_dast_meta "$repo" "$mode" "$service" "$port" "$started" "$(iso_now)" 0 "$auth_used" "scanner error" \
        "could not persist redacted ZAP artifacts"
      dast_cleanup; trap - INT TERM
      _warn dast "$repo" "NOT scanned: could not persist redacted ZAP artifacts"
      return
    fi
    mv "$repo_out/$artifact.partial" "$repo_out/$artifact"
  done

  ended="$(iso_now)"
  write_dast_meta "$repo" "$mode" "$service" "$port" "$started" "$ended" "$urls_crawled" "$auth_used" "completed"
  dast_cleanup
  trap - INT TERM
  if [[ $zap_rc -eq 0 ]]; then
    _pass dast "$repo" "ZAP $mode scan completed"
  else
    _warn dast "$repo" "ZAP $mode scan completed with findings"
  fi
}

# Deep audit (Phase 10): deterministic preparation only. The agent-driven method runs afterwards
# (references/audit/WORKFLOW.md) and the reports are regenerated when it finishes.
run_audit() {
  local repo="$1" path="$2"
  mkdir -p "$OUTPUT_BASE/$repo"
  _log audit "$repo" "Preparing deep audit (profile $PROFILE)..."
  local out rc
  out=$(python3 -I "$SKILL_DIR/scripts/audit-prepare.py" --repo "$repo" --path "$path" \
          --run-dir "$OUTPUT_BASE" --runs-root "$RUN_ROOT" --profile "$PROFILE" \
          --since "$SINCE" --budget "$AUDIT_BUDGET" --config "$CONFIG_PATH" --workspace "$PWD" \
          ${BASELINE_PATH:+--baseline "$BASELINE_PATH"} 2>&1)
  rc=$?
  if [[ $rc -eq 0 ]]; then
    _log audit "$repo" "Prepared - agent phase pending: $OUTPUT_BASE/$repo/audit/AGENT-TASK.md"
    AUDIT_PENDING+=("$OUTPUT_BASE/$repo/audit/AGENT-TASK.md")
  else
    _warn audit "$repo" "could not prepare deep audit: $out"
  fi
}

# ─── DISPATCH ─────────────────────────────────────────────────────────────

run_scanner_for_repo() {
  local repo="$1"
  local path="$WORKSPACE/$repo"

  if [[ ! -d "$path" ]]; then
    echo "  ⚠️  Repo not found on disk: $path — skipping"
    return
  fi

  case "$SCANNER" in
    gitleaks)   run_gitleaks   "$repo" "$path" ;;
    trivy)      run_trivy      "$repo" "$path" ;;
    semgrep)    run_semgrep    "$repo" "$path" ;;
    hadolint)   run_hadolint   "$repo" "$path" ;;
    osv)        run_osv        "$repo" "$path" ;;
    sbom)       run_sbom       "$repo" "$path" ;;
    advisories) run_advisories "$repo" "$path" ;;
    trufflehog) run_trufflehog "$repo" "$path" ;;
    dast)       run_dast       "$repo" "$path" ;;
    audit)      run_audit      "$repo" "$path" ;;
    all)
      if [[ "$PROFILE" == "quick" ]]; then
        run_gitleaks    "$repo" "$path"
        run_osv         "$repo" "$path"
        local now
        now="$(iso_now)"
        write_dast_meta "$repo" "baseline" "" 0 "$now" "$now" 0 false "not scanned" "quick profile"
      else
        run_gitleaks   "$repo" "$path"
        run_trivy      "$repo" "$path"
        run_semgrep    "$repo" "$path"
        run_hadolint   "$repo" "$path"
        run_osv        "$repo" "$path"
        run_sbom       "$repo" "$path"
        run_advisories "$repo" "$path"
        run_trufflehog "$repo" "$path"
        run_dast       "$repo" "$path"
      fi
      ;;
    *)
      echo "Unknown scanner: $SCANNER"
      echo "Valid: gitleaks | trivy | semgrep | hadolint | osv | sbom | advisories | trufflehog | dast | audit | all"
      exit 1
      ;;
  esac
  if [[ $AUDIT_MODE -eq 1 && "$SCANNER" != "audit" ]]; then run_audit "$repo" "$path"; fi
}

# ─── MAIN ─────────────────────────────────────────────────────────────────
case "$SCANNER" in
  gitleaks|trivy|semgrep|hadolint|osv|sbom|advisories|trufflehog|dast|audit|all) ;;
  *)
    echo "Unknown scanner: $SCANNER"
    echo "Valid: gitleaks | trivy | semgrep | hadolint | osv | sbom | advisories | trufflehog | dast | audit | all"
    exit 1
    ;;
esac

case "$PROFILE" in
  quick|standard|deep) ;;
  *) echo "Unknown profile: $PROFILE (valid: quick | standard | deep)"; exit 1 ;;
esac
if [[ -n "$AUDIT_BUDGET" && ! "$AUDIT_BUDGET" =~ ^[1-9][0-9]*$ ]]; then
  echo "Invalid --budget: $AUDIT_BUDGET (a positive integer)"; exit 1
fi
if [[ -z "$BASELINE_PATH" && -f "$(dirname "$CONFIG_PATH")/security-baseline.json" ]]; then
  BASELINE_PATH="$(dirname "$CONFIG_PATH")/security-baseline.json"
fi
if [[ -n "$BASELINE_PATH" && ! -f "$BASELINE_PATH" ]]; then
  echo "❌ Baseline not found: $BASELINE_PATH"; exit 1
fi
declare -a AUDIT_PENDING=()
if [[ -n "$SINCE" ]] && ! [[ "$SINCE" =~ ^[A-Za-z0-9._/~^@{}+-]{1,200}$ && "$SINCE" != -* ]]; then
  echo "Invalid --since ref: $SINCE"
  exit 1
fi

# One self-contained folder per run, in the workspace folder; never overwrite an earlier run.
RUN_ROOT="${SECURITY_RUN_ROOT:-$PWD}"
# Reports belong in the workspace, never inside the skill folder (which is copied/replaced on update).
if [[ -z "${SECURITY_RUN_ROOT:-}" && ( "$PWD" == "$SKILL_DIR" || "$PWD" == "$SKILL_DIR"/* ) ]]; then
  echo "❌ Run from the workspace folder, not from inside the skill folder ($SKILL_DIR)."
  exit 1
fi
RUN_STAMP="$(date +%Y%m%d-%H%M%S)"
OUTPUT_BASE="$RUN_ROOT/security-run-$RUN_STAMP"
n=2
while [[ -e "$OUTPUT_BASE" ]]; do OUTPUT_BASE="$RUN_ROOT/security-run-$RUN_STAMP-$n"; n=$((n+1)); done
umask 077   # raw scanner output stays readable by this user only
mkdir -p "$OUTPUT_BASE" "$CACHE_BASE"
printf '*\n' > "$OUTPUT_BASE/.gitignore"   # keeps the run folder out of git without touching the repo's .gitignore
RUN_DIR="$OUTPUT_BASE"

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "  🔐 Security Scan — team: ${TEAM} | org: ${ORG}"
echo "  Profile  : ${PROFILE}$([[ $SCANNER_SET -eq 1 ]] && echo " (scanner: ${SCANNER})")"
[[ -n "$SINCE" ]] && echo "  Scope    : files changed since ${SINCE} (partial run)"
[[ $AUDIT_MODE -eq 1 || "$SCANNER" == "audit" ]] && echo "  Audit    : deep audit, profile ${PROFILE}${AUDIT_BUDGET:+, budget $AUDIT_BUDGET}"
[[ -n "$BASELINE_PATH" ]] && echo "  Baseline : ${BASELINE_PATH}"
echo "  Repos    : ${REPOS_TO_SCAN[*]:-(none)}"
echo "  Run      : ${OUTPUT_BASE}/"
echo "  Cache    : ${CACHE_BASE}/"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"


# What was scanned, at which commit (shown in the report; lets later runs be compared honestly).
META_ARGS=()
for repo in ${REPOS_TO_SCAN[@]+"${REPOS_TO_SCAN[@]}"}; do META_ARGS+=(--repo "$repo=$WORKSPACE/$repo"); done
[[ $AUDIT_MODE -eq 1 ]] && META_ARGS+=(--audit)
python3 -I "$SKILL_DIR/scripts/write-run-metadata.py" --run-dir "$OUTPUT_BASE" --scanner "$SCANNER" \
  --profile "$PROFILE" --since "$SINCE" --budget "$AUDIT_BUDGET" ${META_ARGS[@]+"${META_ARGS[@]}"} \
  2>/dev/null || echo "  ⚠️  could not write run-metadata.json"

for repo in ${REPOS_TO_SCAN[@]+"${REPOS_TO_SCAN[@]}"}; do
  echo ""
  echo "  ── $repo ──"
  run_scanner_for_repo "$repo"
done

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
if [[ $GLOBAL_EXIT -eq 0 ]]; then
  echo "  ✅ All scans passed. Results in: ${OUTPUT_BASE}/"
elif [[ $GLOBAL_EXIT -eq 1 ]]; then
  echo "  🟡 Warnings found. Review: ${OUTPUT_BASE}/"
else
  echo "  🔴 Critical/High findings. Review immediately: ${OUTPUT_BASE}/"
fi
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""

# ─── REPORTS (Markdown + JSON + HTML) ─────────────────────────────────────────
generate_reports() {
  echo ""
  echo "  Generating reports..."
  local scope=()
  if [[ -n "$SINCE" ]]; then
    python3 -I "$SKILL_DIR/scripts/changed-files.py" --since "$SINCE" --repos-root "$WORKSPACE" \
      --out "$RUN_DIR/changed-files.json" ${REPOS_TO_SCAN[@]+"${REPOS_TO_SCAN[@]}"} \
      && scope=(--since "$SINCE" --changed-files "$RUN_DIR/changed-files.json") \
      || scope=(--since "$SINCE")
  fi
  local baseline_args=()
  [[ -n "$BASELINE_PATH" ]] && baseline_args=(--baseline "$BASELINE_PATH")
  if python3 -I "$SKILL_DIR/scripts/generate-report.py" \
      --results-dir "$RUN_DIR" \
      --profile     "$PROFILE" \
      ${scope[@]+"${scope[@]}"} \
      ${baseline_args[@]+"${baseline_args[@]}"} \
      --out-dir     "$RUN_DIR" \
      --config      "$CONFIG_PATH" \
      --workspace   "$PWD" \
      --repos-root  "$WORKSPACE" \
      --home        "$HOME" \
      >"$RUN_DIR/report.log" 2>&1; then
    echo "  ✅ Summary  → $RUN_DIR/SUMMARY.md"
    echo "  ✅ Markdown → $RUN_DIR/security-report.md"
    echo "  ✅ JSON     → $RUN_DIR/security-report.json (+ findings/)"
    echo "  ✅ HTML     → $RUN_DIR/security-report.html"
  else
    echo "  🟡 Report generation failed - see $RUN_DIR/report.log"
    [[ $GLOBAL_EXIT -lt 1 ]] && GLOBAL_EXIT=1
  fi
}

generate_reports

# A baseline can only lower a failing exit: if every CRITICAL/HIGH finding is accepted, report a warning.
if [[ -n "$BASELINE_PATH" && $GLOBAL_EXIT -eq 2 && -f "$RUN_DIR/security-report.json" ]]; then
  open_ch=$(python3 -I -c 'import json,sys; c=json.load(open(sys.argv[1]))["counts"]; print(c["CRITICAL"]+c["HIGH"])' \
            "$RUN_DIR/security-report.json" 2>/dev/null || echo "x")
  if [[ "$open_ch" == "0" ]]; then
    echo "  🤝 Every CRITICAL/HIGH finding is accepted in the baseline - exit downgraded to warning"
    GLOBAL_EXIT=1
  fi
fi

if [[ ${#AUDIT_PENDING[@]} -gt 0 ]]; then
  echo ""
  echo "  🧠 Deep audit prepared - the agent phase runs next (references/audit/WORKFLOW.md):"
  for task in "${AUDIT_PENDING[@]}"; do echo "     $task"; done
fi

echo ""
echo "  📁 Run folder: $RUN_DIR"
echo ""

exit $GLOBAL_EXIT
