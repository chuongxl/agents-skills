#!/usr/bin/env bash
# run-e2e.sh - real end-to-end test: run the real scanners on the fixture repos and assert
# the expected vulnerabilities are found per ecosystem.
#
# Needs network access plus osv-scanner v2 and trivy on PATH. The optional
# DAST case also needs a running Docker daemon and Docker Compose 2.24.4+.
# Used by
# .github/workflows/job-security-scan-e2e.yml; run it locally with:
#   bash job-security-scan/tests/e2e/run-e2e.sh
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_DIR="$(cd "$HERE/../.." && pwd)"
FIX="$SKILL_DIR/tests/fixtures"
WORK="$HERE/.work-$$"
DAST_PID=""
rm -rf "$WORK"
mkdir -p "$WORK"
cleanup() {
  if [[ -n "$DAST_PID" ]] && kill -0 "$DAST_PID" 2>/dev/null; then
    kill "$DAST_PID" 2>/dev/null || true
    wait "$DAST_PID" 2>/dev/null || true
  fi
  rm -rf "$WORK"
}
trap cleanup EXIT

for t in osv-scanner trivy; do
  command -v "$t" >/dev/null || { echo "missing tool: $t"; exit 2; }
done

FAILS=0

# In GitHub Actions, surface failure details as annotations (readable without the raw log).
annotate() { # annotate <text>
  [[ -n "${GITHUB_ACTIONS:-}" ]] || return 0
  local msg="${1:0:3500}"
  msg="${msg//$'\n'/%0A}"
  echo "::error::${msg}"
}

check() { # check <label> <command...>
  local label="$1"; shift
  local out
  if out=$("$@" 2>&1); then
    echo "  ok    $label"
  else
    echo "  FAIL  $label"; echo "$out" | sed 's/^/        /'
    annotate "FAIL: $label"$'\n'"$out"
    FAILS=$((FAILS+1))
  fi
}

# Workspace config pointing at the fixtures; one entry per fixture repo.
CONFIG="$WORK/repository.md"
cat > "$CONFIG" <<EOF
---
team: e2e
org: e2e
monorepo-root: "$FIX"
ci-runner: ubuntu-latest
fail-on-severity: HIGH
repos:
  - name: maven-log4j
    active: true
    has-dockerfile: false
  - name: python-django
    active: true
    has-dockerfile: false
  - name: go-text
    active: true
    has-dockerfile: false
  - name: node-lodash
    active: true
    has-dockerfile: false
  - name: monorepo
    active: true
    has-dockerfile: false
  - name: unmapped-swift
    active: true
    has-dockerfile: false
  - name: audit-demo
    active: true
    has-dockerfile: true
    dast:
      compose-file: docker-compose.dast.yml
      service: app
      port: 3000
      health-path: /notes
      exclude-paths: ["/excluded/.*"]
      timeout-minutes: 2
---
EOF

echo "== real scan of fixtures (osv + sbom)"
# Each run writes its own security-run-<datetime>/ folder under $WORK; caches stay in $WORK/cache.
export SECURITY_RUN_ROOT="$WORK" JOB_SECURITY_SCAN_CACHE="$WORK/cache"
newest_run() { ls -1d "$WORK"/security-run-* 2>/dev/null | tail -1; }
for scanner in osv sbom; do
  ( cd "$WORK" && bash "$SKILL_DIR/scripts/run-scan.sh" --config "$CONFIG" --scanner "$scanner" ) >"$WORK/$scanner.log" 2>&1 || true
  cat "$WORK/$scanner.log"
  if [[ "$scanner" == osv ]]; then OSV_RUN="$(newest_run)"; else SBOM_RUN="$(newest_run)"; fi
done

