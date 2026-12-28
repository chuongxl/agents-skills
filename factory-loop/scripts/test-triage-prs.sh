#!/bin/bash
# Self-test for triage-prs.sh using a stub gh on PATH.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/bin"
cat > "$tmp/bin/gh" <<'EOF'
#!/bin/bash
case "$*" in
  "pr list"*) echo 7 ;;
  "pr view 7"*) printf 'abc1234\t2026-01-01T00:00:00Z\n' ;;
  "api repos/acme/app/issues/7/comments"*)
    printf '%s\n' \
      '{"body":"<!-- agentops-client-review sha=abc1234 -->\nChanges requested","created_at":"2026-01-01T00:00:00Z","html_url":"https://x/1"}' \
      '{"body":"Agent agent-1 is following this PR","created_at":"2026-01-01T00:00:00Z","html_url":"https://x/2"}' \
      '{"body":"@agent-1 fix the issues","created_at":"2026-01-01T00:00:00Z","html_url":"https://x/3"}'
    ;;
esac
EOF
chmod +x "$tmp/bin/gh"
out=$(PATH="$tmp/bin:$PATH" bash "$here/triage-prs.sh" acme/app)
echo "$out" | jq -e '.pr=="7" and .review.verdict=="CHANGES" and .follow.agent=="agent-1" and (.fixMention.text|startswith("@agent-1 fix"))' >/dev/null
if bash "$here/triage-prs.sh" >/dev/null 2>&1; then
  echo "expected missing repo argument to fail" >&2
  exit 1
fi
echo "triage-prs self-test passed"
