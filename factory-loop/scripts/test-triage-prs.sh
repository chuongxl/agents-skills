#!/bin/bash
# Self-test for triage-prs.sh using a stub gh on PATH.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/bin"

cat > "$tmp/bin/gh" <<'EOF'
#!/bin/bash
scenario=${FAKE_SCENARIO:-full}
case "$*" in
  "repo view"*) echo main ;;
  "pr list"*)
    case "$scenario" in
      noprs) exit 0 ;;
      prlistfail) echo "graphql: Could not resolve to a Repository" >&2; exit 1 ;;
      prviewfail) echo 9 ;;
      *) echo 7 ;;
    esac
    ;;
  "pr view 9"*)
    echo "HTTP 404: Not Found" >&2; exit 1 ;;
  "pr view 7"*)
    printf '{"headRefOid":"abc1234","commits":[{"committedDate":"2026-01-01T00:00:00Z"}],"baseRefName":"%s","mergeable":"%s","mergeStateStatus":"CLEAN","isDraft":%s,"labels":[{"name":"do-not-merge"}],"reviewDecision":"%s","latestReviews":[{"author":{"login":"reviewer"},"state":"APPROVED","submittedAt":"2026-01-01T00:05:00Z"}],"reviewRequests":[{"login":"requested-user"}],"statusCheckRollup":[{"__typename":"CheckRun","name":"verify","status":"COMPLETED","conclusion":"SUCCESS","workflowName":"CI"},{"__typename":"StatusContext","context":"Vercel","state":"PENDING","targetUrl":"https://x"}]}\n' \
      "${FAKE_BASE:-main}" "${FAKE_MERGEABLE:-MERGEABLE}" "${FAKE_DRAFT:-false}" "${FAKE_REVIEW_DECISION:-APPROVED}"
    ;;
  "api repos/acme/app/issues/7/comments"*)
    case "$scenario" in
      apifail) echo "HTTP 500: Internal Server Error" >&2; exit 1 ;;
      full)
        printf '%s\n' \
          '{"body":"<!-- agentops-client-review sha=abc1234 -->\nChanges requested","created_at":"2026-01-01T00:10:00Z","html_url":"https://x/1"}' \
          '{"body":"Agent agent-1 is following this PR","created_at":"2026-01-01T00:20:00Z","html_url":"https://x/2"}' \
          '{"body":"@agent-1 fix the issues","created_at":"2026-01-01T00:30:00Z","html_url":"https://x/3"}'
        ;;
      ok) printf '%s\n' '{"body":"<!-- agentops-client-review sha=abc1234 -->\nNo blocking issues","created_at":"2026-01-01T00:10:00Z","html_url":"https://x/r"}' ;;
      changes) printf '%s\n' '{"body":"<!-- agentops-client-review sha=abc1234 -->\nChanges requested","created_at":"2026-01-01T00:10:00Z","html_url":"https://x/r"}' ;;
      failed) printf '%s\n' '{"body":"<!-- agentops-client-review sha=abc1234 -->\nspawn claude ENOENT","created_at":"2026-01-01T00:10:00Z","html_url":"https://x/r"}' ;;
      pending) printf '%s\n' '{"body":"<!-- agentops-client-claim sha=abc1234 -->\nReviewing","created_at":"2026-01-01T00:10:00Z","html_url":"https://x/r"}' ;;
      stale) printf '%s\n' '{"body":"<!-- agentops-client-review sha=def5678 -->\nNo blocking issues","created_at":"2026-01-01T00:10:00Z","html_url":"https://x/r"}' ;;
      follow_noagent) printf '%s\n' '{"body":"Someone is following this PR","created_at":"2026-01-01T00:20:00Z","html_url":"https://x/f"}' ;;
      custom) printf '%s\n' '{"body":"<!-- my-bot-review sha=abc1234 -->\nChanges requested","created_at":"2026-01-01T00:10:00Z","html_url":"https://x/r"}' ;;
      *) exit 0 ;;
    esac
    ;;
esac
EOF
chmod +x "$tmp/bin/gh"

run() {
  PATH="$tmp/bin:$PATH" FAKE_SCENARIO="$1" bash "$here/triage-prs.sh" acme/app "${2:-}"
}

# Full scenario: sha/date, base/mergeability, verdict, follow, and fix mention.
out=$(run full)
echo "$out" | jq -e '
  .pr=="7" and .headSha=="abc1234" and .headAt=="2026-01-01T00:00:00Z"
  and .base=="main" and .stacked==false and .mergeable=="MERGEABLE" and .draft==false
  and .mergeStateStatus=="CLEAN" and .labels==["do-not-merge"]
  and .reviewDecision=="APPROVED"
  and .reviews==[{"author":"reviewer","state":"APPROVED","at":"2026-01-01T00:05:00Z"}]
  and .reviewRequests==["requested-user"]
  and .checksSummary=={"total":2,"success":1,"failure":0,"pending":1,"skipped":0}
  and .review.sha=="abc1234" and .review.stale==false and .review.verdict=="CHANGES"
  and .follow.agent=="agent-1" and (.fixMention.text|startswith("@agent-1 fix"))' >/dev/null

# Stacked base, conflicting mergeable, draft flag, and review decision override.
out=$(FAKE_BASE=feature/base FAKE_MERGEABLE=CONFLICTING FAKE_DRAFT=true FAKE_REVIEW_DECISION=CHANGES_REQUESTED run full)
echo "$out" | jq -e '.stacked==true and .mergeable=="CONFLICTING" and .draft==true and .reviewDecision=="CHANGES_REQUESTED"' >/dev/null

# Verdicts, including FAILED via ENOENT and stale review detection.
for pair in "ok:OK:false" "changes:CHANGES:false" "failed:FAILED:false" "pending:PENDING_OR_CLAIM:false" "stale:OK:true"; do
  IFS=: read -r scenario verdict stale <<< "$pair"
  out=$(run "$scenario")
  echo "$out" | jq -e --arg v "$verdict" --argjson s "$stale" \
    '.review.verdict==$v and .review.stale==$s' >/dev/null
done

# Follow comment with no agent name still emits the PR line with null agent.
out=$(run follow_noagent)
echo "$out" | jq -e '.pr=="7" and .follow.agent==null' >/dev/null

# Custom review marker only matches when passed as the second argument.
out=$(run custom my-bot-review)
echo "$out" | jq -e '.review.verdict=="CHANGES"' >/dev/null
out=$(run custom)
echo "$out" | jq -e '.review==null' >/dev/null

# Read errors emit explicit error JSON or stderr and exit non-zero.
for scenario in apifail prviewfail prlistfail; do
  set +e
  out=$(run "$scenario" 2>"$tmp/err")
  rc=$?
  set -e
  [ "$rc" -ne 0 ] || { echo "$scenario: expected non-zero exit" >&2; exit 1; }
  if [ "$scenario" = prviewfail ]; then
    echo "$out" | jq -e '.pr=="9" and (.error|length)>0' >/dev/null
  elif [ "$scenario" = apifail ]; then
    echo "$out" | jq -e '.pr=="7" and (.error|length)>0' >/dev/null
  else
    [ -s "$tmp/err" ] || { echo "prlistfail: expected stderr error" >&2; exit 1; }
  fi
done

# No open PRs is a valid empty result.
[ -z "$(run noprs)" ]

# Missing repo argument fails fast with usage.
if bash "$here/triage-prs.sh" >/dev/null 2>&1; then
  echo "expected missing repo argument to fail" >&2
  exit 1
fi
echo "triage-prs self-test passed"