OUT="$OSV_RUN"
A="python3 -I $HERE/assert-findings.py"
echo "== assertions"
check "maven:  log4j-core has Log4Shell"        $A "$OUT/maven-log4j/osv.json" org.apache.logging.log4j:log4j-core CVE-2021-44228
check "python: Django has CVE-2019-14234"       $A "$OUT/python-django/osv.json" django CVE-2019-14234
check "go:     x/text has CVE-2020-14040"       $A "$OUT/go-text/osv.json" golang.org/x/text CVE-2020-14040
check "node:   lodash has CVE-2020-8203"        $A "$OUT/node-lodash/osv.json" lodash CVE-2020-8203
check "monorepo: Maven part found"              $A "$OUT/monorepo/osv.json" org.apache.logging.log4j:log4j-core CVE-2021-44228
check "monorepo: Node part found"               $A "$OUT/monorepo/osv.json" lodash CVE-2020-8203
check "unmapped: SBOM produced"                 test -s "$SBOM_RUN/unmapped-swift/sbom.cdx.json"
check "unmapped: SBOM-matched finding"          $A "$SBOM_RUN/unmapped-swift/osv-sbom.json" github.com/apple/swift-nio-http2 CVE-2023-44487 GHSA-qppj-fm5r-hxr3
check "mapped repos skip the SBOM fallback"     test ! -e "$SBOM_RUN/maven-log4j/sbom.cdx.json"
check "osv and sbom runs used separate folders" test "$OSV_RUN" != "$SBOM_RUN"
for f in security-report.md security-report.json security-report.html; do
  check "osv run wrote $f"                      test -s "$OSV_RUN/$f"
done
check "every OSV finding located to a line"     python3 -I "$HERE/assert-located.py" "$OSV_RUN/security-report.json" osv
check "osv report validates (schema v3)"       python3 -I "$SKILL_DIR/scripts/validate-report.py" "$OSV_RUN/security-report.json"
check "sbom report validates (schema v3)"      python3 -I "$SKILL_DIR/scripts/validate-report.py" "$SBOM_RUN/security-report.json"
check "sbom run compared with the osv run"     python3 -I -c 'import sys; sys.path.insert(0, sys.argv[1]); import report_store; from pathlib import Path; sys.exit(0 if report_store.load_index(Path(sys.argv[2]))["run"]["previous_run"] else 1)' "$SKILL_DIR/scripts/lib" "$SBOM_RUN"
check "osv findings queued for verification"   python3 -I "$SKILL_DIR/scripts/triage.py" queue "$OSV_RUN"

compose_supported() {
  local version
  version="$(docker compose version --short 2>/dev/null || true)"
  python3 -I - "$version" <<'PY'
import re
import sys
parts = [int(x) for x in re.findall(r"\d+", sys.argv[1])[:3]]
parts += [0] * (3 - len(parts))
raise SystemExit(0 if tuple(parts) >= (2, 24, 4) else 1)
PY
}

find_dast_target() {
  docker ps \
    --filter label=com.docker.compose.service=app \
    --format '{{.ID}} {{.Names}}' 2>/dev/null \
    | awk '$2 ~ /^jss-dast-.*-audit-demo-[a-f0-9]+-app-1$/ { print $1; exit }'
}

assert_host_port_closed() {
  python3 -I - <<'PY'
import socket
sock = socket.socket()
sock.settimeout(1)
try:
    connected = sock.connect_ex(("127.0.0.1", 3000)) == 0
finally:
    sock.close()
raise SystemExit(1 if connected else 0)
PY
}

assert_target_has_no_egress() {
  local container="$1"
  docker exec "$container" node -e '
const request = require("node:http").get("http://1.1.1.1/", () => process.exit(1));
request.on("error", () => process.exit(0));
request.setTimeout(3000, () => {
  request.destroy();
  process.exit(0);
});
'
}

assert_text_absent() {
  local needle="$1"
  shift
  python3 -I - "$needle" "$@" <<'PY'
import sys
import html
from urllib.parse import unquote
from pathlib import Path

needle = sys.argv[1]
found = []
for raw in sys.argv[2:]:
    path = Path(raw)
    paths = [path] if path.is_file() else (item for item in path.rglob("*") if item.is_file())
    for item in paths:
        text = item.read_bytes().decode("utf-8", "replace")
        if needle in html.unescape(unquote(text)):
            found.append(str(item))
if found:
    print("credential found in: %s" % ", ".join(found[:10]))
    raise SystemExit(1)
PY
}

echo
echo "== optional Docker DAST scan"
if ! command -v docker >/dev/null 2>&1; then
  echo "  skip  DAST: Docker CLI is unavailable"
elif ! docker info >/dev/null 2>&1; then
  echo "  skip  DAST: Docker daemon is unavailable"
elif ! compose_supported; then
  echo "  skip  DAST: Docker Compose 2.24.4+ is unavailable"
else
  (
    cd "$WORK" || exit 1
    JOB_SECURITY_SCAN_DAST=1 \
    JOB_SECURITY_SCAN_DAST_AUTH_HEADER=Cookie \
    JOB_SECURITY_SCAN_DAST_AUTH_VALUE='session="test&cookie"' \
      bash "$SKILL_DIR/scripts/run-scan.sh" --config "$CONFIG" --repo audit-demo --scanner dast
  ) >"$WORK/dast.log" 2>&1 &
  DAST_PID=$!

  DAST_TARGET=""
  for _ in $(seq 1 240); do
    DAST_TARGET="$(find_dast_target)"
    [[ -n "$DAST_TARGET" ]] && break
    kill -0 "$DAST_PID" 2>/dev/null || break
    sleep 0.25
  done

  check "DAST target container started"        test -n "$DAST_TARGET"
  if [[ -n "$DAST_TARGET" ]]; then
    docker logs -f "$DAST_TARGET" >"$WORK/target-requests.log" 2>&1 &
    TARGET_LOG_PID=$!
    check "DAST removed published host port"   assert_host_port_closed
    check "DAST target has no runtime egress"  assert_target_has_no_egress "$DAST_TARGET"
  fi

  wait "$DAST_PID" || true
  DAST_PID=""
  if [[ -n "$DAST_TARGET" ]]; then
    wait "$TARGET_LOG_PID" || true
    check "baseline spider reached app root" grep -q DAST_ROOT_REQUESTED "$WORK/target-requests.log"
    check "excluded link received no request" assert_text_absent DAST_EXCLUDED_ROUTE_REQUESTED "$WORK/target-requests.log"
  fi
  cat "$WORK/dast.log"
  DAST_RUN="$(ls -1dt "$WORK"/security-run-* 2>/dev/null | head -1)"
  check "DAST run wrote completion metadata" python3 -I - "$DAST_RUN/audit-demo/dast-meta.json" <<'PY'
import json
import sys
with open(sys.argv[1], encoding="utf-8") as handle:
    metadata = json.load(handle)
raise SystemExit(0 if metadata.get("status") == "completed" else 1)
PY
  check "DAST run wrote ZAP JSON"              test -s "$DAST_RUN/audit-demo/zap.json"
  check "DAST run wrote ZAP HTML"              test -s "$DAST_RUN/audit-demo/zap.html"
  check "DAST redacted auth from persisted output" \
    assert_text_absent 'test&cookie' "$WORK/dast.log" "$DAST_RUN"
  check "real ZAP alert appears in consolidated findings" python3 -I - "$SKILL_DIR/scripts/lib" "$DAST_RUN" <<'PY'
import json
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import report_store
run = Path(sys.argv[2])
raw = json.loads((run / "audit-demo/zap.json").read_text())
rules = {"ZAP-" + str(a["pluginid"]) for s in raw["site"] for a in s["alerts"]}
assert any(f["repo"] == "audit-demo" and f["type"] == "dast" and f["rule_id"] in rules
           for f in report_store.load_full(run)["findings"])
PY
  check "DAST report validates (schema v3)"    python3 -I "$SKILL_DIR/scripts/validate-report.py" "$DAST_RUN/security-report.json"
fi

if [[ $FAILS -gt 0 ]]; then
  for f in "$OSV_RUN"/*/osv.stderr "$SBOM_RUN"/*/osv-sbom.stderr "$SBOM_RUN"/*/sbom.stderr; do
    [[ -s "$f" ]] && annotate "$(basename "$(dirname "$f")")/$(basename "$f"):"$'\n'"$(head -c 1500 "$f")"
  done
  for f in "$OSV_RUN/report.log" "$SBOM_RUN/report.log"; do
    [[ -s "$f" ]] && annotate "$(basename "$(dirname "$f")")/report.log:"$'\n'"$(tail -c 1500 "$f")"
  done
  annotate "scan logs:"$'\n'"$(cat "$WORK/osv.log" "$WORK/sbom.log" | grep -v '^$' | head -60)"
fi

echo
if [[ $FAILS -eq 0 ]]; then echo "e2e: all checks passed"; else echo "e2e: $FAILS check(s) failed"; fi
exit $((FAILS > 0))
